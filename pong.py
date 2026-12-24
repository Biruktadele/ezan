#!/usr/bin/env python3
"""
CYBERPONG Launcher
Executes the CyberPong game in the project's virtual environment.
"""
import sys
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV_PYTHON = BASE_DIR / "venv" / "bin" / "python"
GAME_SCRIPT = BASE_DIR / "games" / "cyber_pong.py"

python_bin = str(VENV_PYTHON) if VENV_PYTHON.exists() else sys.executable

# Launch CYBERPONG using the virtual environment
subprocess.run([python_bin, str(GAME_SCRIPT)] + sys.argv[1:])
