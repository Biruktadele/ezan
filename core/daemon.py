"""
Week 03 Background Monitor Daemon, Proactive Alerts & Reminder Scheduler.

Monitors Ollama health, RTX 4070 thermals/VRAM, CPU/RAM/Disk, laptop battery,
and scheduled reminders. Fires throttled desktop alerts via `notify-send`
(with `hyprctl notify` fallback).

Run standalone as a daemon:
    ./venv/bin/python -m core.daemon
"""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import psutil
import requests

from config import DATA_DIR, OLLAMA_HOST

SCHEDULES_PATH = DATA_DIR / "schedules.json"

DEFAULT_THRESHOLDS = {
    "gpu_temp_c": 82.0,
    "vram_percent": 95.0,
    "cpu_percent": 92.0,
    "ram_percent": 90.0,
    "disk_percent": 92.0,
    "battery_low_percent": 15.0,
}


def send_desktop_notification(title: str, body: str, urgency: str = "normal") -> bool:
    """Send a native Arch Linux / Hyprland desktop notification."""
    if shutil.which("notify-send"):
        try:
            subprocess.run(
                ["notify-send", "-u", urgency, "-a", "EZAN", title, body],
                capture_output=True,
                timeout=3,
            )
            return True
        except Exception:
            pass
    if shutil.which("hyprctl"):
        color = "rgb(ff4d6d)" if urgency == "critical" else "rgb(00e5ff)"
        try:
            subprocess.run(
                ["hyprctl", "notify", "1", "5000", color, f"{title}: {body}"],
                capture_output=True,
                timeout=3,
            )
            return True
        except Exception:
            pass
    return False


class ReminderStore:
    """Persistent JSON-backed reminder & cron-like schedule store."""

    def __init__(self, path: Path = SCHEDULES_PATH):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _load(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: List[Dict[str, Any]]):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), prefix=self.path.stem + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                json.dump(items, tmp_file, indent=2)
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def add_reminder(
        self,
        message: str,
        in_minutes: Optional[float] = None,
        at_time: Optional[str] = None,
    ) -> Dict[str, Any]:
        msg = (message or "").strip()
        if not msg:
            raise ValueError("Reminder message cannot be empty.")

        now = datetime.now()
        if in_minutes is not None:
            due = now + timedelta(minutes=max(0.0, float(in_minutes)))
        elif at_time:
            t_str = at_time.strip()
            try:
                due = datetime.fromisoformat(t_str)
            except ValueError:
                hh, mm = [int(x) for x in t_str.split(":", 1)]
                due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if due <= now:
                    due += timedelta(days=1)
        else:
            due = now + timedelta(minutes=15)

        entry = {
            "id": f"rem_{uuid.uuid4().hex[:8]}",
            "message": msg,
            "due_at": due.isoformat(timespec="seconds"),
            "due_ts": due.timestamp(),
            "created_at": now.isoformat(timespec="seconds"),
            "fired": False,
        }
        with self._lock:
            items = self._load()
            items.append(entry)
            self._save(items)
        return entry

    def list_reminders(self, include_fired: bool = False) -> List[Dict[str, Any]]:
        with self._lock:
            items = self._load()
        if not include_fired:
            items = [i for i in items if not i.get("fired")]
        return sorted(items, key=lambda x: float(x.get("due_ts", 0)))

    def remove_reminder(self, reminder_id: str) -> bool:
        target = (reminder_id or "").strip()
        with self._lock:
            items = self._load()
            kept = [i for i in items if i.get("id") != target]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True

    def pop_due_reminders(self, now_ts: Optional[float] = None) -> List[Dict[str, Any]]:
        ts = float(now_ts if now_ts is not None else time.time())
        due: List[Dict[str, Any]] = []
        changed = False
        with self._lock:
            items = self._load()
            for item in items:
                if not item.get("fired") and float(item.get("due_ts", 0)) <= ts:
                    item["fired"] = True
                    item["fired_at"] = datetime.fromtimestamp(ts).isoformat(timespec="seconds")
                    due.append(dict(item))
                    changed = True
            if changed:
                self._save(items)
        return due


def read_gpu_metrics() -> Optional[Dict[str, Any]]:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
        name, temp, used, total = parts[0], float(parts[1]), float(parts[2]), float(parts[3])
        return {
            "name": name,
            "temp_c": temp,
            "vram_used_mb": used,
            "vram_total_mb": total,
            "vram_percent": round((used / max(1.0, total)) * 100.0, 1),
        }
    except Exception:
        return None


def read_battery_status() -> Optional[Dict[str, Any]]:
    bats = sorted(Path("/sys/class/power_supply").glob("BAT*"))
    if not bats:
        return None
    bat = bats[0]
    try:
        cap = float((bat / "capacity").read_text(encoding="utf-8").strip())
        status = (bat / "status").read_text(encoding="utf-8").strip()
        return {"percent": cap, "status": status}
    except Exception:
        return None


class JarvisMonitorDaemon:
    """Periodic system & reminder watchdog with cooldown-throttled alerts."""

    def __init__(
        self,
        reminder_store: Optional[ReminderStore] = None,
        notifier: Optional[Callable[[str, str, str], bool]] = None,
        thresholds: Optional[Dict[str, float]] = None,
        cooldown_sec: float = 300.0,
    ):
        self.reminders = reminder_store or ReminderStore()
        self.notifier = notifier or send_desktop_notification
        self.thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self.cooldown_sec = float(cooldown_sec)
        self._last_alert: Dict[str, float] = {}
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _should_fire(self, key: str, now_ts: float) -> bool:
        prev = self._last_alert.get(key, 0.0)
        if now_ts - prev >= self.cooldown_sec:
            self._last_alert[key] = now_ts
            return True
        return False

    def collect_metrics(self) -> Dict[str, Any]:
        ollama_ok = False
        try:
            r = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=0.8)
            ollama_ok = r.status_code == 200
        except Exception:
            ollama_ok = False

        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        return {
            "ollama_online": ollama_ok,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_percent": mem.percent,
            "disk_percent": disk.percent,
            "gpu": read_gpu_metrics(),
            "battery": read_battery_status(),
        }

    def check_once(self, metrics: Optional[Dict[str, Any]] = None, notify: bool = True) -> List[Dict[str, Any]]:
        now_ts = time.time()
        data = metrics if metrics is not None else self.collect_metrics()
        alerts: List[Dict[str, Any]] = []

        def emit(key: str, level: str, title: str, message: str, always: bool = False):
            if not always and not self._should_fire(key, now_ts):
                return
            item = {"key": key, "level": level, "title": title, "message": message}
            alerts.append(item)
            if notify:
                urgency = "critical" if level == "critical" else "normal"
                self.notifier(title, message, urgency)

        if not data.get("ollama_online", True):
            emit("ollama_down", "warning", "EZAN: Ollama Offline", "Ollama runtime (127.0.0.1:11434) is not responding.")

        gpu = data.get("gpu")
        if gpu:
            if gpu.get("temp_c", 0) >= self.thresholds["gpu_temp_c"]:
                emit("gpu_temp", "critical", "EZAN: GPU Thermal Alert", f"{gpu['name']} reached {gpu['temp_c']:.0f}°C.")
            if gpu.get("vram_percent", 0) >= self.thresholds["vram_percent"]:
                emit("gpu_vram", "warning", "EZAN: VRAM Near Limit", f"GPU VRAM usage at {gpu['vram_percent']:.1f}%.")

        if data.get("cpu_percent", 0) >= self.thresholds["cpu_percent"]:
            emit("cpu_high", "warning", "EZAN: High CPU Load", f"CPU usage at {data['cpu_percent']:.1f}%.")
        if data.get("ram_percent", 0) >= self.thresholds["ram_percent"]:
            emit("ram_high", "warning", "EZAN: High Memory Usage", f"RAM usage at {data['ram_percent']:.1f}%.")
        if data.get("disk_percent", 0) >= self.thresholds["disk_percent"]:
            emit("disk_low", "critical", "EZAN: Low Disk Space", f"Root filesystem is {data['disk_percent']:.1f}% full.")

        bat = data.get("battery")
        if bat and str(bat.get("status", "")).lower() == "discharging":
            if bat.get("percent", 100) <= self.thresholds["battery_low_percent"]:
                emit("battery_low", "critical", "EZAN: Low Battery", f"Battery is at {bat['percent']:.0f}% and discharging.")

        for rem in self.reminders.pop_due_reminders(now_ts=now_ts):
            emit(f"rem:{rem['id']}", "normal", "EZAN Reminder", rem["message"], always=True)

        return alerts

    def start_background(self, interval_sec: float = 30.0):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop():
            while not self._stop_event.is_set():
                try:
                    self.check_once(notify=True)
                except Exception:
                    pass
                self._stop_event.wait(interval_sec)

        self._thread = threading.Thread(target=_loop, daemon=True, name="ezan-monitor")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)


def main():
    daemon = JarvisMonitorDaemon()
    send_desktop_notification("EZAN Monitor Online", "Background health & reminder daemon started.")
    try:
        while True:
            daemon.check_once(notify=True)
            time.sleep(30.0)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
