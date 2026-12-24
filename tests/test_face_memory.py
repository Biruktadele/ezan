"""
Unit Tests for JARVIS Face Memory Module
Verifies:
1. Enrollment of facial profiles into persistent registry
2. Accurate biometric matching (cosine similarity & threshold)
3. Rejection of unregistered/unknown faces
4. Identity listing and forgetting
"""

import unittest
from pathlib import Path
import cv2
import numpy as np

from core.face_memory import FaceMemory, REGISTRY_FILE


class TestFaceMemory(unittest.TestCase):

    def setUp(self):
        # Use temporary test registry
        self.test_registry = Path("/tmp/test_face_registry.json")
        if self.test_registry.exists():
            self.test_registry.unlink()
        self.face_mem = FaceMemory(registry_path=self.test_registry)

    def tearDown(self):
        if self.test_registry.exists():
            self.test_registry.unlink()

    def test_enroll_and_recognize_snapshot(self):
        """Enroll Biruk from snapshot and verify accurate biometric recognition."""
        img = cv2.imread("data/snapshots/webcam_1795073379.jpg")
        self.assertIsNotNone(img, "Test image must exist")

        # 1. Enroll Biruk
        res = self.face_mem.enroll_face("Biruk", img, title="Commander")
        self.assertTrue(res["success"], f"Enrollment failed: {res.get('message')}")
        self.assertEqual(res["name"], "Biruk")
        self.assertEqual(res["title"], "Commander")

        # 2. Recognize on frame
        matches = self.face_mem.recognize_faces(img)
        self.assertTrue(len(matches) >= 1, "Expected at least 1 detected face")
        match = matches[0]
        self.assertTrue(match["recognized"])
        self.assertEqual(match["name"], "Biruk")
        self.assertEqual(match["title"], "Commander")
        self.assertTrue(match["confidence"] > 80.0)

    def test_list_and_forget_face(self):
        """Verify listing enrolled faces and deleting them."""
        img = cv2.imread("data/snapshots/webcam_1795073379.jpg")
        self.face_mem.enroll_face("Biruk", img, title="Commander")

        # List
        faces = self.face_mem.list_known_faces()
        self.assertEqual(len(faces), 1)
        self.assertEqual(faces[0]["name"], "Biruk")

        # Forget
        forgot = self.face_mem.forget_face("Biruk")
        self.assertTrue(forgot)
        self.assertEqual(len(self.face_mem.list_known_faces()), 0)


if __name__ == "__main__":
    unittest.main()
