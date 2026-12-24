"""
PyQt6 Qt Quick / QML Backend Bridge for EZAN Holographic Cockpit HUD.

Provides thread-safe QObject properties, slots, list models, and a zero-disk
QQuickImageProvider streaming live YOLOv8 + Biometric Vision frames into QML.
"""

import json
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QImage
from PyQt6.QtQuick import QQuickImageProvider

from config import AUTO_RESTORE_SESSION, BASE_DIR, LLM_MODEL
from core.brain import AssistantBrain
from core.ears import JarvisEars
from core.memory import JarvisMemory
from core.mouth import JarvisMouth
from core.robot import RobotObserver
from core.session_memory import SessionMemoryManager
from gui.camera_widget import VisionStreamWorker


class CameraImageProvider(QQuickImageProvider):
    """Supplies the latest annotated OpenCV/YOLO QImage frame to QML Image elements."""

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._lock = threading.Lock()
        self._image = QImage(640, 480, QImage.Format.Format_RGB888)
        self._image.fill(Qt.GlobalColor.black)

    def update_image(self, image: QImage):
        with self._lock:
            self._image = image

    def requestImage(self, id: str, size):
        with self._lock:
            img = self._image.copy()
        return img, img.size()


class ChatListModel(QAbstractListModel):
    """ListModel backing the holographic chat console in QML."""

    RoleRole = Qt.ItemDataRole.UserRole + 1
    SenderRole = Qt.ItemDataRole.UserRole + 2
    TextRole = Qt.ItemDataRole.UserRole + 3
    TimeRole = Qt.ItemDataRole.UserRole + 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: List[Dict[str, str]] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def roleNames(self) -> Dict[int, bytes]:
        return {
            self.RoleRole: b"msgRole",
            self.SenderRole: b"sender",
            self.TextRole: b"msgText",
            self.TimeRole: b"msgTime",
        }

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._items)):
            return None
        item = self._items[index.row()]
        if role == self.RoleRole:
            return item["role"]
        if role == self.SenderRole:
            return item["sender"]
        if role == self.TextRole:
            return item["text"]
        if role == self.TimeRole:
            return item["time"]
        return None

    def append_message(self, role: str, sender: str, text: str):
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append({
            "role": role,
            "sender": sender,
            "text": text,
            "time": time.strftime("%H:%M"),
        })
        self.endInsertRows()

    def update_last_assistant_stream(self, text: str):
        if self._items and self._items[-1]["role"] == "streaming":
            idx = self.index(len(self._items) - 1)
            self._items[-1]["text"] = text
            self.dataChanged.emit(idx, idx, [self.TextRole])
        else:
            self.append_message("streaming", "EZAN // STREAMING", text)

    def finalize_last_stream(self, final_text: str):
        if self._items and self._items[-1]["role"] == "streaming":
            idx = self.index(len(self._items) - 1)
            self._items[-1]["role"] = "assistant"
            self._items[-1]["sender"] = "EZAN // COGNITIVE CORE"
            self._items[-1]["text"] = final_text
            self.dataChanged.emit(idx, idx, [self.RoleRole, self.SenderRole, self.TextRole])
        elif final_text:
            self.append_message("assistant", "EZAN // COGNITIVE CORE", final_text)

    def clear_all(self):
        self.beginResetModel()
        self._items.clear()
        self.endResetModel()


class DictListModel(QAbstractListModel):
    """Generic lightweight model for Sessions and Episodic Memory lists in QML."""

    IdRole = Qt.ItemDataRole.UserRole + 1
    TitleRole = Qt.ItemDataRole.UserRole + 2
    SubtitleRole = Qt.ItemDataRole.UserRole + 3
    ActiveRole = Qt.ItemDataRole.UserRole + 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: List[Dict[str, Any]] = []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def roleNames(self) -> Dict[int, bytes]:
        return {
            self.IdRole: b"itemId",
            self.TitleRole: b"itemTitle",
            self.SubtitleRole: b"itemSubtitle",
            self.ActiveRole: b"isActive",
        }

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._items)):
            return None
        item = self._items[index.row()]
        if role == self.IdRole:
            return item.get("id", "")
        if role == self.TitleRole:
            return item.get("title", "")
        if role == self.SubtitleRole:
            return item.get("subtitle", "")
        if role == self.ActiveRole:
            return bool(item.get("active", False))
        return None

    def set_items(self, items: List[Dict[str, Any]]):
        self.beginResetModel()
        self._items = list(items)
        self.endResetModel()


class JarvisQmlBridge(QObject):
    """Central QML controller bridging Brain, Mouth, Ears, Eyes, Robot, and SessionMemory."""

    # Internal thread-safe signals
    _sig_token = pyqtSignal(str)
    _sig_tool = pyqtSignal(str, str)
    _sig_state = pyqtSignal(str)
    _sig_finished = pyqtSignal()
    _sig_voice_text = pyqtSignal(str)
    _sig_voice_err = pyqtSignal(str)
    _sig_presence = pyqtSignal(str)
    _sig_robot_remark = pyqtSignal(str)

    # Property change signals for QML bindings
    stateChanged = pyqtSignal()
    busyChanged = pyqtSignal()
    voiceEnabledChanged = pyqtSignal()
    ambientChanged = pyqtSignal()
    telemetryChanged = pyqtSignal()
    cameraChanged = pyqtSignal()
    clockChanged = pyqtSignal()
    gazeChanged = pyqtSignal()
    toolStatusChanged = pyqtSignal()
    sessionChanged = pyqtSignal()

    def __init__(self, image_provider: CameraImageProvider, start_camera: bool = True, parent=None):
        super().__init__(parent)
        self.image_provider = image_provider

        # Core Subsystems
        self.session_memory = SessionMemoryManager()
        self.brain = AssistantBrain(
            enable_tools=True,
            session_memory=self.session_memory,
            persist_session=True,
            auto_restore=AUTO_RESTORE_SESSION,
        )
        self.tools = self.brain.tools
        self.memory = JarvisMemory()
        self.mouth = JarvisMouth()
        self.ears: Optional[JarvisEars] = None

        # Models exposed to QML
        self.chat_model = ChatListModel(self)
        self.sessions_model = DictListModel(self)
        self.episodes_model = DictListModel(self)

        # Reactive State
        self._core_state = "IDLE"
        self._is_busy = False
        self._voice_enabled = True
        self._ambient_active = False
        self._active_worker_cancel = threading.Event()
        self._ambient_cancel = threading.Event()
        self._current_stream_text = ""
        self._tool_status = ""
        self._presence_state = "DETECTING..."

        # Telemetry metrics
        self._gpu_pct = 0.0
        self._gpu_temp = 0
        self._gpu_vram_text = "-- / -- MB"
        self._ram_pct = 0.0
        self._ram_text = "-- / -- GB"
        self._disk_pct = 0.0
        self._disk_text = "-- / -- GB"
        self._ctx_pct = 0.0
        self._ctx_text = "0 / 6000 tok"
        self._session_info = ""

        # Clock
        self._date_str = time.strftime("%a, %b %d, %Y").upper()
        self._time_str = time.strftime("%I:%M:%S %p")

        # Gaze
        self._gaze_x = 0.5
        self._gaze_y = 0.5

        # Camera state
        self._camera_frame_seq = 0
        self._camera_fps = "0 FPS"
        self._camera_status = "INITIALIZING..."
        self._camera_mirror = True
        self._camera_active = False
        self._vision_worker: Optional[VisionStreamWorker] = None

        # Connect internal thread-safe signals
        self._sig_token.connect(self._on_token)
        self._sig_tool.connect(self._on_tool)
        self._sig_state.connect(self._set_core_state)
        self._sig_finished.connect(self._on_finished)
        self._sig_voice_text.connect(self._on_voice_transcribed)
        self._sig_voice_err.connect(self._on_voice_error)
        self._sig_presence.connect(self._on_presence_changed)
        self._sig_robot_remark.connect(self._on_robot_remark)

        # Restore previous session if available
        self._restore_session_to_chat()
        self._refresh_context_metrics()
        self.refresh_sessions_and_episodes()

        # Autonomous Robot Observer
        self.robot = RobotObserver(
            mouth=self.mouth,
            tools=self.tools,
            on_gaze_updated=self._on_gaze_updated,
            on_presence_changed=lambda st: self._sig_presence.emit(st),
            on_remark_spoken=lambda txt: self._sig_robot_remark.emit(txt),
            enabled=True,
        )

        # Timers (telemetry every 3s, clock every 1s)
        self._telemetry_timer = QTimer(self)
        self._telemetry_timer.timeout.connect(self._update_telemetry)
        self._telemetry_timer.start(3000)
        self._update_telemetry()

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start(1000)

        if start_camera:
            self.start_camera()

    # ------------------------------------------------------------------
    # Qt Properties for QML
    # ------------------------------------------------------------------

    @pyqtProperty(str, notify=stateChanged)
    def coreState(self) -> str:
        return self._core_state

    @pyqtProperty(bool, notify=busyChanged)
    def isBusy(self) -> bool:
        return self._is_busy

    @pyqtProperty(bool, notify=voiceEnabledChanged)
    def voiceEnabled(self) -> bool:
        return self._voice_enabled

    @pyqtProperty(bool, notify=ambientChanged)
    def ambientActive(self) -> bool:
        return self._ambient_active

    @pyqtProperty(str, constant=True)
    def llmModel(self) -> str:
        return LLM_MODEL

    @pyqtProperty(str, notify=toolStatusChanged)
    def toolStatus(self) -> str:
        return self._tool_status

    @pyqtProperty(str, notify=telemetryChanged)
    def presenceState(self) -> str:
        return self._presence_state

    @pyqtProperty(float, notify=telemetryChanged)
    def gpuPercent(self) -> float:
        return self._gpu_pct

    @pyqtProperty(int, notify=telemetryChanged)
    def gpuTemp(self) -> int:
        return self._gpu_temp

    @pyqtProperty(str, notify=telemetryChanged)
    def gpuVramText(self) -> str:
        return self._gpu_vram_text

    @pyqtProperty(float, notify=telemetryChanged)
    def ramPercent(self) -> float:
        return self._ram_pct

    @pyqtProperty(str, notify=telemetryChanged)
    def ramText(self) -> str:
        return self._ram_text

    @pyqtProperty(float, notify=telemetryChanged)
    def diskPercent(self) -> float:
        return self._disk_pct

    @pyqtProperty(str, notify=telemetryChanged)
    def diskText(self) -> str:
        return self._disk_text

    @pyqtProperty(float, notify=sessionChanged)
    def contextPercent(self) -> float:
        return self._ctx_pct

    @pyqtProperty(str, notify=sessionChanged)
    def contextText(self) -> str:
        return self._ctx_text

    @pyqtProperty(str, notify=sessionChanged)
    def sessionInfo(self) -> str:
        return self._session_info

    @pyqtProperty(str, notify=clockChanged)
    def dateStr(self) -> str:
        return self._date_str

    @pyqtProperty(str, notify=clockChanged)
    def timeStr(self) -> str:
        return self._time_str

    @pyqtProperty(float, notify=gazeChanged)
    def gazeX(self) -> float:
        return self._gaze_x

    @pyqtProperty(float, notify=gazeChanged)
    def gazeY(self) -> float:
        return self._gaze_y

    @pyqtProperty(int, notify=cameraChanged)
    def cameraFrameSeq(self) -> int:
        return self._camera_frame_seq

    @pyqtProperty(str, notify=cameraChanged)
    def cameraFps(self) -> str:
        return self._camera_fps

    @pyqtProperty(str, notify=cameraChanged)
    def cameraStatus(self) -> str:
        return self._camera_status

    @pyqtProperty(bool, notify=cameraChanged)
    def cameraMirror(self) -> bool:
        return self._camera_mirror

    @pyqtProperty(bool, notify=cameraChanged)
    def cameraActive(self) -> bool:
        return self._camera_active

    @pyqtProperty(QObject, constant=True)
    def chatModel(self) -> QObject:
        return self.chat_model

    @pyqtProperty(QObject, constant=True)
    def sessionsModel(self) -> QObject:
        return self.sessions_model

    @pyqtProperty(QObject, constant=True)
    def episodesModel(self) -> QObject:
        return self.episodes_model

    # ------------------------------------------------------------------
    # Camera Lifecycle
    # ------------------------------------------------------------------

    @pyqtSlot()
    def start_camera(self):
        if self._vision_worker is not None:
            return
        self._vision_worker = VisionStreamWorker(device_index=0, mirror=self._camera_mirror)
        self._vision_worker.signals.frame_ready.connect(self._on_camera_frame)
        self._vision_worker.signals.status_changed.connect(self._on_camera_status)
        self._vision_worker.start()
        self._camera_active = True
        self.cameraChanged.emit()

    @pyqtSlot()
    def stop_camera(self):
        if self._vision_worker is not None:
            self._vision_worker.stop()
            self._vision_worker = None
        self._camera_active = False
        self._camera_status = "STANDBY"
        self.cameraChanged.emit()

    @pyqtSlot()
    def toggle_camera(self):
        if self._camera_active:
            self.stop_camera()
        else:
            self.start_camera()

    @pyqtSlot()
    def toggle_mirror(self):
        self._camera_mirror = not self._camera_mirror
        if self._vision_worker is not None:
            self._vision_worker.mirror = self._camera_mirror
        self.cameraChanged.emit()

    @pyqtSlot()
    def capture_snapshot(self):
        res = self.tools.see_camera(question="Manual tactical snapshot from QML HUD.")
        self.chat_model.append_message("system", "VISION", f"📸 {res.splitlines()[0]}")

    def _on_camera_frame(self, q_img: QImage, detections: list, fps_text: str):
        self.image_provider.update_image(q_img)
        self._camera_frame_seq += 1
        self._camera_fps = fps_text
        self.cameraChanged.emit()
        if hasattr(self, "robot") and self.robot:
            self.robot.process_vision_frame(detections)

    def _on_camera_status(self, status: str):
        self._camera_status = status
        self.cameraChanged.emit()

    def _on_gaze_updated(self, nx: float, ny: float):
        self._gaze_x = float(nx)
        self._gaze_y = float(ny)
        self.gazeChanged.emit()

    # ------------------------------------------------------------------
    # Telemetry & Clock
    # ------------------------------------------------------------------

    def _update_clock(self):
        self._date_str = time.strftime("%a, %b %d, %Y").upper()
        self._time_str = time.strftime("%I:%M:%S %p")
        self.clockChanged.emit()

    def _update_telemetry(self):
        try:
            status = self.tools.get_system_status()
            if "gpu" in status:
                g = status["gpu"]
                used = float(g.get("memory_used_mb", 0))
                total = max(1.0, float(g.get("memory_total_mb", 8192)))
                self._gpu_pct = round((used / total) * 100.0, 1)
                self._gpu_temp = int(g.get("temperature_c", 0))
                self._gpu_vram_text = f"{int(used)}/{int(total)} MB · {self._gpu_temp}°C"
            if "ram" in status:
                r = status["ram"]
                self._ram_pct = float(r.get("percent_used", 0.0))
                self._ram_text = f"{r.get('used_gb', '--')}/{r.get('total_gb', '--')} GB"
        except Exception:
            pass

        try:
            du = shutil.disk_usage(str(BASE_DIR))
            used_gb = round((du.total - du.free) / (1024 ** 3), 1)
            total_gb = round(du.total / (1024 ** 3), 1)
            self._disk_pct = round(((du.total - du.free) / max(1, du.total)) * 100.0, 1)
            self._disk_text = f"{used_gb}/{total_gb} GB"
        except Exception:
            pass

        self.telemetryChanged.emit()

    def _refresh_context_metrics(self):
        stats = self.brain.get_token_stats()
        self._ctx_pct = float(stats["percent"])
        self._ctx_text = f"{stats['tokens']}/{stats['limit']} tok ({stats['percent']:.0f}%)"
        self._session_info = f"{stats['session_title']} · {stats['turns']} turn(s)"
        self.sessionChanged.emit()

    # ------------------------------------------------------------------
    # Commands, Voice & LLM Streaming
    # ------------------------------------------------------------------

    def _set_core_state(self, state: str):
        if self._core_state != state:
            self._core_state = state
            self.stateChanged.emit()

    @pyqtSlot(str)
    def submit_query(self, raw_prompt: str):
        prompt = (raw_prompt or "").strip()
        if not prompt or self._is_busy:
            return

        self._is_busy = True
        self.busyChanged.emit()
        self._active_worker_cancel.clear()
        self.chat_model.append_message("user", "BIRUK // COMMANDER", prompt)

        context_chunks = []
        episodic_memories = []
        try:
            context_chunks = self.memory.query(prompt)
            if context_chunks:
                self.chat_model.append_message(
                    "badge", "RAG", f"📚 {len(context_chunks)} relevant knowledge chunk(s) injected"
                )
        except Exception:
            pass

        try:
            episodic_memories = self.session_memory.recall_episodes(prompt)
            if episodic_memories:
                self.chat_model.append_message(
                    "badge", "EPISODIC", f"🧠 {len(episodic_memories)} past memory(ies) recalled"
                )
        except Exception:
            pass

        augmented_prompt = self.brain.build_prompt_with_context(
            prompt, context_chunks, episodic_memories=episodic_memories
        )

        self._current_stream_text = ""
        mouth_to_use = self.mouth if self._voice_enabled else None
        if mouth_to_use:
            mouth_to_use.reset_interrupt()

        def worker():
            self._sig_state.emit("THINKING")

            def on_tool(tool_name: str, args: Dict[str, Any]):
                self._sig_state.emit("THINKING")
                arg_str = json.dumps(args)
                if len(arg_str) > 65:
                    arg_str = arg_str[:62] + "..."
                self._sig_tool.emit(tool_name, arg_str)

            try:
                token_stream = self.brain.stream_response(
                    augmented_prompt,
                    on_tool_call=on_tool,
                    user_display_text=prompt,
                )
                self._sig_state.emit("SPEAKING")
                if mouth_to_use and mouth_to_use.voice:
                    for token in mouth_to_use.speak_stream(token_stream):
                        if self._active_worker_cancel.is_set():
                            break
                        self._sig_token.emit(token)
                    mouth_to_use.wait_until_done()
                else:
                    for token in token_stream:
                        if self._active_worker_cancel.is_set():
                            break
                        self._sig_token.emit(token)
            except Exception as exc:
                self._sig_token.emit(f"\n[System Error: {exc}]")
            finally:
                self._sig_state.emit("IDLE")
                self._sig_finished.emit()

        threading.Thread(target=worker, daemon=True).start()

    def _on_token(self, token: str):
        self._current_stream_text += token
        self.chat_model.update_last_assistant_stream(self._current_stream_text)

    def _on_tool(self, tool_name: str, arg_str: str):
        self._tool_status = f"⚡ {tool_name}({arg_str})"
        self.toolStatusChanged.emit()
        self.chat_model.append_message("tool", f"TOOL // {tool_name}", arg_str)

    def _on_finished(self):
        self._tool_status = ""
        self.toolStatusChanged.emit()
        if self._current_stream_text:
            self.chat_model.finalize_last_stream(self._current_stream_text)
            self._current_stream_text = ""
        self._is_busy = False
        self.busyChanged.emit()
        self._refresh_context_metrics()
        self.refresh_sessions_and_episodes()

    @pyqtSlot()
    def stop_voice(self):
        self._active_worker_cancel.set()
        if self.mouth:
            self.mouth.stop()
        self._set_core_state("STOPPED")
        self._tool_status = "🛑 Voice Interrupted"
        self.toolStatusChanged.emit()
        QTimer.singleShot(650, self._reset_after_stop)

    def _reset_after_stop(self):
        if not self._is_busy:
            self._set_core_state("IDLE")
            self._tool_status = ""
            self.toolStatusChanged.emit()

    @pyqtSlot()
    def toggle_voice(self):
        self._voice_enabled = not self._voice_enabled
        if not self._voice_enabled and self.mouth:
            self.mouth.stop()
        self.voiceEnabledChanged.emit()

    @pyqtSlot()
    def trigger_mic(self):
        if self._is_busy:
            return
        if self.ears is None:
            self.ears = JarvisEars()
        self._set_core_state("LISTENING")

        def listen_worker():
            try:
                text = self.ears.listen_push_to_talk(max_duration=4.5)
                self._sig_voice_text.emit(text)
            except Exception as exc:
                self._sig_voice_err.emit(str(exc))

        threading.Thread(target=listen_worker, daemon=True).start()

    def _on_voice_transcribed(self, text: str):
        self._set_core_state("IDLE")
        if text.strip():
            self.submit_query(text.strip())
        else:
            self.chat_model.append_message("system", "EARS", "No speech detected. Speak closer to the mic.")

    def _on_voice_error(self, err: str):
        self._set_core_state("IDLE")
        self.chat_model.append_message("system", "EARS", f"Microphone error: {err}")

    @pyqtSlot()
    def toggle_ambient(self):
        self._ambient_active = not self._ambient_active
        self.ambientChanged.emit()
        if self._ambient_active:
            self._ambient_cancel.clear()
            self.chat_model.append_message("system", "ROBOT", "🤖 Ambient Hands-Free Mode ACTIVATED (F3).")
            self._start_ambient_listener()
        else:
            self._ambient_cancel.set()
            self.chat_model.append_message("system", "ROBOT", "🤖 Ambient Hands-Free Mode SUSPENDED.")

    def _start_ambient_listener(self):
        def ambient_worker():
            if self.ears is None:
                try:
                    self.ears = JarvisEars()
                except Exception:
                    return
            while self._ambient_active and not self._ambient_cancel.is_set():
                if self._is_busy or (self.mouth and self.mouth.is_speaking):
                    time.sleep(0.4)
                    continue
                try:
                    text = self.ears.listen_continuous(energy_threshold=0.018, silence_timeout=1.1, max_duration=8.0)
                    if text and text.strip() and self._ambient_active and not self._ambient_cancel.is_set():
                        clean = text.strip()
                        QTimer.singleShot(0, lambda t=clean: self.submit_query(t))
                        time.sleep(1.2)
                except Exception:
                    time.sleep(0.8)

        threading.Thread(target=ambient_worker, daemon=True).start()

    def _on_presence_changed(self, state: str):
        self._presence_state = "IN-VIEW" if state == "PRESENT" else "AWAY"
        self.telemetryChanged.emit()

    def _on_robot_remark(self, text: str):
        self.chat_model.append_message("robot", "🤖 AUTONOMOUS OBSERVATION", text)

    # ------------------------------------------------------------------
    # Sessions, Compaction & CyberPong
    # ------------------------------------------------------------------

    def _restore_session_to_chat(self):
        self.chat_model.clear_all()
        if not self.brain.was_restored:
            self.chat_model.append_message(
                "system", "SYSTEM", "⚡ EZAN Mark-VII QtQuick Core Online · RTX 4070 Acceleration Ready."
            )
            return

        msgs = self.brain.get_display_messages()
        stats = self.brain.get_token_stats()
        self.chat_model.append_message(
            "system",
            "MEMORY",
            f"↺ Restored \"{self.brain.session_title}\" · {stats['turns']} turn(s) · ~{stats['tokens']}/{stats['limit']} tok",
        )
        for m in msgs:
            role = m["role"]
            content = m["content"]
            if role == "user":
                self.chat_model.append_message("user", "BIRUK // COMMANDER", content)
            elif role == "assistant":
                self.chat_model.append_message("assistant", "EZAN // RESTORED", content)
            elif role == "summary":
                self.chat_model.append_message("badge", "SUMMARY", f"🧠 {content}")

    @pyqtSlot()
    def new_session(self):
        if self._is_busy:
            return
        new_id = self.brain.new_session()
        self.chat_model.clear_all()
        self.chat_model.append_message(
            "system", "SYSTEM", f"⚡ Previous session saved. Started fresh session ({new_id}). Ready, sir."
        )
        self._refresh_context_metrics()
        self.refresh_sessions_and_episodes()

    @pyqtSlot()
    def compact_now(self):
        if self._is_busy:
            return
        summary = self.brain.compact_context(force=True, use_llm_summary=False)
        self._refresh_context_metrics()
        if summary:
            self.chat_model.append_message("badge", "COMPACT", "🗜️ Context compacted & archived to episodic memory.")
        else:
            self.chat_model.append_message("system", "MEMORY", "Context is already compact, sir.")

    @pyqtSlot()
    def refresh_sessions_and_episodes(self):
        sessions = []
        for s in self.session_memory.list_sessions(limit=25):
            ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
            sessions.append({
                "id": s["session_id"],
                "title": s["title"],
                "subtitle": f"{s['session_id']} · {s['turn_count']} turns · ~{s['token_estimate']} tok · {ts}",
                "active": s["session_id"] == self.brain.session_id,
            })
        self.sessions_model.set_items(sessions)

        episodes = []
        for ep in self.session_memory.list_episodes(limit=35):
            ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(ep["created_at"]))
            episodes.append({
                "id": ep["episode_id"],
                "title": f"[{ep['kind'].upper()}] {ep['content']}",
                "subtitle": f"{ep['episode_id']} · {ts}",
                "active": False,
            })
        self.episodes_model.set_items(episodes)

    @pyqtSlot(str)
    def resume_session(self, session_id: str):
        if self._is_busy or not session_id:
            return
        self.brain.finalize_session(record_summary=True)
        if self.brain.restore_session(session_id):
            self._restore_session_to_chat()
            self._refresh_context_metrics()
            self.refresh_sessions_and_episodes()

    @pyqtSlot(str)
    def delete_session(self, session_id: str):
        if self._is_busy or not session_id:
            return
        if session_id == self.brain.session_id:
            self.new_session()
        self.session_memory.delete_session(session_id)
        self.refresh_sessions_and_episodes()

    @pyqtSlot(str)
    def add_episode(self, fact: str):
        txt = (fact or "").strip()
        if not txt:
            return
        self.session_memory.record_episode(
            content=txt, kind="fact", session_id=self.brain.session_id, importance=1.2
        )
        self.refresh_sessions_and_episodes()

    @pyqtSlot(str)
    def forget_episode(self, episode_id: str):
        if not episode_id:
            return
        self.session_memory.forget_episode(episode_id)
        self.refresh_sessions_and_episodes()

    @pyqtSlot()
    def launch_cyberpong(self):
        self.chat_model.append_message("system", "ARCADE", "🎮 Initializing CYBERPONG AI...")
        def _run():
            try:
                from games.cyber_pong import launch_game
                launch_game()
            except Exception as exc:
                print(f"CyberPong error: {exc}")
        threading.Thread(target=_run, daemon=True).start()

    @pyqtSlot()
    def shutdown(self):
        try:
            self.brain.finalize_session(record_summary=True)
        except Exception:
            pass
        try:
            self.session_memory.close()
        except Exception:
            pass
        if hasattr(self, "robot") and self.robot:
            self.robot.stop()
        self._ambient_active = False
        self._ambient_cancel.set()
        if self.mouth:
            self.mouth.stop()
        self.stop_camera()
