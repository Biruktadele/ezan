"""
Unit Tests for Stage 2 Subagent Orchestration & Task Delegation.
"""

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.delegation import TaskDelegator
from core.tools import JarvisTools


class TestTaskDelegation(unittest.TestCase):
    def _make_stub_delegator(self):
        calls = []

        def fake_exec(tool_name, args):
            calls.append((tool_name, args))
            if tool_name == "web_search":
                return f"Search summary for {args.get('query')}"
            if tool_name == "review_code":
                return f"Code review OK for {args.get('target_path')} ({args.get('mode')})"
            if tool_name == "get_system_status":
                return "GPU: RTX 4070 OK"
            if tool_name == "list_open_windows":
                return "Windows: kitty, obsidian"
            return "unknown"

        return TaskDelegator(tools_executor=fake_exec, max_workers=3), calls

    def test_single_worker_roles(self):
        delegator, calls = self._make_stub_delegator()

        r_out = delegator.delegate(role="research", task="Lookup Hyprland IPC", target="Hyprland IPC")
        self.assertIn("Research · Completed", r_out)
        self.assertIn("Search summary for Hyprland IPC", r_out)

        c_out = delegator.delegate(role="code", task="Inspect brain", target="core/brain.py")
        self.assertIn("Code · Completed", c_out)
        self.assertIn("file", c_out)

        s_out = delegator.delegate(role="system", task="Health check")
        self.assertIn("System · Completed", s_out)
        self.assertIn("GPU: RTX 4070 OK", s_out)
        self.assertIn("Windows: kitty, obsidian", s_out)

        bad_out = delegator.delegate(role="invalid_role", task="Test")
        self.assertIn("Failed", bad_out)
        self.assertIn("Unsupported worker role", bad_out)

        self.assertGreaterEqual(len(calls), 4)

    def test_parallel_workflow_orchestration(self):
        delegator, calls = self._make_stub_delegator()
        report = delegator.run_workflow([
            {"role": "system", "task": "Check hardware"},
            {"role": "code", "task": "Review repo", "target": "."},
            {"role": "research", "task": "Lookup ArchWiki", "target": "Hyprland"},
        ])
        self.assertIn("Delegated Workflow Report:", report)
        self.assertIn("1. **System Worker** (Completed)", report)
        self.assertIn("2. **Code Worker** (Completed)", report)
        self.assertIn("3. **Research Worker** (Completed)", report)
        self.assertEqual(len(calls), 4)  # system calls 2 tools + code + research

    def test_tools_dispatch_delegate_task(self):
        tools = JarvisTools()
        tools._delegator = TaskDelegator(
            tools_executor=lambda name, args: f"stub:{name}:{args}",
            max_workers=2,
        )
        out = tools.execute("delegate_task", {"role": "research", "task": "check docs", "target": "ArchWiki"})
        self.assertIn("stub:web_search:", out)


if __name__ == "__main__":
    unittest.main()
