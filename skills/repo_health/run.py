#!/usr/bin/env python3
"""Sample declarative JARVIS custom skill: Python syntax & test file audit."""

import json
import os
import py_compile
import sys
from pathlib import Path


def main():
    raw = sys.stdin.read().strip() or os.environ.get("JARVIS_SKILL_ARGS", "{}")
    args = json.loads(raw) if raw else {}
    workspace = Path(os.environ.get("JARVIS_WORKSPACE", ".")).resolve()
    target_raw = args.get("target_dir", ".")
    target = Path(target_raw).expanduser()
    if not target.is_absolute():
        target = (workspace / target).resolve()

    if not target.exists():
        print(f"Target directory does not exist: {target}")
        sys.exit(1)

    py_files = [
        p for p in target.rglob("*.py")
        if "venv" not in p.parts and "__pycache__" not in p.parts
    ]
    syntax_errors = []
    test_files = []
    for p in sorted(py_files):
        if p.name.startswith("test_"):
            test_files.append(str(p.relative_to(target)))
        try:
            py_compile.compile(str(p), doraise=True)
        except py_compile.PyCompileError as exc:
            syntax_errors.append(f"{p.relative_to(target)}: {exc.msg}")

    print(f"Repo Health Audit ({target}):")
    print(f"- Python files scanned: {len(py_files)}")
    print(f"- Test modules found ({len(test_files)}): {', '.join(test_files) if test_files else 'none'}")
    if syntax_errors:
        print(f"- Syntax errors ({len(syntax_errors)}):")
        for err in syntax_errors:
            print(f"  * {err}")
        sys.exit(1)
    print("- Syntax check: ALL CLEAN (0 errors)")


if __name__ == "__main__":
    main()
