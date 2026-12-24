"""
Stage 2 End-to-End Verification Suite
Validates all Stage 2 pillars in live execution:
1. Tool Schema & Dispatcher Parity (Pydantic validation)
2. Session Checkpointing, Compaction & Episodic Memory (SQLite + ChromaDB)
3. Developer Skills (Git Auto-Committer & Automated Code Reviewer)
4. Custom Skill Registry & Script Execution (`repo_health`)
5. Headless Browser Research (`JarvisBrowser` via Playwright)
"""

import sys
import time
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from rich.console import Console
from rich.panel import Panel

console = Console()


def run_stage2_suite() -> bool:
    t0 = time.perf_counter()
    console.print(
        Panel.fit(
            "[bold cyan]J.A.R.V.I.S. // STAGE 2 END-TO-END VERIFICATION SUITE[/bold cyan]\n"
            "[dim]Schemas · Session Memory · Dev Skills · Skill Registry · Browser · Delegation[/dim]",
            border_style="cyan",
        )
    )

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for pattern in (
        "test_session_memory.py",
        "test_dev_skills.py",
        "test_skill_registry.py",
        "test_browser.py",
        "test_delegation.py",
    ):
        suite.addTests(loader.discover(start_dir=str(ROOT_DIR / "tests"), pattern=pattern))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    elapsed = time.perf_counter() - t0

    if result.wasSuccessful():
        console.print(
            Panel.fit(
                f"[bold green]STAGE 2 VERIFICATION PASSED: {result.testsRun}/{result.testsRun} tests in {elapsed:.2f}s[/bold green]",
                border_style="green",
            )
        )
        return True

    console.print(
        Panel.fit(
            f"[bold red]STAGE 2 VERIFICATION FAILED: {len(result.failures)} failures, {len(result.errors)} errors[/bold red]",
            border_style="red",
        )
    )
    return False


if __name__ == "__main__":
    ok = run_stage2_suite()
    sys.exit(0 if ok else 1)
