"""
Unit and Integration Test Suite for JARVIS Robotic Observer Module
Verifies:
1. Presence state transitions (AWAY -> ARRIVED -> PRESENT -> AWAY)
2. Normalized gaze coordinate calculation and smoothing
3. Dynamic Arc Reactor eye-contact gaze tracking
4. Handheld object perception & cooldowns (cell phone, cup, bottle, book)
5. Proactive greeting generator & cognitive heartbeat daemon
"""

import time
import unittest
from unittest.mock import MagicMock
from core.robot import RobotObserver
from gui.arc_reactor import ArcReactorWidget
from PyQt6.QtWidgets import QApplication


class TestRobotObserver(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Create headless QApplication for ArcReactorWidget tests
        cls.app = QApplication.instance() or QApplication([])

    def test_initial_state(self):
        """Observer starts in AWAY state with centered gaze."""
        observer = RobotObserver(enabled=True)
        self.assertFalse(observer.is_present)
        self.assertEqual(observer.presence_state, "AWAY")
        self.assertEqual(observer.gaze_x, 0.0)
        self.assertEqual(observer.gaze_y, 0.0)
        observer.stop()

    def test_presence_detection_and_greeting(self):
        """Detecting a person over consecutive frames triggers ARRIVED -> PRESENT and greeting."""
        presence_log = []
        remarks_log = []
        gaze_log = []

        mock_mouth = MagicMock()
        mock_mouth.voice = True
        mock_mouth.is_speaking = False

        observer = RobotObserver(
            mouth=mock_mouth,
            on_presence_changed=lambda s: presence_log.append(s),
            on_remark_spoken=lambda r: remarks_log.append(r),
            on_gaze_updated=lambda x, y: gaze_log.append((x, y)),
            enabled=True
        )

        # Frame with person on the right side of the screen (cx = 0.8, cy = 0.4)
        person_frame = [{
            "label": "person",
            "confidence": 0.92,
            "coords": [0.8, 0.4, 0.3, 0.6]
        }]

        # Frame 1: Accumulate
        observer.process_vision_frame(person_frame)
        self.assertFalse(observer.is_present)

        # Frame 2: Accumulate
        observer.process_vision_frame(person_frame)
        self.assertFalse(observer.is_present)

        # Frame 3: Confirmed presence threshold
        observer.process_vision_frame(person_frame)
        self.assertTrue(observer.is_present)
        self.assertIn("PRESENT", presence_log)
        self.assertTrue(len(remarks_log) >= 1)
        self.assertTrue("Biruk" in remarks_log[0] or "sir" in remarks_log[0])

        # Verify gaze tracked to the right (gaze_x > 0)
        self.assertTrue(observer.gaze_x > 0.1)

        # Simulate person walking away (6 empty frames)
        for _ in range(6):
            observer.process_vision_frame([])

        self.assertFalse(observer.is_present)
        self.assertEqual(observer.presence_state, "AWAY")
        self.assertIn("AWAY", presence_log)

        observer.stop()

    def test_object_perception(self):
        """Holding up a watched object (e.g., cell phone) triggers contextual observation."""
        remarks_log = []
        mock_mouth = MagicMock()
        mock_mouth.voice = True
        mock_mouth.is_speaking = False

        observer = RobotObserver(
            mouth=mock_mouth,
            on_remark_spoken=lambda r: remarks_log.append(r),
            enabled=True
        )
        observer.is_present = True  # Biruk already seated

        phone_frame = [
            {"label": "person", "confidence": 0.95, "coords": [0.5, 0.5, 0.4, 0.6]},
            {"label": "cell phone", "confidence": 0.88, "coords": [0.55, 0.6, 0.1, 0.2]}
        ]

        # Feed 4 frames to confirm stability
        for _ in range(4):
            observer.process_vision_frame(phone_frame)

        self.assertTrue(len(remarks_log) >= 1, "Expected proactive remark about cell phone")
        self.assertTrue(
            any("phone" in r.lower() or "mobile" in r.lower() or "screen" in r.lower() for r in remarks_log)
        )

        observer.stop()

    def test_arc_reactor_gaze_tracking(self):
        """ArcReactorWidget receives gaze offsets and clamps within [-1.0, 1.0]."""
        reactor = ArcReactorWidget()

        reactor.set_gaze_target(0.75, -0.45)
        self.assertAlmostEqual(reactor.gaze_target_x, 0.75, places=2)
        self.assertAlmostEqual(reactor.gaze_target_y, -0.45, places=2)

        # Extreme values clamp correctly
        reactor.set_gaze_target(2.5, -3.0)
        self.assertEqual(reactor.gaze_target_x, 1.0)
        self.assertEqual(reactor.gaze_target_y, -1.0)


if __name__ == "__main__":
    unittest.main()
