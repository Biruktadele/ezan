"""
Face Memory & Biometric Recognition Engine (The Face Memory)
Powered by OpenCV YuNet (Deep Face Detection) and SFace (128-d Biometric Recognition).
Enables JARVIS to learn, memorize, and recognize Biruk and visitors in real time.
"""

import os
import json
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

from config import BASE_DIR

FACES_DIR = BASE_DIR / "data" / "faces"
FACES_DIR.mkdir(parents=True, exist_ok=True)
SNAPSHOTS_DIR = FACES_DIR / "snapshots"
SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
REGISTRY_FILE = FACES_DIR / "face_registry.json"

YUNET_MODEL = BASE_DIR / "data" / "models" / "faces" / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL = BASE_DIR / "data" / "models" / "faces" / "face_recognition_sface_2021dec.onnx"

# SFace threshold (Cosine similarity >= 0.363 is considered a confirmed biometric match)
MATCH_THRESHOLD_COSINE = 0.363


class FaceMemory:
    """
    Autonomous Biometric Face Memory and Recognition System.
    """

    def __init__(
        self,
        registry_path: Path = REGISTRY_FILE,
        yunet_path: Path = YUNET_MODEL,
        sface_path: Path = SFACE_MODEL
    ):
        self.registry_path = Path(registry_path)
        self.yunet_path = Path(yunet_path)
        self.sface_path = Path(sface_path)

        self._detector = None
        self._recognizer = None
        self._current_input_size = (640, 480)
        self._registry: Dict[str, Any] = self._load_registry()

    @property
    def recognizer(self):
        """Lazy load SFace recognizer."""
        if self._recognizer is None:
            self._recognizer = cv2.FaceRecognizerSF_create(str(self.sface_path), "")
        return self._recognizer

    def _get_detector(self, w: int, h: int):
        """Get or resize YuNet face detector for current frame dimensions."""
        if self._detector is None or self._current_input_size != (w, h):
            self._current_input_size = (w, h)
            self._detector = cv2.FaceDetectorYN_create(
                str(self.yunet_path),
                "",
                (w, h),
                score_threshold=0.55,
                nms_threshold=0.3
            )
        return self._detector

    def _load_registry(self) -> Dict[str, Any]:
        """Load enrolled faces database from JSON."""
        if self.registry_path.exists():
            try:
                with open(self.registry_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                print(f"[-] Face registry load error: {e}")
        return {}

    def _save_registry(self):
        """Persist enrolled faces database to JSON."""
        try:
            with open(self.registry_path, "w", encoding="utf-8") as f:
                json.dump(self._registry, f, indent=2)
        except Exception as e:
            print(f"[-] Face registry save error: {e}")

    def detect_faces(self, frame: np.ndarray) -> List[np.ndarray]:
        """
        Detect faces in frame using YuNet.
        Returns list of 15-element face vectors:
        [x, y, w, h, x_re, y_re, x_le, y_le, x_nt, y_nt, x_rcm, y_rcm, x_lcm, y_lcm, score]
        """
        h, w = frame.shape[:2]
        detector = self._get_detector(w, h)
        _, faces = detector.detect(frame)
        if faces is not None and len(faces) > 0:
            return [f for f in faces]
        return []

    def extract_features(self, frame: np.ndarray, face_data: np.ndarray) -> np.ndarray:
        """
        Align face using facial landmarks and compute 128-d SFace biometric feature vector.
        """
        aligned_face = self.recognizer.alignCrop(frame, face_data)
        feature = self.recognizer.feature(aligned_face)
        return feature

    def enroll_face(
        self,
        name: str,
        frame: np.ndarray,
        title: str = "Commander"
    ) -> Dict[str, Any]:
        """
        Enroll a new face or add reference angle to an existing identity.
        """
        faces = self.detect_faces(frame)
        if not faces:
            return {
                "success": False,
                "message": "No face detected in the current camera frame. Please look directly at the webcam."
            }

        # Select the largest face in frame (closest to camera)
        best_face = max(faces, key=lambda f: f[2] * f[3])
        feature = self.extract_features(frame, best_face)
        aligned_crop = self.recognizer.alignCrop(frame, best_face)

        timestamp = int(time.time())
        clean_name = name.strip()
        snapshot_file = SNAPSHOTS_DIR / f"{clean_name.lower()}_{timestamp}.jpg"
        cv2.imwrite(str(snapshot_file), aligned_crop)

        feat_list = feature.flatten().tolist()

        if clean_name not in self._registry:
            self._registry[clean_name] = {
                "name": clean_name,
                "title": title,
                "enrolled_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "embeddings": [feat_list],
                "snapshot_path": str(snapshot_file),
                "samples_count": 1
            }
        else:
            rec = self._registry[clean_name]
            embs = rec.get("embeddings", [])
            embs.append(feat_list)
            # Keep up to 6 diverse reference embeddings
            if len(embs) > 6:
                embs.pop(0)
            rec["embeddings"] = embs
            rec["samples_count"] = len(embs)
            rec["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            rec["snapshot_path"] = str(snapshot_file)

        self._save_registry()
        return {
            "success": True,
            "name": clean_name,
            "title": title,
            "samples_count": len(self._registry[clean_name]["embeddings"]),
            "snapshot": str(snapshot_file),
            "message": f"Biometric face profile for '{clean_name}' ({title}) enrolled successfully. JARVIS will now recognize this face."
        }

    def recognize_faces(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """
        Detect and identify all faces in the camera frame.
        """
        faces = self.detect_faces(frame)
        results = []

        for face in faces:
            box = [int(face[0]), int(face[1]), int(face[2]), int(face[3])]
            det_score = float(face[14])

            # Extract features for current face
            feature = self.extract_features(frame, face)

            best_name = "UNKNOWN"
            best_title = "Unregistered Visitor"
            best_score = -1.0

            # Compare against enrolled identities in registry
            for name, rec in self._registry.items():
                for stored in rec.get("embeddings", []):
                    stored_feat = np.array(stored, dtype=np.float32).reshape(1, -1)
                    score = self.recognizer.match(feature, stored_feat, cv2.FaceRecognizerSF_FR_COSINE)
                    if score > best_score:
                        best_score = float(score)
                        best_name = name
                        best_title = rec.get("title", "Authorized Subject")

            is_match = best_score >= MATCH_THRESHOLD_COSINE
            # Normalize confidence percentage (0.363 -> 70%, 0.65 -> 96%)
            conf_pct = round(min(99.5, max(10.0, 70.0 + (best_score - 0.363) * 90.0)), 1) if is_match else round(max(5.0, best_score * 80.0), 1)

            results.append({
                "recognized": is_match,
                "name": best_name if is_match else "UNKNOWN",
                "title": best_title if is_match else "Unregistered Visitor",
                "confidence": conf_pct if is_match else conf_pct,
                "cosine_score": round(best_score, 4),
                "det_score": round(det_score, 3),
                "box": box, # [x, y, w, h]
                "landmarks": {
                    "right_eye": (int(face[4]), int(face[5])),
                    "left_eye": (int(face[6]), int(face[7])),
                    "nose": (int(face[8]), int(face[9])),
                    "mouth_right": (int(face[10]), int(face[11])),
                    "mouth_left": (int(face[12]), int(face[13]))
                }
            })

        return results

    def list_known_faces(self) -> List[Dict[str, Any]]:
        """Return all enrolled face identities."""
        result = []
        for name, rec in self._registry.items():
            result.append({
                "name": rec.get("name", name),
                "title": rec.get("title", ""),
                "samples_count": rec.get("samples_count", 1),
                "enrolled_at": rec.get("enrolled_at", "Unknown"),
                "snapshot_path": rec.get("snapshot_path", "")
            })
        return result

    def forget_face(self, name: str) -> bool:
        """Erase an enrolled face identity."""
        clean_name = name.strip()
        matched = None
        for k in self._registry.keys():
            if k.lower() == clean_name.lower():
                matched = k
                break

        if matched:
            del self._registry[matched]
            self._save_registry()
            return True
        return False
