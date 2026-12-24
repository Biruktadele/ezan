"""
Unit and Integration Tests for Stage 2 Developer Skills & Tool Schema Validator.
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.dev_skills import git_auto_commit, review_code, validate_tool_schemas
from core.tools import AVAILABLE_TOOLS, JarvisTools


class TestDevSkillsAndSchemas(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.repo_dir = Path(self.tmpdir.name) / "sample_repo"
        self.repo_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _init_git_repo(self):
        subprocess.run(["git", "init"], cwd=str(self.repo_dir), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Biruk"], cwd=str(self.repo_dir), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "biruk@example.com"], cwd=str(self.repo_dir), check=True, capture_output=True)

    def test_validate_live_tool_schemas_parity(self):
        """All AVAILABLE_TOOLS entries pass Pydantic validation and match JarvisTools.SUPPORTED_TOOLS."""
        result = validate_tool_schemas(AVAILABLE_TOOLS, JarvisTools.SUPPORTED_TOOLS)
        self.assertTrue(result["valid"], f"Schema validation errors: {result['errors']}")
        self.assertEqual(result["tool_count"], len(JarvisTools.SUPPORTED_TOOLS))
        self.assertIn("git_auto_commit", result["tools"])
        self.assertIn("review_code", result["tools"])

    def test_validate_tool_schemas_catches_invalid_entry(self):
        """Validator detects missing required field definitions and handler mismatches."""
        bad_tools = [
            {
                "type": "function",
                "function": {
                    "name": "BadToolName",
                    "description": "Valid description here.",
                    "parameters": {
                        "type": "object",
                        "properties": {"x": {"type": "string"}},
                        "required": ["missing_prop"],
                    },
                },
            }
        ]
        result = validate_tool_schemas(bad_tools, {"other_tool"})
        self.assertFalse(result["valid"])
        self.assertTrue(len(result["errors"]) >= 1)

    def test_git_auto_commit_non_git_and_clean_repo(self):
        """Non-git folders and clean repos return clean notices without failing."""
        non_git = git_auto_commit(repo_path=str(self.repo_dir), dry_run=True)
        self.assertIn("not inside a Git repository", non_git)

        self._init_git_repo()
        clean_res = git_auto_commit(repo_path=str(self.repo_dir), dry_run=True)
        self.assertIn("clean; nothing to commit", clean_res)

    def test_git_auto_commit_dry_run_and_commit(self):
        """Dry-run previews without committing; dry_run=False stages and commits cleanly."""
        self._init_git_repo()
        app_file = self.repo_dir / "hello.py"
        app_file.write_text("def greet():\n    return 'hello jarvis'\n", encoding="utf-8")

        fake_llm = lambda model, sys_p, usr_p: "feat: add greet helper\n\n- Implement greet() returning greeting"

        preview = git_auto_commit(
            repo_path=str(self.repo_dir),
            dry_run=True,
            llm_caller=fake_llm,
        )
        self.assertIn("[DRY RUN]", preview)
        self.assertIn("feat: add greet helper", preview)

        # Ensure no commit was created during dry_run
        log_check = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=str(self.repo_dir),
            capture_output=True,
        )
        self.assertNotEqual(log_check.returncode, 0)

        # Execute real commit
        committed = git_auto_commit(
            repo_path=str(self.repo_dir),
            dry_run=False,
            stage_all=True,
            llm_caller=fake_llm,
        )
        self.assertIn("[SUCCESS] Committed", committed)
        self.assertIn("feat: add greet helper", committed)

        log_msg = subprocess.run(
            ["git", "log", "-1", "--pretty=%B"],
            cwd=str(self.repo_dir),
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertIn("feat: add greet helper", log_msg)
        self.assertIn("Implement greet()", log_msg)

    def test_review_code_file_diff_and_fallback(self):
        """Code reviewer handles file mode, git diff mode, and LLM fallback."""
        self._init_git_repo()
        target = self.repo_dir / "worker.py"
        target.write_text("def run():\n    return 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "worker.py"], cwd=str(self.repo_dir), check=True)
        subprocess.run(["git", "commit", "-m", "chore: initial"], cwd=str(self.repo_dir), check=True)

        # Modify file to create working diff
        target.write_text("def run(x):\n    if x == 0:\n        return 0\n    return 10 / x\n", encoding="utf-8")

        fake_review = lambda m, s, u: "1. Critical Bugs: None\n2. Verdict: Approve"
        diff_res = review_code(target_path=str(self.repo_dir), mode="diff", llm_caller=fake_review)
        self.assertIn("Code Review (working diff", diff_res)
        self.assertIn("Verdict: Approve", diff_res)

        file_res = review_code(target_path=str(target), mode="file", llm_caller=fake_review)
        self.assertIn("Code Review (file: worker.py)", file_res)

        # Fallback static check when LLM raises
        def failing_llm(m, s, u):
            raise RuntimeError("Ollama offline")

        target.write_text("import subprocess\nsubprocess.run('ls', shell=True)\n", encoding="utf-8")
        fb_res = review_code(target_path=str(target), mode="file", llm_caller=failing_llm)
        self.assertIn("Fallback Static Check", fb_res)
        self.assertIn("shell=True", fb_res)

    def test_tools_dispatch_dev_skills(self):
        """JarvisTools.execute dispatches git_auto_commit and review_code properly."""
        tools = JarvisTools(workspace_dir=self.repo_dir)
        self._init_git_repo()
        (self.repo_dir / "mod.py").write_text("x = 42\n", encoding="utf-8")

        with patch("core.dev_skills._default_llm_chat", return_value="feat: add mod constant"):
            out_commit = tools.execute("git_auto_commit", {"repo_path": ".", "dry_run": True})
            self.assertIn("[DRY RUN]", out_commit)
            self.assertIn("feat: add mod constant", out_commit)

        with patch("core.dev_skills._default_llm_chat", return_value="Looks clean. Approve."):
            out_review = tools.execute("review_code", {"target_path": "mod.py", "mode": "file"})
            self.assertIn("Looks clean. Approve.", out_review)


if __name__ == "__main__":
    unittest.main()
