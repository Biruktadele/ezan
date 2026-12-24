"""
The Eyes Module (Jarvis Vision)
Powered by YOLO for real-time high-speed object, person, and scene detection.
Optimized for Arch Linux (Wayland/X11) and NVIDIA RTX 4070 (CUDA).
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image

from config import DATA_DIR, YOLO_MODEL_NAME, WEBCAM_DEVICE_INDEX, VISION_CONF_THRESHOLD

SNAPSHOTS_DIR = DATA_DIR / "snapshots"
SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)


class JarvisEyes:
    """
    Autonomous visual perception system for JARVIS.
    Uses YOLO for high-FPS, low-latency object, person, and spatial detection.
    """

    def __init__(self, model_name: str = YOLO_MODEL_NAME, device: Optional[str] = None):
        self.model_name = model_name
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self._model = None
        self._pose_model = None

    @property
    def model(self):
        """Lazy load YOLO model on specified device."""
        if self._model is None:
            from ultralytics import YOLO
            self._model = YOLO(self.model_name)
            if self.device == "cuda":
                self._model.to("cuda")
        return self._model

    @property
    def pose_model(self):
        """Lazy load YOLO pose model for facial landmark and posture detection."""
        if self._pose_model is None:
            from ultralytics import YOLO
            self._pose_model = YOLO("yolov8n-pose.pt")
            if self.device == "cuda":
                self._pose_model.to("cuda")
        return self._pose_model

    def capture_camera_frame(self, device_index: int = WEBCAM_DEVICE_INDEX) -> Tuple[bool, Optional[np.ndarray], str]:
        """
        Capture a single frame from the local webcam or shared HUD memory stream.
        Releases the camera immediately after capture to avoid resource locks.
        """
        import time
        # 1. Check if the GUI camera feed is actively writing to shared memory
        shm_file = Path("/dev/shm/jarvis_live_camera.jpg")
        if shm_file.exists():
            try:
                mtime = shm_file.stat().st_mtime
                if (time.time() - mtime) < 2.5:
                    frame = cv2.imread(str(shm_file))
                    if frame is not None:
                        return True, frame, "Frame captured via live HUD camera stream"
            except Exception:
                pass

        # 2. Fallback to direct hardware capture via OpenCV
        cap = cv2.VideoCapture(device_index)
        if not cap.isOpened():
            return False, None, f"Could not access webcam at /dev/video{device_index}"

        # Set resolution to 1280x720 (720p HD)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

        # Discard the first 3 frames to allow auto-exposure / white-balance to settle
        for _ in range(3):
            cap.read()

        ret, frame = cap.read()
        cap.release()

        if not ret or frame is None:
            return False, None, f"Failed to capture image frame from /dev/video{device_index}"

        return True, frame, "Frame captured successfully"

    def capture_screen_frame(self) -> Tuple[bool, Optional[np.ndarray], str]:
        """
        Capture the current desktop screen.
        Uses `grim` on Wayland (Arch Linux default) or fallback methods.
        """
        temp_img_path = Path(tempfile.gettempdir()) / "jarvis_screen_cap.png"
        try:
            # 1. Try native Wayland screenshot using grim
            cmd = ["grim", str(temp_img_path)]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and temp_img_path.exists():
                frame = cv2.imread(str(temp_img_path))
                temp_img_path.unlink(missing_ok=True)
                if frame is not None:
                    return True, frame, "Screen captured successfully via grim"
        except Exception as e:
            pass

        # 2. Fallback to ffmpeg x11grab if grim is unavailable
        try:
            cmd = [
                "ffmpeg", "-y", "-f", "x11grab", "-video_size", "1920x1080",
                "-i", ":1.0", "-vframes", "1", str(temp_img_path)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if res.returncode == 0 and temp_img_path.exists():
                frame = cv2.imread(str(temp_img_path))
                temp_img_path.unlink(missing_ok=True)
                if frame is not None:
                    return True, frame, "Screen captured successfully via ffmpeg"
        except Exception:
            pass

        return False, None, "Failed to capture screen using grim and ffmpeg"

    def detect_objects(
        self,
        frame: np.ndarray,
        conf_threshold: float = VISION_CONF_THRESHOLD,
        save_annotated: bool = True,
        filename_prefix: str = "snapshot"
    ) -> Dict[str, Any]:
        """
        Run YOLO detection on an image frame.
        Returns detected items, counts, confidence scores, and optional annotated image path.
        """
        results = self.model(frame, conf=conf_threshold, verbose=False)
        result = results[0]

        detections: List[Dict[str, Any]] = []
        counts: Dict[str, int] = {}

        names = self.model.names
        for box in result.boxes:
            cls_id = int(box.cls[0].item())
            conf = float(box.conf[0].item())
            label = names.get(cls_id, f"class_{cls_id}")
            xyxy = [round(x, 1) for x in box.xyxy[0].tolist()]

            counts[label] = counts.get(label, 0) + 1
            detections.append({
                "label": label,
                "confidence": round(conf, 3),
                "box": xyxy
            })

        annotated_path = None
        if save_annotated:
            import time
            timestamp = int(time.time())
            annotated_frame = result.plot()
            out_file = SNAPSHOTS_DIR / f"{filename_prefix}_{timestamp}.jpg"
            cv2.imwrite(str(out_file), annotated_frame)
            annotated_path = str(out_file)

        # Build natural language summary
        if counts:
            summary_parts = [f"{count} {label}{'s' if count > 1 else ''}" for label, count in counts.items()]
            summary_text = f"Detected: {', '.join(summary_parts)}."
        else:
            summary_text = "No prominent objects or persons detected."

        return {
            "summary": summary_text,
            "counts": counts,
            "total_objects": len(detections),
            "detections": detections,
            "annotated_image": annotated_path
        }

    def ask_vision_vlm(self, frame: np.ndarray, prompt: str) -> Optional[str]:
        """Query local Ollama Vision model (moondream) for open-ended visual reasoning."""
        import base64
        import ollama
        try:
            h, w = frame.shape[:2]
            scale = min(1.0, 720.0 / max(h, w))
            if scale < 1.0:
                frame_small = cv2.resize(frame, (int(w * scale), int(h * scale)))
            else:
                frame_small = frame
            _, buffer = cv2.imencode(".jpg", frame_small, [cv2.IMWRITE_JPEG_QUALITY, 85])
            b64_str = base64.b64encode(buffer).decode("utf-8")

            res = ollama.generate(
                model="moondream",
                prompt=prompt,
                images=[b64_str]
            )
            ans = res.get("response", "").strip()
            return ans if ans else None
        except Exception:
            return None

    def analyze_facial_landmarks(self, frame: np.ndarray) -> Dict[str, Any]:
        """Detect person facial keypoints and examine eye/glasses region."""
        try:
            res = self.pose_model(frame, verbose=False)
            result = res[0]
            if not hasattr(result, "keypoints") or result.keypoints is None or len(result.keypoints) == 0:
                return {"person_detected": False}

            kp_data = result.keypoints.data[0].cpu().numpy()
            # Keypoints: 0=nose, 1=left_eye, 2=right_eye, 3=left_ear, 4=right_ear
            nose = kp_data[0]
            left_eye = kp_data[1]
            right_eye = kp_data[2]

            if left_eye[2] < 0.4 or right_eye[2] < 0.4:
                return {"person_detected": True, "eyes_visible": False}

            # Calculate eye distance in pixels
            eye_dist = float(np.hypot(left_eye[0] - right_eye[0], left_eye[1] - right_eye[1]))
            if eye_dist < 15:
                return {"person_detected": True, "eyes_visible": False}

            # Crop eye and bridge region
            min_x = int(min(left_eye[0], right_eye[0]) - eye_dist * 0.4)
            max_x = int(max(left_eye[0], right_eye[0]) + eye_dist * 0.4)
            min_y = int(min(left_eye[1], right_eye[1]) - eye_dist * 0.4)
            max_y = int(max(left_eye[1], right_eye[1]) + eye_dist * 0.4)

            h, w = frame.shape[:2]
            min_x, max_x = max(0, min_x), min(w, max_x)
            min_y, max_y = max(0, min_y), min(h, max_y)

            crop = frame[min_y:max_y, min_x:max_x]
            edge_density = 0.0
            if crop.size > 0:
                gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 60, 160)
                edge_density = float(np.mean(edges > 0))

            # Eyeglass frames create distinct edge gradients across the bridge and lenses
            likely_glasses = edge_density > 0.075

            return {
                "person_detected": True,
                "eyes_visible": True,
                "eye_distance_px": round(eye_dist, 1),
                "edge_density": round(edge_density, 3),
                "wearing_eyeglasses": likely_glasses
            }
        except Exception as e:
            return {"person_detected": False, "error": str(e)}

    def see_camera(
        self,
        device_index: int = WEBCAM_DEVICE_INDEX,
        question: str = "",
        conf_threshold: float = VISION_CONF_THRESHOLD
    ) -> str:
        """
        Take a snapshot from the webcam/HUD stream and run comprehensive visual perception.
        Performs YOLO object detection, facial landmark pose analysis, and optional VLM reasoning.
        """
        success, frame, msg = self.capture_camera_frame(device_index)
        if not success or frame is None:
            return f"[ERROR] Webcam capture failed: {msg}"

        data = self.detect_objects(frame, conf_threshold=conf_threshold, filename_prefix="webcam")
        details = []
        for det in data["detections"]:
            details.append(f"- {det['label']} (confidence: {det['confidence'] * 100:.1f}%)")

        # Facial & Eyeglass Perception
        face_info = self.analyze_facial_landmarks(frame)

        # Optional VLM query (e.g. via moondream)
        vlm_observation = None
        if question:
            vlm_observation = self.ask_vision_vlm(frame, question)

        result_lines = ["[WEBCAM VISION INSPECTION REPORT]"]
        result_lines.append(f"Scene: {data['summary']}")

        if details:
            result_lines.append("Detected Objects:\n" + "\n".join(details))

        if face_info.get("person_detected") and face_info.get("eyes_visible"):
            glasses_status = "YES (eyeglasses detected)" if face_info.get("wearing_eyeglasses") else "NO (no eyeglasses detected)"
            result_lines.append(f"\nFacial Keypoint Analysis:")
            result_lines.append(f"- Biruk Face Position: Locked on (eye distance: {face_info['eye_distance_px']}px)")
            result_lines.append(f"- Wearing Eyeglasses: {glasses_status}")

        if vlm_observation:
            result_lines.append(f"\nVisual Question Answer ({question}):")
            result_lines.append(f"{vlm_observation}")

        if data["annotated_image"]:
            result_lines.append(f"\nAnnotated snapshot saved to: {data['annotated_image']}")

        return "\n".join(result_lines)

    def see_screen(self, conf_threshold: float = 0.35) -> str:
        """
        Capture desktop screen and run YOLO detection.
        Returns a concise human-readable description for Jarvis.
        """
        success, frame, msg = self.capture_screen_frame()
        if not success or frame is None:
            return f"[ERROR] Screen capture failed: {msg}"

        data = self.detect_objects(frame, conf_threshold=conf_threshold, filename_prefix="screen")
        details = []
        for det in data["detections"]:
            details.append(f"- {det['label']} (confidence: {det['confidence'] * 100:.1f}%)")

        result_msg = f"[SCREEN VISION]\n{data['summary']}\n"
        if details:
            result_msg += "\nDetails:\n" + "\n".join(details)
        if data["annotated_image"]:
            result_msg += f"\n\nAnnotated screen snapshot saved to: {data['annotated_image']}"

        return result_msg
