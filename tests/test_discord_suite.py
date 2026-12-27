"""Unit tests for EZAN's secure DiscordSuite controller."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.discord_suite import (
    MUTATING_ACTIONS,
    DiscordSuite,
    _clean_snowflake,
    _validate_webhook_url,
    validate_outgoing_file,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestDiscordSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str, allowed_guilds: str = "") -> DiscordSuite:
        return DiscordSuite(
            bot_token="FAKE_BOT_TOKEN_SUPER_SECRET_123456",
            webhook_url="https://discord.com/api/webhooks/12345678901234567/SECRET_HOOK_XYZ",
            allowed_guilds=allowed_guilds,
            audit_log_path=Path(tmp) / "audit.jsonl",
            base_dir=Path(tmp),
        )

    def test_snowflake_and_webhook_validation(self):
        self.assertEqual(_clean_snowflake("123456789012345678"), "123456789012345678")
        for bad in ("abc", "123/../../evil", "12345"):
            with self.assertRaises(ValueError):
                _clean_snowflake(bad)

        ok, _ = _validate_webhook_url("https://discord.com/api/webhooks/12345678901234567/abc_DEF-123")
        self.assertTrue(ok)
        ok_bad, _ = _validate_webhook_url("http://evil.com/api/webhooks/123/abc")
        self.assertFalse(ok_bad)

    def test_file_upload_blocks_secrets_and_allows_normal_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (".env", "telegram_user.session", "key.pem", "id.key", "credentials.json"):
                p = Path(tmp) / name
                p.write_text("secret", encoding="utf-8")
                ok, _, _ = validate_outgoing_file(str(p), base_dir=Path(tmp))
                self.assertFalse(ok, f"Should block upload: {name}")

            good = Path(tmp) / "clip.txt"
            good.write_text("hello discord", encoding="utf-8")
            ok_g, resolved, err = validate_outgoing_file(str(good), base_dir=Path(tmp))
            self.assertTrue(ok_g, err)
            self.assertEqual(resolved, good.resolve())

    def test_all_mutating_actions_require_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            good = Path(tmp) / "note.txt"
            good.write_text("ok", encoding="utf-8")
            with patch.object(suite, "_request") as mock_req:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(
                        action=act,
                        channel_id="123456789012345678",
                        message_id="223456789012345678",
                        user_id="323456789012345678",
                        text="hi",
                        title="Thread Title",
                        emoji="🔥",
                        file_path=str(good) if act == "send_file" else "",
                        confirm=False,
                    )
                    self.assertIn("[CONFIRMATION REQUIRED]", out, f"Action '{act}' bypassed confirm gate!")
                mock_req.assert_not_called()

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), len(MUTATING_ACTIONS))

    def test_send_file_blocks_env_before_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("SECRET=1", encoding="utf-8")
            suite = self._make_suite(tmp)
            out = suite.execute(action="send_file", channel_id="123456789012345678", file_path=str(env_file), confirm=True)
            self.assertIn("[BLOCKED]", out)

    def test_allowlist_and_secret_masking(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp, allowed_guilds="111111111111111111")
            out = suite.execute(action="list_channels", guild_id="999999999999999999")
            self.assertIn("[BLOCKED]", out)

            with patch.object(
                suite,
                "_request",
                side_effect=RuntimeError("fail FAKE_BOT_TOKEN_SUPER_SECRET_123456"),
            ):
                err = suite.execute(action="whoami")
                self.assertNotIn("FAKE_BOT_TOKEN_SUPER_SECRET_123456", err)
                self.assertIn("[REDACTED]", err)

    def test_tool_wiring_and_length_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            self.assertIn("[ERROR]", suite.execute(action="send", channel_id="123456789012345678", text="x" * 2001, confirm=True))

            tools = JarvisTools(workspace_dir=Path(tmp))
            tools._discord = suite
            self.assertIn("discord_control", tools.SUPPORTED_TOOLS)
            self.assertIn("discord_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            res = tools.execute("discord_control", {"action": "send", "channel_id": "123456789012345678", "text": "yo", "confirm": False})
            self.assertIn("[CONFIRMATION REQUIRED]", res)


if __name__ == "__main__":
    unittest.main()
