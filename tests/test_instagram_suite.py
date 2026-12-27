"""Unit tests for EZAN's secure InstagramSuite controller."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.instagram_suite import (
    MUTATING_ACTIONS,
    InstagramSuite,
    _clean_ig_id,
    validate_public_https_url,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestInstagramSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str) -> InstagramSuite:
        return InstagramSuite(
            access_token="IG_SUPER_SECRET_TOKEN_XYZ123",
            ig_user_id="17841400000000001",
            audit_log_path=Path(tmp) / "audit.jsonl",
        )

    def test_id_and_url_validation(self):
        self.assertEqual(_clean_ig_id("17841400000000001"), "17841400000000001")
        with self.assertRaises(ValueError):
            _clean_ig_id("123/../../me")

        self.assertTrue(validate_public_https_url("https://cdn.example.com/photo.jpg")[0])
        for bad in (
            "http://cdn.example.com/photo.jpg",
            "file:///etc/passwd",
            "https://localhost/a.jpg",
            "https://127.0.0.1/a.jpg",
            "https://169.254.169.254/latest/meta-data/",
            "https://192.168.1.5/pic.png",
        ):
            self.assertFalse(validate_public_https_url(bad)[0], f"Should block URL: {bad}")

    def test_all_mutating_actions_require_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_request") as mock_req:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(
                        action=act,
                        recipient_id="1234567890",
                        comment_id="2234567890",
                        media_id="3234567890",
                        text="hi",
                        caption="hello",
                        image_url="https://cdn.example.com/p.jpg",
                        video_url="https://cdn.example.com/v.mp4",
                        carousel_urls=["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg"],
                        confirm=False,
                    )
                    self.assertIn("[CONFIRMATION REQUIRED]", out, f"Action '{act}' bypassed confirm gate!")
                mock_req.assert_not_called()

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), len(MUTATING_ACTIONS))

    def test_publish_blocks_ssrf_and_token_masking(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            self.assertIn("[BLOCKED]", suite.execute(action="publish_photo", image_url="https://127.0.0.1/x.jpg", confirm=True))
            self.assertIn("[BLOCKED]", suite.execute(action="publish_reel", video_url="http://example.com/v.mp4", confirm=True))

            with patch.object(suite, "_request", side_effect=RuntimeError("boom IG_SUPER_SECRET_TOKEN_XYZ123")):
                err = suite.execute(action="whoami")
                self.assertNotIn("IG_SUPER_SECRET_TOKEN_XYZ123", err)
                self.assertIn("[REDACTED]", err)

    def test_publish_photo_two_step_and_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_request", side_effect=[{"id": "111"}, {"id": "222"}]) as mock_req:
                res = suite.execute(
                    action="publish_photo",
                    image_url="https://cdn.example.com/p.jpg",
                    caption="Launch day!",
                    confirm=True,
                )
                self.assertIn("media_id=222", res)
                self.assertEqual(mock_req.call_count, 2)

            tools = JarvisTools()
            tools._instagram = suite
            self.assertIn("instagram_control", tools.SUPPORTED_TOOLS)
            self.assertIn("instagram_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            self.assertIn("[CONFIRMATION REQUIRED]", tools.execute("instagram_control", {"action": "send_dm", "recipient_id": "123456", "text": "yo", "confirm": False}))


if __name__ == "__main__":
    unittest.main()
