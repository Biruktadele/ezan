"""Unit tests for EZAN's secure RedditSuite controller."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.reddit_suite import (
    MUTATING_ACTIONS,
    RedditSuite,
    _clean_subreddit,
    _clean_thing_id,
    _clean_username,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestRedditSuiteSecurity(unittest.TestCase):
    def _make_suite(self, tmp: str) -> RedditSuite:
        return RedditSuite(
            client_id="cid_12345",
            client_secret="RD_CLIENT_SECRET_XYZ",
            username="ezan_test",
            password="RD_PASSWORD_SECRET_999",
            audit_log_path=Path(tmp) / "audit.jsonl",
        )

    def test_identifier_validation(self):
        self.assertEqual(_clean_subreddit("r/Python"), "Python")
        self.assertEqual(_clean_username("u/biruk_dev"), "biruk_dev")
        self.assertEqual(_clean_thing_id("abc123", default_prefix="t3"), "t3_abc123")
        for bad in ("../evil", "a", "foo bar"):
            with self.assertRaises(ValueError):
                _clean_subreddit(bad)
        with self.assertRaises(ValueError):
            _clean_thing_id("bad_id_format")

    def test_all_mutating_actions_require_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            with patch.object(suite, "_request") as mock_req:
                for act in sorted(MUTATING_ACTIONS):
                    out = suite.execute(
                        action=act,
                        subreddit="test",
                        title="Hello",
                        text="Body",
                        url="https://example.com/article",
                        thing_id="t3_abc123",
                        to_user="alice",
                        subject="Hi",
                        confirm=False,
                    )
                    self.assertIn("[CONFIRMATION REQUIRED]", out, f"Action '{act}' bypassed confirm gate!")
                mock_req.assert_not_called()

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(entries), len(MUTATING_ACTIONS))

    def test_post_link_blocks_ssrf_and_masks_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            self.assertIn("[BLOCKED]", suite.execute(action="post_link", subreddit="test", title="X", url="https://127.0.0.1/a", confirm=True))
            self.assertIn("[BLOCKED]", suite.execute(action="post_link", subreddit="test", title="X", url="http://example.com/a", confirm=True))

            with patch.object(suite, "_request", side_effect=RuntimeError("boom RD_CLIENT_SECRET_XYZ RD_PASSWORD_SECRET_999")):
                err = suite.execute(action="whoami")
                self.assertNotIn("RD_CLIENT_SECRET_XYZ", err)
                self.assertNotIn("RD_PASSWORD_SECRET_999", err)
                self.assertIn("[REDACTED]", err)

    def test_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            suite = self._make_suite(tmp)
            tools = JarvisTools()
            tools._reddit = suite
            self.assertIn("reddit_control", tools.SUPPORTED_TOOLS)
            self.assertIn("reddit_control", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            self.assertIn(
                "[CONFIRMATION REQUIRED]",
                tools.execute("reddit_control", {"action": "post_text", "subreddit": "test", "title": "Hi", "text": "yo", "confirm": False}),
            )


if __name__ == "__main__":
    unittest.main()
