"""Unit tests for EZAN's secure personal TelegramSuite controller."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.security import validate_file_path
from core.telegram_suite import (
    MUTATING_ACTIONS,
    TelegramSuite,
    _mask_phone,
    _parse_schedule_time,
    _sanitize_filename,
    validate_outgoing_media_path,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestTelegramSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str, allowed: str = "") -> TelegramSuite:
        sess = Path(tmp) / "telegram_user.session"
        sess.write_bytes(b"fake")
        return TelegramSuite(
            api_id=12345,
            api_hash="SUPER_SECRET_HASH_1234567890",
            session_path=sess,
            allowed_chats=allowed,
            download_dir=Path(tmp) / "downloads",
            audit_log_path=Path(tmp) / "audit.jsonl",
            base_dir=Path(tmp),
        )

    def test_security_blocks_session_files_globally(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = Path(tmp) / "telegram_user.session"
            sess.write_bytes(b"secret")
            ok, _, err = validate_file_path(str(sess), Path(tmp), mode="read")
            self.assertFalse(ok)
            self.assertIn("blocked", err.lower())

            # Journal file too
            journal = Path(tmp) / "telegram_user.session-journal"
            journal.write_bytes(b"secret")
            ok_j, _, _ = validate_file_path(str(journal), Path(tmp), mode="read")
            self.assertFalse(ok_j)

    def test_outgoing_media_blocks_secrets_and_allows_normal_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (".env", "telegram_user.session", "priv.pem", "id.key", "credentials.json"):
                p = Path(tmp) / name
                p.write_text("secret", encoding="utf-8")
                ok, _, _ = validate_outgoing_media_path(str(p), base_dir=Path(tmp))
                self.assertFalse(ok, f"Should block outgoing media: {name}")

            empty = Path(tmp) / "empty.jpg"
            empty.write_bytes(b"")
            ok_e, _, _ = validate_outgoing_media_path(str(empty), base_dir=Path(tmp))
            self.assertFalse(ok_e)

            good = Path(tmp) / "photo.png"
            good.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
            ok_g, resolved, err = validate_outgoing_media_path(str(good), base_dir=Path(tmp))
            self.assertTrue(ok_g, err)
            self.assertEqual(resolved, good.resolve())

    def test_all_mutating_actions_require_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_run_async") as mock_async:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(action=act, chat="me", text="hi", message_id=1, target_chat="me", confirm=False)
                    self.assertIn("[CONFIRMATION REQUIRED]", out, f"Action '{act}' failed confirm gate!")
                mock_async.assert_not_called()

            # Audit log captured blocked attempts with chmod 600
            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), len(MUTATING_ACTIONS))
            self.assertTrue(all(e["status"] == "blocked_unconfirmed" for e in entries))

    def test_allowlist_blocks_other_chats_but_allows_me(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp, allowed="@friend,123456")
            with patch.object(suite, "_send_text", return_value="[SUCCESS] sent") as mock_send:
                blocked = suite.execute(action="send", chat="@stranger", text="hi", confirm=True)
                self.assertIn("[BLOCKED]", blocked)
                mock_send.assert_not_called()

                ok_me = suite.execute(action="send", chat="me", text="note", confirm=True)
                self.assertIn("[SUCCESS]", ok_me)

                ok_allowed = suite.execute(action="send", chat="@friend", text="yo", confirm=True)
                self.assertIn("[SUCCESS]", ok_allowed)

                # Forward checks target_chat too
                blocked_fwd = suite.execute(action="forward", chat="@friend", message_id=1, target_chat="@evil", confirm=True)
                self.assertIn("[BLOCKED]", blocked_fwd)

    def test_send_media_blocks_env_before_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("SECRET=123", encoding="utf-8")
            suite = self._make_suite(tmp)
            out = suite.execute(action="send_media", chat="@stranger", file_path=str(env_file), confirm=True)
            self.assertIn("[BLOCKED]", out)

    def test_helpers_and_secret_masking(self):
        self.assertEqual(_mask_phone("+251912345678"), "***5678")
        self.assertEqual(_mask_phone("12"), "[hidden]")
        self.assertEqual(_sanitize_filename("../../evil/file?.png"), "file_.png")
        dt = _parse_schedule_time("+2h")
        self.assertIsNotNone(dt.tzinfo)
        with self.assertRaises(ValueError):
            _parse_schedule_time("2020-01-01T00:00:00Z")

        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_whoami", side_effect=RuntimeError("boom SUPER_SECRET_HASH_1234567890")):
                out = suite.execute(action="whoami")
                self.assertNotIn("SUPER_SECRET_HASH_1234567890", out)
                self.assertIn("[REDACTED]", out)

    def test_message_length_and_unknown_action_and_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            self.assertIn("[ERROR]", suite.execute(action="nonexistent"))
            self.assertIn("[ERROR]", suite.execute(action="send", chat="me", text="x" * 5000, confirm=True))

            tools = JarvisTools(workspace_dir=Path(tmp))
            tools._telegram = suite
            self.assertIn("telegram_control", tools.SUPPORTED_TOOLS)
            self.assertIn("telegram_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            res = tools.execute("telegram_control", {"action": "send", "chat": "me", "text": "test", "confirm": False})
            self.assertIn("[CONFIRMATION REQUIRED]", res)


if __name__ == "__main__":
    unittest.main()
