"""
Secure Commander -> Claude Code Delegation Bridge for EZAN.

Architecture:
  EZAN's local model (`qwen3.5:9b`) / Gemini router acts as the voice & HUD
  **commander** and delegates heavy engineering, multi-file refactoring, deep
  analysis, or long writing tasks to the locally authenticated **Claude Code**
  CLI (`claude -p`).

Security Design (Defense-in-Depth):
  1. Invoked strictly with `shell=False` (argv list) — zero shell injection.
  2. Two explicit modes:
       - `mode="read"` (default, runs immediately): `--permission-mode plan`
         (read-only planning, review, research, writing; cannot edit files).
       - `mode="execute"` (REFUSES unless `confirm=True`): `--permission-mode
         acceptEdits` scoped to validated `cwd` (blocks OS system directories
         and sensitive credential folders).
  3. `--no-session-persistence` avoids polluting interactive Claude history.
  4. Strips `EZAN_*`, `GEMINI_API_KEY`, and `OPENAI_*` env vars from the child
     process so delegated tasks cannot accidentally read or leak EZAN's social
     or cloud credentials, while preserving Claude's own OAuth auth/HOME/PATH.
  5. Redacts secrets from returned output, caps output length (12,000 chars),
     and enforces bounded timeout (15–300s, default 120s).
  6. Appends every invocation (confirmed or blocked) to a private local audit
     log (`data/claude_audit.jsonl`, chmod 600, gitignored).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config import BASE_DIR, DATA_DIR
from core.security import clamp_int, redact_secrets, validate_file_path

DEFAULT_CLAUDE_AUDIT_LOG = DATA_DIR / "claude_audit.jsonl"
DEFAULT_TIMEOUT_SECS = 120
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
MAX_OUTPUT_CHARS = 12000
MAX_PROMPT_CHARS = 16000
ALLOWED_MODES = {"read", "plan", "execute"}

_STRIP_ENV_PREFIXES = ("EZAN_", "GEMINI_", "OPENAI_", "TELEGRAM_", "DISCORD_", "INSTAGRAM_", "TIKTOK_", "REDDIT_")


def find_claude_binary() -> Optional[str]:
    """Locate the installed Claude Code CLI binary."""
    found = shutil.which("claude")
    if found:
        return found
    fallback = Path.home() / ".npm-global" / "bin" / "claude"
    if fallback.is_file() and os.access(fallback, os.X_OK):
        return str(fallback)
    return None


def build_sanitized_claude_env(base_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Strip EZAN/social/cloud secrets while preserving Claude Code's own auth & PATH."""
    src = dict(os.environ if base_env is None else base_env)
    return {
        k: v
        for k, v in src.items()
        if not any(k.upper().startswith(p) for p in _STRIP_ENV_PREFIXES)
    }


def validate_working_dir(cwd: str, default_dir: Path = BASE_DIR) -> Tuple[bool, Optional[Path], Optional[str]]:
    raw = str(cwd or "").strip()
    if not raw:
        return True, Path(default_dir).resolve(), None
    ok, target, err = validate_file_path(raw, base_dir=default_dir, mode="write")
    if not ok or target is None:
        return False, None, err or "Invalid working directory."
    if not target.is_dir():
        return False, None, f"Working directory does not exist: {target}"
    return True, target, None


class ClaudeBridge:
    """Secure subprocess bridge from EZAN Commander to local Claude Code CLI."""

    def __init__(
        self,
        base_dir: Path = BASE_DIR,
        audit_log_path: Optional[Path] = None,
    ):
        self.base_dir = Path(base_dir)
        self.audit_log_path = Path(audit_log_path) if audit_log_path else DEFAULT_CLAUDE_AUDIT_LOG

    def _audit(self, mode: str, cwd: str, status: str, duration_s: float, detail: str = "") -> None:
        try:
            self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "mode": mode,
                "cwd": str(cwd or ""),
                "status": status,
                "duration_s": round(duration_s, 2),
                "detail": redact_secrets(str(detail or "")[:200]),
            }
            existed = self.audit_log_path.exists()
            with self.audit_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            if not existed:
                os.chmod(self.audit_log_path, 0o600)
        except Exception:
            pass

    def delegate(
        self,
        prompt: str,
        mode: str = "read",
        cwd: str = "",
        model: str = "",
        timeout: int = DEFAULT_TIMEOUT_SECS,
        confirm: bool = False,
    ) -> str:
        clean_prompt = str(prompt or "").strip()
        if not clean_prompt:
            return "[ERROR] 'prompt' cannot be empty for claude_delegate."
        if len(clean_prompt) > MAX_PROMPT_CHARS:
            return f"[ERROR] Prompt exceeds {MAX_PROMPT_CHARS}-character safety limit."

        norm_mode = (mode or "read").strip().lower()
        if norm_mode not in ALLOWED_MODES:
            return f"[ERROR] Invalid mode '{mode}'. Use 'read' (plan/analysis) or 'execute' (file edits, confirm=true)."
        is_execute = norm_mode == "execute"

        ok_dir, target_dir, dir_err = validate_working_dir(cwd, default_dir=self.base_dir)
        if not ok_dir or target_dir is None:
            self._audit(norm_mode, cwd, "blocked_cwd", 0.0, dir_err or "")
            return f"[BLOCKED] {dir_err}"

        # Strict confirmation gate for edit/execute mode
        if is_execute and not confirm:
            preview = clean_prompt.replace("\n", " ")[:200]
            self._audit(norm_mode, str(target_dir), "blocked_unconfirmed", 0.0, preview)
            return (
                f"[CONFIRMATION REQUIRED] Refusing to run Claude in 'execute' (edit) mode without confirm=true.\n"
                f"Workspace: {target_dir}\n"
                f"Task preview: {redact_secrets(preview)}\n"
                f"Ask Biruk for explicit approval before calling claude_delegate(mode='execute', ..., confirm=true), "
                f"or use mode='read' for safe planning/analysis."
            )

        claude_bin = find_claude_binary()
        if not claude_bin:
            return "[ERROR] Claude Code CLI ('claude') not found on PATH."

        perm_mode = "acceptEdits" if is_execute else "plan"
        cmd: List[str] = [
            claude_bin,
            "-p",
            clean_prompt,
            "--permission-mode",
            perm_mode,
            "--no-session-persistence",
            "--output-format",
            "text",
        ]
        clean_model = str(model or os.environ.get("EZAN_CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL)).strip()
        if clean_model:
            cmd.extend(["--model", clean_model])

        safe_timeout = clamp_int(timeout, default=DEFAULT_TIMEOUT_SECS, min_val=15, max_val=300)
        start = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(target_dir),
                env=build_sanitized_claude_env(),
                capture_output=True,
                text=True,
                timeout=safe_timeout,
                shell=False,
            )
            elapsed = time.monotonic() - start
        except subprocess.TimeoutExpired:
            elapsed = time.monotonic() - start
            self._audit(norm_mode, str(target_dir), "timeout", elapsed, f"timed out after {safe_timeout}s")
            return f"[ERROR] Claude task timed out after {safe_timeout}s."
        except Exception as exc:
            elapsed = time.monotonic() - start
            msg = redact_secrets(str(exc))
            self._audit(norm_mode, str(target_dir), "error", elapsed, msg)
            return f"[ERROR] Failed to launch Claude Code: {msg}"

        stdout = redact_secrets((proc.stdout or "").strip())
        stderr = redact_secrets((proc.stderr or "").strip())
        if proc.returncode != 0:
            err_detail = (stderr or stdout or f"exit code {proc.returncode}")[:800]
            self._audit(norm_mode, str(target_dir), "error", elapsed, err_detail)
            return f"[ERROR] Claude Code exited ({proc.returncode}): {err_detail}"

        if len(stdout) > MAX_OUTPUT_CHARS:
            stdout = stdout[:MAX_OUTPUT_CHARS] + "\n... [output truncated]"
        if not stdout:
            stdout = "(Claude completed with no text output.)"

        self._audit(norm_mode, str(target_dir), "ok", elapsed, clean_prompt[:120])
        mode_tag = "EXECUTE" if is_execute else "READ/PLAN"
        return f"Claude Code Result ({mode_tag} · {elapsed:.1f}s · {target_dir.name}):\n\n{stdout}"
