"""
Camera HUD Feed Widget
Displays live webcam video from /dev/video0 with real-time YOLO detections.
Uses Python threading with a QObject signal bridge to ensure 100% thread stability in Python 3.14.
Features auto-start on launch (ONLINE · ACTIVE TRACKING), selfie mirror toggle,
military-grade tactical HUD corner brackets, and snapshot capture.
"""

import time
import threading
import gc
from pathlib import Path
import cv2
import numpy as np
import torch
from PyQt6.QtCore import Qt, QObject, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap, QPainter, QColor, QPen, QFont
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame

from core.eyes import JarvisEyes
from core.face_memory import FaceMemory
from config import BASE_DIR
from gui.theme import COLORS
from gui.tactical_vision import TacticalVisionRenderer


class VisionSignals(QObject):
    frame_ready = pyqtSignal(QImage, list, str)
    status_changed = pyqtSignal(str)


class VisionStreamWorker:
    """
    Background worker thread capturing frames from OpenCV and running YOLO.
    Uses pure threading.Thread to eliminate SIP C++ thread deallocation crashes.
    """

    def __init__(self, device_index: int = 0, mirror: bool = True):
        self.device_index = device_index
        self.mirror = mirror
        self.running = False
        self.signals = VisionSignals()
        self.thread = None
        self._eyes = None
        self._renderer = TacticalVisionRenderer()
        self._face_memory = FaceMemory()
        self._cached_keypoints = None
        self._cached_faces = None
        self._frame_count = 0

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        self.signals.status_changed.emit("INITIALIZING YOLO...")
        try:
            self._eyes = JarvisEyes()
            _ = self._eyes.model
        except Exception as e:
            self.signals.status_changed.emit(f"YOLO ERROR: {e}")
            return

        # Attempt to open camera device with retry in case device is momentarily locked
        cap = None
        for attempt in range(3):
            cap = cv2.VideoCapture(self.device_index)
            if cap.isOpened():
                break
            time.sleep(0.3)

        if not cap or not cap.isOpened():
            # Fallback to secondary device index if index 0 fails
            cap = cv2.VideoCapture(1)
            if not cap.isOpened():
                self.signals.status_changed.emit(f"/dev/video{self.device_index} UNAVAILABLE")
                return

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

        self.signals.status_changed.emit("ONLINE · ACTIVE TRACKING")

        last_time = time.time()
        fps_counter = 0
        fps_text = "0 FPS"

        while self.running:
            ret, frame = cap.read()
            if not ret or frame is None:
                time.sleep(0.04)
                continue

            # Mirror / Flip frame horizontally for natural selfie orientation if enabled
            if self.mirror:
                frame = cv2.flip(frame, 1)

            # Write live frame to shared memory for instant, conflict-free access by agentic tools
            if fps_counter % 2 == 0:
                try:
                    cv2.imwrite("/dev/shm/jarvis_live_camera.jpg", frame)
                except Exception:
                    pass

            fps_counter += 1
            now = time.time()
            if now - last_time >= 1.0:
                fps_text = f"{fps_counter} FPS"
                fps_counter = 0
                last_time = now

            self._frame_count += 1
            try:
                with torch.inference_mode():
                    results = self._eyes.model(frame, conf=0.35, verbose=False)
                    detections = []
                    boxes_for_render = []
                    names = self._eyes.model.names
                    has_person = False

                    for box in results[0].boxes:
                        cls_id = int(box.cls[0].item())
                        conf = float(box.conf[0].item())
                        label = names.get(cls_id, f"class_{cls_id}")
                        coords = box.xywhn[0].tolist() if hasattr(box, "xywhn") else []
                        xyxy = box.xyxy[0].tolist() if hasattr(box, "xyxy") else []

                        detections.append({
                            "label": label,
                            "confidence": conf,
                            "coords": coords,
                            "box": xyxy
                        })
                        boxes_for_render.append({
                            "label": label,
                            "confidence": conf,
                            "box": xyxy
                        })
                        if label == "person":
                            has_person = True

                    # Extract keypoints from pose model every 2nd frame to save compute and prevent VRAM build-up
                    if has_person and (self._frame_count % 2 == 0) and hasattr(self._eyes, "pose_model"):
                        try:
                            p_res = self._eyes.pose_model(frame, verbose=False)
                            if p_res and hasattr(p_res[0], "keypoints") and p_res[0].keypoints is not None:
                                self._cached_keypoints = [kp.cpu().numpy() for kp in p_res[0].keypoints.data]
                            del p_res
                        except Exception:
                            pass
                    elif not has_person:
                        self._cached_keypoints = None

                    # Perform biometric face recognition every 4th frame (~7 FPS)
                    if has_person and (self._frame_count % 4 == 0) and self._face_memory:
                        try:
                            self._cached_faces = self._face_memory.recognize_faces(frame)
                        except Exception:
                            pass
                    elif not has_person:
                        self._cached_faces = None

                    # Render Military Holographic Cyberpunk HUD Overlay!
                    annotated_frame = self._renderer.render(
                        frame=frame,
                        boxes=boxes_for_render,
                        keypoints_list=self._cached_keypoints,
                        face_recognitions=self._cached_faces,
                        fps_text=fps_text,
                        show_scanline=True
                    )

                    rgb_frame = cv2.cvtColor(annotated_frame, cv2.COLOR_BGR2RGB)
                    h, w, ch = rgb_frame.shape
                    bytes_per_line = ch * w
                    q_img = QImage(rgb_frame.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)

                    self.signals.frame_ready.emit(q_img.copy(), detections, fps_text)

                    del results
                    del annotated_frame
                    del rgb_frame

                # Periodic garbage collection & CUDA cache flush every 250 frames (~8 seconds)
                if self._frame_count % 250 == 0:
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()

            except Exception:
                pass

            time.sleep(0.03)

        cap.release()
        self.signals.status_changed.emit("STANDBY")

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)


class TacticalVideoLabel(QLabel):
    """
    Subclassed QLabel that overlays tactical sci-fi HUD reticles and corner brackets.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        b_len = 16

        # Draw HUD Corner Brackets in Glowing Cyan
        c_color = QColor(COLORS["accent_cyan"])
        pen = QPen(c_color, 2)
        painter.setPen(pen)

        # Top-Left
        painter.drawLine(6, 6, 6 + b_len, 6)
        painter.drawLine(6, 6, 6, 6 + b_len)

        # Top-Right
        painter.drawLine(w - 6, 6, w - 6 - b_len, 6)
        painter.drawLine(w - 6, 6, w - 6, 6 + b_len)

        # Bottom-Left
        painter.drawLine(6, h - 6, 6 + b_len, h - 6)
        painter.drawLine(6, h - 6, 6, h - 6 - b_len)

        # Bottom-Right
        painter.drawLine(w - 6, h - 6, w - 6 - b_len, h - 6)
        painter.drawLine(w - 6, h - 6, w - 6, h - 6 - b_len)


class CameraWidget(QFrame):
    """
    HUD Camera Panel displaying the live camera video with detection badges.
    Auto-activates real-time tracking on launch.
    """
    detections_updated = pyqtSignal(list)

    def __init__(self, parent=None, auto_start: bool = True):
        super().__init__(parent)
        self.setObjectName("cardFrame")

        self.worker = None
        self.is_active = False
        self.mirror_mode = True
        self.latest_pixmap = None

        self._init_ui()

        # AUTO-START Tracking Online so it is ALWAYS ACTIVE on app launch!
        if auto_start:
            self.start_feed()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        # Header row
        header = QHBoxLayout()
        title = QLabel("TACTICAL VISION · YOLOv8 HUD")
        title.setObjectName("sectionTitle")

        self.status_badge = QLabel("● ONLINE · ACTIVE TRACKING")
        self.status_badge.setObjectName("subText")
        self.status_badge.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")

        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.status_badge)
        layout.addLayout(header)

        # Video Frame Display with Tactical Reticle
        self.video_label = TacticalVideoLabel()
        self.video_label.setMinimumSize(280, 200)
        self.video_label.setStyleSheet(
            f"background-color: {COLORS['bg_dark']}; border: 1px solid {COLORS['border_subtle']}; border-radius: 10px;"
        )
        self.video_label.setText("📷 Connecting to Visual Sensors...")
        layout.addWidget(self.video_label)

        # Detections text
        self.detections_label = QLabel("Initializing neural target tracking...")
        self.detections_label.setObjectName("subText")
        layout.addWidget(self.detections_label)

        # Controls row
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        self.toggle_btn = QPushButton("⏸️ Pause Feed")
        self.toggle_btn.clicked.connect(self.toggle_feed)

        self.mirror_btn = QPushButton("🔄 Mirror: ON")
        self.mirror_btn.setObjectName("subActionBtn")
        self.mirror_btn.setToolTip("Toggle selfie mirror orientation")
        self.mirror_btn.clicked.connect(self.toggle_mirror)

        self.snapshot_btn = QPushButton("📸 Snapshot")
        self.snapshot_btn.setObjectName("subActionBtn")
        self.snapshot_btn.clicked.connect(self.take_snapshot)

        ctrl_row.addWidget(self.toggle_btn)
        ctrl_row.addWidget(self.mirror_btn)
        ctrl_row.addWidget(self.snapshot_btn)
        layout.addLayout(ctrl_row)

    def toggle_feed(self):
        if not self.is_active:
            self.start_feed()
        else:
            self.stop_feed()

    def toggle_mirror(self):
        self.mirror_mode = not self.mirror_mode
        if self.worker:
            self.worker.mirror = self.mirror_mode
        self.mirror_btn.setText("🔄 Mirror: ON" if self.mirror_mode else "🔄 Mirror: OFF")

    def start_feed(self):
        if self.worker is None or not self.worker.running:
            self.worker = VisionStreamWorker(device_index=0, mirror=self.mirror_mode)
            self.worker.signals.frame_ready.connect(self._on_frame_ready)
            self.worker.signals.status_changed.connect(self._on_status_changed)
            self.worker.start()
            self.is_active = True
            self.toggle_btn.setText("⏸️ Pause Feed")
            self.toggle_btn.setStyleSheet(f"border-color: {COLORS['accent_cyan']}; color: {COLORS['accent_cyan']};")
            self.status_badge.setText("● ONLINE · ACTIVE TRACKING")
            self.status_badge.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")

    def stop_feed(self):
        if self.worker:
            self.worker.stop()
            self.worker = None
        self.is_active = False
        self.toggle_btn.setText("👁️ Resume Tracking")
        self.toggle_btn.setStyleSheet("")
        self.status_badge.setText("● STANDBY")
        self.status_badge.setStyleSheet(f"color: {COLORS['text_muted']}; font-weight: bold;")
        self.video_label.setText("📷 Visual Sensors Suspended\nClick 'Resume Tracking' to reactivate")
        self.detections_label.setText("Sensors suspended")

    def take_snapshot(self):
        if self.latest_pixmap and not self.latest_pixmap.isNull():
            out_dir = BASE_DIR / "data" / "snapshots"
            out_dir.mkdir(parents=True, exist_ok=True)
            filename = out_dir / f"hud_capture_{int(time.time())}.jpg"
            self.latest_pixmap.save(str(filename), "JPG")
            self.detections_label.setText(f"📸 Saved snapshot: {filename.name}")
        else:
            self.detections_label.setText("[-] Activate camera first to take snapshot.")

    def _on_frame_ready(self, q_img: QImage, detections: list, fps_text: str):
        pixmap = QPixmap.fromImage(q_img)
        scaled = pixmap.scaled(
            self.video_label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation
        )
        self.video_label.setPixmap(scaled)
        self.latest_pixmap = scaled
        del pixmap
        self.detections_updated.emit(detections)

        # Summarize detections
        if detections:
            counts = {}
            for d in detections:
                counts[d["label"]] = counts.get(d["label"], 0) + 1
            parts = [f"{c} {lbl}" for lbl, c in counts.items()]
            self.detections_label.setText(f"🎯 {' · '.join(parts)} ({fps_text})")
            self.detections_label.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")
        else:
            self.detections_label.setText(f"Scanning target area... ({fps_text})")
            self.detections_label.setStyleSheet(f"color: {COLORS['text_muted']};")

    def _on_status_changed(self, msg: str):
        self.status_badge.setText(f"● {msg}")
        if "ONLINE" in msg or "TRACKING" in msg:
            self.status_badge.setStyleSheet(f"color: {COLORS['accent_emerald']}; font-weight: bold;")
        else:
            self.status_badge.setStyleSheet(f"color: {COLORS['text_muted']}; font-weight: bold;")
