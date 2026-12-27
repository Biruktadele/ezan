"""Unit tests for EZAN's secure TikTokSuite controller."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core.tiktok_suite import MUTATING_ACTIONS, TikTokSuite, validate_outgoing_video
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestTikTokSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str) -> TikTokSuite:
        tokens = Path(tmp) / "tiktok_tokens.json"
        tokens.write_text(
            json.dumps({
                "access_token": "TT_ACCESS_SECRET_123456",
                "refresh_token": "TT_REFRESH_SECRET_7890",
                "expires_at": time.time() + 3600,
            }),
            encoding="utf-8",
        )
        return TikTokSuite(
            client_key="ck_123",
            client_secret="TT_CLIENT_SECRET_XYZ",
            tokens_path=tokens,
            audit_log_path=Path(tmp) / "audit.jsonl",
            base_dir=Path(tmp),
        )

    def test_video_validation_blocks_bad_and_sensitive_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (".env", "clip.txt", "telegram_user.session"):
                p = Path(tmp) / name
                p.write_text("data", encoding="utf-8")
                self.assertFalse(validate_outgoing_video(str(p), base_dir=Path(tmp))[0])

            vid = Path(tmp) / "reel.mp4"
            vid.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)
            ok, resolved, err = validate_outgoing_video(str(vid), base_dir=Path(tmp))
            self.assertTrue(ok, err)
            self.assertEqual(resolved, vid.resolve())

    def test_mutating_actions_require_confirm_and_block_ssrf(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            vid = Path(tmp) / "short.mp4"
            vid.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 64)

            with patch.object(suite, "_request") as mock_req:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(action=act, file_path=str(vid), title="Test", confirm=False)
                    self.assertIn("[CONFIRMATION REQUIRED]", out)
                mock_req.assert_not_called()

            self.assertIn("[BLOCKED]", suite.execute(action="publish_video", video_url="https://127.0.0.1/v.mp4", confirm=True))
            self.assertIn("[BLOCKED]", suite.execute(action="upload_draft", video_url="http://example.com/v.mp4", confirm=True))

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)

    def test_secret_masking_and_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_request", side_effect=RuntimeError("boom TT_ACCESS_SECRET_123456 TT_CLIENT_SECRET_XYZ")):
                err = suite.execute(action="whoami")
                self.assertNotIn("TT_ACCESS_SECRET_123456", err)
                self.assertNotIn("TT_CLIENT_SECRET_XYZ", err)
                self.assertIn("[REDACTED]", err)

            tools = JarvisTools(workspace_dir=Path(tmp))
            tools._tiktok = suite
            self.assertIn("tiktok_control", tools.SUPPORTED_TOOLS)
            self.assertIn("tiktok_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            self.assertIn("[CONFIRMATION REQUIRED]", tools.execute("tiktok_control", {"action": "upload_draft", "video_url": "https://cdn.example.com/v.mp4", "confirm": False}))


if __name__ == "__main__":
    unittest.main()
