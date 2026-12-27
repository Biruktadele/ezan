"""Unit tests for EZAN's secure Commander -> Claude Code bridge."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.claude_bridge import (
    ClaudeBridge,
    build_sanitized_claude_env,
    validate_working_dir,
)
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestClaudeBridgeSecurity(unittest.TestCase):
    def test_env_sanitization_strips_ezan_secrets_keeps_path_home(self):
        fake_env = {
            "HOME": "/home/biruk",
            "PATH": "/usr/bin",
            "EZAN_TELEGRAM_API_HASH": "secret_tg",
            "GEMINI_API_KEY": "secret_gem",
            "OPENAI_API_KEY": "secret_oa",
            "CLAUDE_TEST_KEEP": "keep_me",
        }
        clean = build_sanitized_claude_env(fake_env)
        self.assertEqual(clean["HOME"], "/home/biruk")
        self.assertEqual(clean["PATH"], "/usr/bin")
        self.assertEqual(clean["CLAUDE_TEST_KEEP"], "keep_me")
        for blocked in ("EZAN_TELEGRAM_API_HASH", "GEMINI_API_KEY", "OPENAI_API_KEY"):
            self.assertNotIn(blocked, clean)

    def test_working_dir_blocks_system_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, resolved, _ = validate_working_dir(tmp, default_dir=Path(tmp))
            self.assertTrue(ok)
            self.assertEqual(resolved, Path(tmp).resolve())
            ok_etc, _, _ = validate_working_dir("/etc", default_dir=Path(tmp))
            self.assertFalse(ok_etc)

    def test_execute_mode_requires_confirm_true(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = ClaudeBridge(base_dir=Path(tmp), audit_log_path=Path(tmp) / "audit.jsonl")
            with patch("core.claude_bridge.subprocess.run") as mock_run:
                out = bridge.delegate("Refactor app.py", mode="execute", cwd=tmp, confirm=False)
                self.assertIn("[CONFIRMATION REQUIRED]", out)
                mock_run.assert_not_called()

            audit = Path(tmp) / "audit.jsonl"
            self.assertTrue(audit.exists())
            self.assertEqual(os.stat(audit).st_mode & 0o777, 0o600)
            entry = json.loads(audit.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(entry["status"], "blocked_unconfirmed")

    def test_read_mode_invokes_plan_shell_false_and_redacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = ClaudeBridge(base_dir=Path(tmp), audit_log_path=Path(tmp) / "audit.jsonl")
            fake_proc = subprocess.CompletedProcess(
                args=[], returncode=0, stdout="Plan ready. leaked sk-1234567890abcdefghijklmnop", stderr=""
            )
            with (
                patch("core.claude_bridge.find_claude_binary", return_value="/usr/bin/claude"),
                patch("core.claude_bridge.subprocess.run", return_value=fake_proc) as mock_run,
            ):
                out = bridge.delegate("Explain this repo", mode="read", cwd=tmp)
                self.assertIn("READ/PLAN", out)
                self.assertNotIn("sk-1234567890", out)
                self.assertIn("[REDACTED_API_KEY]", out)
                kwargs = mock_run.call_args.kwargs
                self.assertFalse(kwargs["shell"])
                cmd = mock_run.call_args.args[0]
                self.assertIn("--permission-mode", cmd)
                self.assertIn("plan", cmd)
                self.assertIn("--no-session-persistence", cmd)

    def test_tool_wiring(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge = ClaudeBridge(base_dir=Path(tmp), audit_log_path=Path(tmp) / "audit.jsonl")
            tools = JarvisTools(workspace_dir=Path(tmp))
            tools._claude = bridge
            self.assertIn("claude_delegate", tools.SUPPORTED_TOOLS)
            self.assertIn("claude_delegate", {t["function"]["name"] for t in AVAILABLE_TOOLS})
            res = tools.execute("claude_delegate", {"prompt": "Edit file", "mode": "execute", "confirm": False})
            self.assertIn("[CONFIRMATION REQUIRED]", res)


if __name__ == "__main__":
    unittest.main()
