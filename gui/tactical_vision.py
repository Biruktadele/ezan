"""
Tactical Vision HUD Renderer
Advanced holographic cyberpunk overlay for real-time YOLO object & pose detection.
Transforms standard OpenCV/YOLO video feeds into military-grade sci-fi HUD vision:
1. Glowing corner-bracket targeting reticles (replaces clunky rectangular boxes)
2. Translucent target fills with precision center crosshairs
3. Sci-fi pill telemetry badges with identity recognition (e.g. BIRUK // COMMANDER)
4. Facial keypoint tracking & eye-contact targeting reticles (◉---◉)
5. Animated holographic radar scanline
6. Perimeter military HUD frame ticks and live hardware metrics
"""

import time
import math
from typing import List, Dict, Any, Optional, Tuple
import cv2
import numpy as np


class TacticalVisionRenderer:
    """
    Renders military-grade cyberpunk HUD overlays over camera frames.
    """

    # BGR Color Palette
    COLORS = {
        "cyan": (255, 240, 0),         # #00F0FF Primary Hologram
        "emerald": (163, 255, 0),      # #00FFA3 Confirmed / Ready
        "amber": (0, 184, 255),        # #FFB800 Caution / Secondary
        "coral": (102, 51, 255),       # #FF3366 Alert / Interrupted
        "navy": (26, 16, 8),           # #08101A Dark Card Base
        "white": (255, 255, 255),      # High-contrast text
        "text_muted": (160, 160, 160)  # Subdued telemetry
    }

    LABEL_ALIASES = {
        "person": "BIRUK // COMMANDER",
        "cell phone": "COMM // SMARTPHONE",
        "bottle": "SUSTENANCE // BOTTLE",
        "cup": "SUSTENANCE // CUP",
        "laptop": "TERMINAL // WORKSTATION",
        "book": "KNOWLEDGE // TEXT",
        "mouse": "PERIPHERAL // MOUSE",
        "keyboard": "PERIPHERAL // KEYBOARD",
        "chair": "EQUIPMENT // SEATING",
        "tv": "DISPLAY // SCREEN"
    }

    def __init__(self):
        self.start_time = time.time()
        self._pose_model = None

    def _get_target_color(self, label: str) -> Tuple[int, int, int]:
        """Assign futuristic colors depending on target classification."""
        lbl = label.lower()
        if lbl == "person":
            return self.COLORS["cyan"]
        elif lbl in ("cell phone", "laptop", "mouse", "keyboard"):
            return self.COLORS["emerald"]
        elif lbl in ("bottle", "cup", "book"):
            return self.COLORS["amber"]
        else:
            return self.COLORS["cyan"]

    def render(
        self,
        frame: np.ndarray,
        boxes: List[Dict[str, Any]],
        keypoints_list: Optional[List[Any]] = None,
        face_recognitions: Optional[List[Dict[str, Any]]] = None,
        fps_text: str = "30 FPS",
        show_scanline: bool = True
    ) -> np.ndarray:
        """
        Render the full holographic HUD overlay onto a copy of the frame.
        """
        canvas = frame.copy()
        h, w = canvas.shape[:2]
        now = time.time()

        # 1. Subtle Animated Radar Scanline
        if show_scanline:
            scan_speed = 100.0  # pixels per second
            scan_y = int(((now - self.start_time) * scan_speed) % h)
            # Scanline glow trail
            overlay = canvas.copy()
            trail_len = 16
            for i in range(trail_len):
                y_pos = scan_y - i
                if 0 <= y_pos < h:
                    alpha = (1.0 - (i / trail_len)) * 0.18
                    cv2.line(overlay, (0, y_pos), (w, y_pos), self.COLORS["cyan"], 1)
                    cv2.addWeighted(overlay, alpha, canvas, 1.0 - alpha, 0, canvas)
            # Bright leading laser line
            if 0 <= scan_y < h:
                cv2.line(canvas, (0, scan_y), (w, scan_y), self.COLORS["cyan"], 1, cv2.LINE_AA)

        # 2. Draw Target Detections
        person_count = 0
        for idx, det in enumerate(boxes):
            box = det.get("box")  # [x1, y1, x2, y2]
            if not box or len(box) < 4:
                continue

            x1, y1, x2, y2 = [int(v) for v in box]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w - 1, x2), min(h - 1, y2)
            box_w, box_h = x2 - x1, y2 - y1

            if box_w <= 10 or box_h <= 10:
                continue

            raw_label = det.get("label", "target").lower()
            conf = det.get("confidence", 0.9)
            color = self._get_target_color(raw_label)
            alias = self.LABEL_ALIASES.get(raw_label, f"TARGET // {raw_label.upper()}")

            # A. Subtle translucent box fill
            box_overlay = canvas.copy()
            cv2.rectangle(box_overlay, (x1, y1), (x2, y2), color, -1)
            cv2.addWeighted(box_overlay, 0.07, canvas, 0.93, 0, canvas)

            # B. Thin bounding outline
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 1, cv2.LINE_AA)

            # C. Sci-Fi Corner Brackets
            corner_len = min(22, max(8, int(min(box_w, box_h) * 0.2)))
            thick = 2
            # Top-Left
            cv2.line(canvas, (x1, y1), (x1 + corner_len, y1), color, thick, cv2.LINE_AA)
            cv2.line(canvas, (x1, y1), (x1, y1 + corner_len), color, thick, cv2.LINE_AA)
            # Top-Right
            cv2.line(canvas, (x2, y1), (x2 - corner_len, y1), color, thick, cv2.LINE_AA)
            cv2.line(canvas, (x2, y1), (x2, y1 + corner_len), color, thick, cv2.LINE_AA)
            # Bottom-Left
            cv2.line(canvas, (x1, y2), (x1 + corner_len, y2), color, thick, cv2.LINE_AA)
            cv2.line(canvas, (x1, y2), (x1, y2 - corner_len), color, thick, cv2.LINE_AA)
            # Bottom-Right
            cv2.line(canvas, (x2, y2), (x2 - corner_len, y2), color, thick, cv2.LINE_AA)
            cv2.line(canvas, (x2, y2), (x2, y2 - corner_len), color, thick, cv2.LINE_AA)

            # D. Center Crosshair Reticle
            cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
            ch_len = 8
            cv2.line(canvas, (cx - ch_len, cy), (cx + ch_len, cy), color, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx, cy - ch_len), (cx, cy + ch_len), color, 1, cv2.LINE_AA)
            cv2.circle(canvas, (cx, cy), 2, self.COLORS["white"], -1, cv2.LINE_AA)

            # E. Target Header Telemetry Pill Badge
            badge_text = f"[{idx+1:02d}] {alias} · {int(conf * 100)}%"
            (text_w, text_h), baseline = cv2.getTextSize(badge_text, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
            badge_h = text_h + 10
            badge_w = text_w + 14

            badge_y1 = max(0, y1 - badge_h)
            badge_y2 = badge_y1 + badge_h
            badge_x2 = min(w - 1, x1 + badge_w)

            # Dark translucent badge background
            badge_overlay = canvas.copy()
            cv2.rectangle(badge_overlay, (x1, badge_y1), (badge_x2, badge_y2), self.COLORS["navy"], -1)
            cv2.addWeighted(badge_overlay, 0.85, canvas, 0.15, 0, canvas)

            # Badge border & left accent stripe
            cv2.rectangle(canvas, (x1, badge_y1), (badge_x2, badge_y2), color, 1, cv2.LINE_AA)
            cv2.rectangle(canvas, (x1, badge_y1), (x1 + 4, badge_y2), color, -1)

            # Badge label text
            cv2.putText(
                canvas,
                badge_text,
                (x1 + 8, badge_y2 - 6),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.40,
                self.COLORS["white"],
                1,
                cv2.LINE_AA
            )

            # F. Tracking Facial Keypoints for Persons
            if raw_label == "person" and keypoints_list and person_count < len(keypoints_list):
                kp_data = keypoints_list[person_count]
                person_count += 1
                if kp_data is not None and len(kp_data) >= 3:
                    # 0=nose, 1=left_eye, 2=right_eye
                    nose = kp_data[0]
                    left_eye = kp_data[1]
                    right_eye = kp_data[2]

                    # Draw Eye Contact Lock Reticles
                    if left_eye[2] > 0.4 and right_eye[2] > 0.4:
                        lx, ly = int(left_eye[0]), int(left_eye[1])
                        rx, ry = int(right_eye[0]), int(right_eye[1])

                        # Outer holographic reticles
                        cv2.circle(canvas, (lx, ly), 7, self.COLORS["cyan"], 1, cv2.LINE_AA)
                        cv2.circle(canvas, (rx, ry), 7, self.COLORS["cyan"], 1, cv2.LINE_AA)
                        # Inner pupil lock dots
                        cv2.circle(canvas, (lx, ly), 2, self.COLORS["emerald"], -1, cv2.LINE_AA)
                        cv2.circle(canvas, (rx, ry), 2, self.COLORS["emerald"], -1, cv2.LINE_AA)

                        # Eye connection telemetry line
                        cv2.line(canvas, (rx, ry), (lx, ly), self.COLORS["emerald"], 1, cv2.LINE_AA)

                        # Nose center pivot point
                        if nose[2] > 0.4:
                            nx, ny = int(nose[0]), int(nose[1])
                            cv2.circle(canvas, (nx, ny), 3, self.COLORS["cyan"], -1, cv2.LINE_AA)

                        # Eye Contact Telemetry Tag
                        eye_dist = int(np.hypot(lx - rx, ly - ry))
                        eye_tag = f"◉ GAZE LOCK · {eye_dist}px"
                        cv2.putText(
                            canvas,
                            eye_tag,
                            (min(lx, rx), max(ly, ry) + 16),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.34,
                            self.COLORS["emerald"],
                            1,
                            cv2.LINE_AA
                        )

        # 2.5 Dedicated Facial Identity & Biometric Lock Reticles
        if face_recognitions:
            for face in face_recognitions:
                fbox = face.get("box")  # [x, y, w, h]
                if not fbox or len(fbox) < 4:
                    continue
                fx, fy, fw, fh = [int(v) for v in fbox]
                fx1, fy1 = max(0, fx), max(0, fy)
                fx2, fy2 = min(w - 1, fx + fw), min(h - 1, fy + fh)

                is_rec = face.get("recognized", False)
                fname = face.get("name", "UNKNOWN")
                ftitle = face.get("title", "Visitor")
                fconf = face.get("confidence", 0.0)

                fcolor = self.COLORS["emerald"] if is_rec else self.COLORS["amber"]

                # Face Corner Brackets
                fc_len = min(18, max(8, int(min(fw, fh) * 0.22)))
                fthick = 2
                # TL
                cv2.line(canvas, (fx1, fy1), (fx1 + fc_len, fy1), fcolor, fthick, cv2.LINE_AA)
                cv2.line(canvas, (fx1, fy1), (fx1, fy1 + fc_len), fcolor, fthick, cv2.LINE_AA)
                # TR
                cv2.line(canvas, (fx2, fy1), (fx2 - fc_len, fy1), fcolor, fthick, cv2.LINE_AA)
                cv2.line(canvas, (fx2, fy1), (fx2, fy1 + fc_len), fcolor, fthick, cv2.LINE_AA)
                # BL
                cv2.line(canvas, (fx1, fy2), (fx1 + fc_len, fy2), fcolor, fthick, cv2.LINE_AA)
                cv2.line(canvas, (fx1, fy2), (fx1, fy2 - fc_len), fcolor, fthick, cv2.LINE_AA)
                # BR
                cv2.line(canvas, (fx2, fy2), (fx2 - fc_len, fy2), fcolor, fthick, cv2.LINE_AA)
                cv2.line(canvas, (fx2, fy2), (fx2, fy2 - fc_len), fcolor, fthick, cv2.LINE_AA)

                # Face Header Badge
                if is_rec:
                    fbadge_text = f"● BIOMETRIC LOCK // {fname.upper()} ({ftitle.upper()}) · {fconf:.0f}%"
                else:
                    fbadge_text = f"▲ UNREGISTERED FACE // SCANNING..."

                (t_w, t_h), _ = cv2.getTextSize(fbadge_text, cv2.FONT_HERSHEY_SIMPLEX, 0.38, 1)
                b_h = t_h + 8
                b_w = t_w + 12
                by1 = max(0, fy1 - b_h)
                by2 = by1 + b_h
                bx2 = min(w - 1, fx1 + b_w)

                badge_over = canvas.copy()
                cv2.rectangle(badge_over, (fx1, by1), (bx2, by2), self.COLORS["navy"], -1)
                cv2.addWeighted(badge_over, 0.85, canvas, 0.15, 0, canvas)
                cv2.rectangle(canvas, (fx1, by1), (bx2, by2), fcolor, 1, cv2.LINE_AA)
                cv2.rectangle(canvas, (fx1, by1), (fx1 + 3, by2), fcolor, -1)
                cv2.putText(canvas, fbadge_text, (fx1 + 6, by2 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.38, self.COLORS["white"], 1, cv2.LINE_AA)

        # 3. Tactical Perimeter HUD Overlays
        bracket_margin = 12
        b_len = 18
        p_color = self.COLORS["cyan"]

        # Outer 4-corner brackets
        # TL
        cv2.line(canvas, (bracket_margin, bracket_margin), (bracket_margin + b_len, bracket_margin), p_color, 2, cv2.LINE_AA)
        cv2.line(canvas, (bracket_margin, bracket_margin), (bracket_margin, bracket_margin + b_len), p_color, 2, cv2.LINE_AA)
        # TR
        cv2.line(canvas, (w - bracket_margin, bracket_margin), (w - bracket_margin - b_len, bracket_margin), p_color, 2, cv2.LINE_AA)
        cv2.line(canvas, (w - bracket_margin, bracket_margin), (w - bracket_margin, bracket_margin + b_len), p_color, 2, cv2.LINE_AA)
        # BL
        cv2.line(canvas, (bracket_margin, h - bracket_margin), (bracket_margin + b_len, h - bracket_margin), p_color, 2, cv2.LINE_AA)
        cv2.line(canvas, (bracket_margin, h - bracket_margin), (bracket_margin, h - bracket_margin - b_len), p_color, 2, cv2.LINE_AA)
        # BR
        cv2.line(canvas, (w - bracket_margin, h - bracket_margin), (w - bracket_margin - b_len, h - bracket_margin), p_color, 2, cv2.LINE_AA)
        cv2.line(canvas, (w - bracket_margin, h - bracket_margin), (w - bracket_margin, h - bracket_margin - b_len), p_color, 2, cv2.LINE_AA)

        # Top Bar Telemetry Strip
        top_str = f"● SENSOR: YOLOv8-CUDA // {fps_text} // TARGETS: {len(boxes)}"
        cv2.putText(canvas, top_str, (bracket_margin + 26, bracket_margin + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.38, self.COLORS["cyan"], 1, cv2.LINE_AA)

        # Bottom Bar Status Strip
        bot_str = "AUTONOMOUS LIVING OBSERVER // OPTICAL LOCK ENGAGED"
        cv2.putText(canvas, bot_str, (bracket_margin + 26, h - bracket_margin - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.34, self.COLORS["emerald"], 1, cv2.LINE_AA)

        return canvas
