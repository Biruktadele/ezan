"""Unit tests for EZAN's secure full GmailSuite controller."""

import json
import os
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.gmail_suite import (
    MUTATING_ACTIONS,
    GmailSuite,
    _parse_email_list,
    _sanitize_filename,
    validate_outgoing_attachment,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestGmailSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str) -> GmailSuite:
        return GmailSuite(
            address="team.ezanai@gmail.com",
            password="SECRET_APP_PASSWORD_1234",
            download_dir=Path(tmp) / "downloads",
            audit_log_path=Path(tmp) / "audit.jsonl",
            base_dir=Path(tmp),
        )

    def test_email_list_and_crlf_guards(self):
        self.assertEqual(_parse_email_list("a@b.com, Alice <alice@example.org>"), ["a@b.com", "alice@example.org"])
        with self.assertRaises(ValueError):
            _parse_email_list("a@b.com\r\nBcc: evil@x.com")
        with self.assertRaises(ValueError):
            _parse_email_list("not-an-email")
        self.assertEqual(_sanitize_filename("../../evil/report?.pdf"), "report_.pdf")

    def test_attachment_blocks_secrets_and_allows_normal_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (".env", "telegram_user.session", "priv.pem", "id.key", "credentials.json", "token.json"):
                p = Path(tmp) / name
                p.write_text("secret", encoding="utf-8")
                ok, _, _ = validate_outgoing_attachment(str(p), base_dir=Path(tmp))
                self.assertFalse(ok, f"Should block attachment: {name}")

            good = Path(tmp) / "report.txt"
            good.write_text("hello report", encoding="utf-8")
            ok_g, resolved, err = validate_outgoing_attachment(str(good), base_dir=Path(tmp))
            self.assertTrue(ok_g, err)
            self.assertEqual(resolved, good.resolve())

    def test_all_mutating_actions_require_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_connect_imap") as mock_imap, patch.object(suite, "_send_mime") as mock_smtp:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(
                        action=act,
                        to="alice@example.com",
                        subject="Test",
                        body="Body",
                        uid="42",
                        target_folder="Archive",
                        confirm=False,
                    )
                    self.assertIn("[CONFIRMATION REQUIRED]", out, f"Action '{act}' bypassed confirm gate!")
                mock_imap.assert_not_called()
                mock_smtp.assert_not_called()

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), len(MUTATING_ACTIONS))

    def test_send_blocks_env_attachment_before_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text("SECRET=abc", encoding="utf-8")
            suite = self._make_suite(tmp)
            out = suite.execute(action="send", to="a@b.com", subject="Hi", body="x", attachment_paths=[str(env_file)], confirm=True)
            self.assertIn("[BLOCKED]", out)

    def test_reply_sets_threading_headers_and_masks_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            orig = EmailMessage()
            orig["From"] = "Bob <bob@example.com>"
            orig["To"] = "team.ezanai@gmail.com"
            orig["Subject"] = "Project Sync"
            orig["Message-ID"] = "<msg1@example.com>"
            orig.set_content("Can we meet?")

            sent_msgs = []
            fake_imap = MagicMock()
            with (
                patch.object(suite, "_connect_imap", return_value=fake_imap),
                patch.object(suite, "_fetch_raw_message", return_value=orig),
                patch.object(suite, "_send_mime", side_effect=lambda m: sent_msgs.append(m)),
            ):
                res = suite.execute(action="reply", uid="99", body="Yes, 3 PM!", confirm=True)
                self.assertIn("[SUCCESS]", res)
                self.assertEqual(sent_msgs[0]["To"], "bob@example.com")
                self.assertEqual(sent_msgs[0]["Subject"], "Re: Project Sync")
                self.assertEqual(sent_msgs[0]["In-Reply-To"], "<msg1@example.com>")

            # Password masked in error
            with patch.object(suite, "_connect_imap", side_effect=RuntimeError("auth fail SECRET_APP_PASSWORD_1234")):
                err = suite.execute(action="list_folders")
                self.assertNotIn("SECRET_APP_PASSWORD_1234", err)
                self.assertIn("[REDACTED]", err)

    def test_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = JarvisTools(workspace_dir=Path(tmp))
            tools._gmail = self._make_suite(tmp)
            self.assertIn("gmail_control", tools.SUPPORTED_TOOLS)
            self.assertIn("gmail_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            res = tools.execute("gmail_control", {"action": "send", "to": "a@b.com", "body": "hi", "confirm": False})
            self.assertIn("[CONFIRMATION REQUIRED]", res)


if __name__ == "__main__":
    unittest.main()
