"""
Unit Tests for Week 03 Monitor Daemon, Proactive Alerts & Reminder Scheduler.
"""

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.daemon import JarvisMonitorDaemon, ReminderStore


class TestDaemonAndReminders(unittest.TestCase):
    def test_reminder_store_add_list_due_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReminderStore(path=Path(tmp) / "schedules.json")
            r1 = store.add_reminder("Drink water", in_minutes=0)
            r2 = store.add_reminder("Check backups", in_minutes=60)
            self.assertEqual(len(store.list_reminders()), 2)

            due = store.pop_due_reminders(now_ts=time.time() + 1)
            self.assertEqual(len(due), 1)
            self.assertEqual(due[0]["id"], r1["id"])
            self.assertEqual(len(store.list_reminders()), 1)

            self.assertTrue(store.remove_reminder(r2["id"]))
            self.assertEqual(len(store.list_reminders()), 0)

    def test_monitor_alerts_and_cooldown_throttling(self):
        with tempfile.TemporaryDirectory() as tmp:
            sent = []
            store = ReminderStore(path=Path(tmp) / "schedules.json")
            store.add_reminder("Stretch break", in_minutes=0)
            daemon = JarvisMonitorDaemon(
                reminder_store=store,
                notifier=lambda title, body, urg: (sent.append((title, body, urg)), True)[1],
                cooldown_sec=300.0,
            )
            hot_metrics = {
                "ollama_online": False,
                "cpu_percent": 96.0,
                "ram_percent": 93.0,
                "disk_percent": 95.0,
                "gpu": {"name": "RTX 4070", "temp_c": 86.0, "vram_percent": 97.0},
                "battery": {"percent": 10.0, "status": "Discharging"},
            }
            alerts_1 = daemon.check_once(metrics=hot_metrics, notify=True)
            keys_1 = {a["key"] for a in alerts_1}
            self.assertIn("ollama_down", keys_1)
            self.assertIn("gpu_temp", keys_1)
            self.assertIn("battery_low", keys_1)
            self.assertTrue(any(k.startswith("rem:") for k in keys_1))
            self.assertEqual(len(sent), len(alerts_1))

            # Second immediate check should be throttled (reminder already fired)
            alerts_2 = daemon.check_once(metrics=hot_metrics, notify=True)
            self.assertEqual(alerts_2, [])


if __name__ == "__main__":
    unittest.main()
