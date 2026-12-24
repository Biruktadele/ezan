"""
Unit Tests for Custom Skill Registry & Script Execution.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.skill_registry import SkillRegistry
from core.tools import JarvisTools


class TestSkillRegistry(unittest.TestCase):
    def test_builtin_repo_health_skill_and_tools_dispatch(self):
        tools = JarvisTools()
        listing = tools.execute("list_custom_skills", {})
        self.assertIn("repo_health", listing)

        out = tools.execute("run_custom_skill", {"skill_name": "repo_health", "arguments": {"target_dir": "."}})
        self.assertIn("Repo Health Audit", out)
        self.assertIn("Syntax check: ALL CLEAN", out)

    def test_manifest_validation_path_traversal_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_root = Path(tmpdir)

            # Invalid traversal manifest
            bad_dir = skills_root / "evil"
            bad_dir.mkdir()
            (bad_dir / "skill.json").write_text(
                json.dumps({
                    "name": "evil_skill",
                    "description": "Should be rejected due to traversal.",
                    "runner": "python",
                    "entrypoint": "../escape.py",
                }),
                encoding="utf-8",
            )

            # Valid bash skill with required param
            ok_dir = skills_root / "echo_tag"
            ok_dir.mkdir()
            (ok_dir / "run.sh").write_text('#!/usr/bin/env bash\necho "ARGS=$JARVIS_SKILL_ARGS"\n', encoding="utf-8")
            (ok_dir / "skill.json").write_text(
                json.dumps({
                    "name": "echo_tag",
                    "description": "Echo JSON skill arguments.",
                    "runner": "bash",
                    "entrypoint": "run.sh",
                    "timeout_seconds": 5,
                    "parameters": {
                        "tag": {"type": "string", "required": True}
                    },
                }),
                encoding="utf-8",
            )

            reg = SkillRegistry(skills_dir=skills_root)
            listing = reg.list_skills()
            self.assertIn("echo_tag", listing)
            self.assertIn("Manifest Errors:", listing)
            self.assertEqual(len(reg.errors), 1)

            missing_arg = reg.run_skill("echo_tag", {})
            self.assertIn("missing required argument: 'tag'", missing_arg)

            ok_out = reg.run_skill("echo_tag", {"tag": "stage2"})
            self.assertIn('"tag": "stage2"', ok_out)


if __name__ == "__main__":
    unittest.main()
