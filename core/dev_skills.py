"""
Developer Skills & Tool Schema Validation Module.

Provides Stage 2 autonomous developer workflows:
1. `git_auto_commit`: Inspects Git status/diff and generates Conventional Commit messages
   with safe dry-run preview by default.
2. `review_code`: Reviews a target file or Git diff for bugs, security risks, and edge cases.
3. `validate_tool_schemas`: Validates AVAILABLE_TOOLS schemas with Pydantic and verifies
   parity with `JarvisTools.execute()`.
"""

import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Set, Tuple

import ollama
from pydantic import BaseModel, Field, ValidationError, model_validator

from config import BASE_DIR, LLM_MODEL, LLM_THINK

MAX_DIFF_CHARS = 6500
MAX_FILE_REVIEW_CHARS = 8000
VALID_JSON_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


# ----------------------------------------------------------------------
# Pydantic Schema Models for Tool Validation
# ----------------------------------------------------------------------

class ToolPropertySchema(BaseModel):
    type: str
    description: Optional[str] = None
    enum: Optional[List[Any]] = None

    @model_validator(mode="after")
    def _check_type(self) -> "ToolPropertySchema":
        if self.type not in VALID_JSON_TYPES:
            raise ValueError(f"Unsupported JSON schema property type: {self.type!r}")
        return self


class ToolParametersSchema(BaseModel):
    type: Literal["object"]
    properties: Dict[str, ToolPropertySchema] = Field(default_factory=dict)
    required: List[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_required_in_properties(self) -> "ToolParametersSchema":
        missing = [r for r in self.required if r not in self.properties]
        if missing:
            raise ValueError(f"Required fields missing from properties: {missing}")
        return self


class ToolFunctionSchema(BaseModel):
    name: str = Field(min_length=1)
    description: str = Field(min_length=5)
    parameters: ToolParametersSchema


class ToolDefinitionSchema(BaseModel):
    type: Literal["function"]
    function: ToolFunctionSchema


def validate_tool_schemas(
    available_tools: List[Dict[str, Any]],
    supported_names: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """
    Validate all Ollama tool definitions against Pydantic schemas and verify
    that declared tool names match the runtime dispatcher.
    """
    errors: List[str] = []
    seen_names: Set[str] = set()

    for idx, entry in enumerate(available_tools):
        try:
            parsed = ToolDefinitionSchema.model_validate(entry)
            name = parsed.function.name
            if not re.match(r"^[a-z][a-z0-9_]*$", name):
                errors.append(f"Tool #{idx} ({name!r}): name must be lowercase snake_case.")
            if name in seen_names:
                errors.append(f"Tool #{idx} ({name!r}): duplicate tool name.")
            seen_names.add(name)
        except ValidationError as exc:
            raw_name = (
                entry.get("function", {}).get("name", f"index_{idx}")
                if isinstance(entry, dict)
                else f"index_{idx}"
            )
            errors.append(f"Tool '{raw_name}': {exc}")

    if supported_names is not None:
        missing_handlers = sorted(seen_names - supported_names)
        orphan_handlers = sorted(supported_names - seen_names)
        if missing_handlers:
            errors.append(f"Declared in AVAILABLE_TOOLS without handler: {missing_handlers}")
        if orphan_handlers:
            errors.append(f"Registered handler missing schema in AVAILABLE_TOOLS: {orphan_handlers}")

    return {
        "valid": len(errors) == 0,
        "tool_count": len(seen_names),
        "tools": sorted(seen_names),
        "errors": errors,
    }


# ----------------------------------------------------------------------
# Git & Code Inspection Helpers
# ----------------------------------------------------------------------

def _resolve_target(target_path: str, base_dir: Path = BASE_DIR) -> Path:
    raw = (target_path or ".").strip()
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = (Path(base_dir) / p).resolve()
    else:
        p = p.resolve()
    return p


def _run_git(args: List[str], cwd: Path, timeout: int = 12) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _is_git_repo(path: Path) -> bool:
    work_dir = path if path.is_dir() else path.parent
    if not work_dir.exists():
        return False
    try:
        res = _run_git(["rev-parse", "--is-inside-work-tree"], cwd=work_dir)
        return res.returncode == 0 and res.stdout.strip() == "true"
    except Exception:
        return False


def _git_root(path: Path) -> Optional[Path]:
    work_dir = path if path.is_dir() else path.parent
    try:
        res = _run_git(["rev-parse", "--show-toplevel"], cwd=work_dir)
        if res.returncode == 0 and res.stdout.strip():
            return Path(res.stdout.strip()).resolve()
    except Exception:
        pass
    return None


def _truncate_text(text: str, max_chars: int) -> Tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + "\n... [truncated for context budget]", True


def _default_llm_chat(model: str, system_prompt: str, user_prompt: str) -> str:
    low = (model or "").lower()
    extra = {"think": LLM_THINK} if any(t in low for t in ("qwen3", "deepseek-r1")) else {}
    resp = ollama.chat(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        **extra,
    )
    return (resp.get("message", {}).get("content") or "").strip()


def _fallback_commit_message(status_lines: List[str]) -> str:
    """Deterministic fallback commit message if local LLM call fails."""
    files: List[str] = []
    has_tests = False
    has_docs = False
    for line in status_lines:
        entry = line[3:].strip() if len(line) > 3 else line.strip()
        if entry:
            files.append(entry)
            lower = entry.lower()
            if "test" in lower:
                has_tests = True
            if lower.endswith(".md") or "doc" in lower:
                has_docs = True

    prefix = "test" if (has_tests and len(files) <= 2) else ("docs" if has_docs and len(files) <= 2 else "chore")
    if len(files) == 1:
        subject = f"{prefix}: update {Path(files[0]).name}"
    else:
        subject = f"{prefix}: update {len(files)} file(s)"
    bullets = "\n".join(f"- Update {f}" for f in files[:8])
    return f"{subject}\n\n{bullets}" if bullets else subject


def _clean_commit_message(raw_msg: str) -> str:
    """Strip markdown fences or chatter from an LLM-generated commit message."""
    text = raw_msg.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    # Remove wrapping quotes if present
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
        text = text[1:-1].strip()
    return text


# ----------------------------------------------------------------------
# Public Developer Skills
# ----------------------------------------------------------------------

def git_auto_commit(
    repo_path: str = ".",
    dry_run: bool = True,
    stage_all: bool = True,
    model: str = LLM_MODEL,
    base_dir: Path = BASE_DIR,
    llm_caller: Optional[Callable[[str, str, str], str]] = None,
) -> str:
    """
    Inspect Git status/diff in `repo_path`, synthesize a Conventional Commit message,
    and optionally stage + commit changes (`dry_run=False`).
    """
    target = _resolve_target(repo_path, base_dir=base_dir)
    if not target.exists():
        return f"[ERROR] Path does not exist: {target}"
    if not _is_git_repo(target):
        return f"[NOTICE] '{target}' is not inside a Git repository."

    root = _git_root(target) or (target if target.is_dir() else target.parent)

    status_res = _run_git(["status", "--short"], cwd=root)
    if status_res.returncode != 0:
        return f"[ERROR] git status failed: {status_res.stderr.strip()}"

    status_lines = [ln for ln in status_res.stdout.splitlines() if ln.strip()]
    if not status_lines:
        return f"[NOTICE] Working tree in '{root}' is clean; nothing to commit."

    if not dry_run and stage_all:
        add_res = _run_git(["add", "-A"], cwd=root)
        if add_res.returncode != 0:
            return f"[ERROR] git add failed: {add_res.stderr.strip()}"

    # Collect diff context without mutating the index during dry_run
    staged_diff = _run_git(["diff", "--cached", "--no-color"], cwd=root).stdout
    unstaged_diff = "" if (not dry_run and stage_all) else _run_git(["diff", "--no-color"], cwd=root).stdout

    combined_diff = "\n".join(part for part in (staged_diff, unstaged_diff) if part.strip())
    if not combined_diff.strip():
        combined_diff = "(Untracked or binary changes only; see git status below)"

    diff_excerpt, was_truncated = _truncate_text(combined_diff, MAX_DIFF_CHARS)
    status_block = "\n".join(status_lines[:40])

    sys_prompt = (
        "You are a senior software engineer writing a Git Conventional Commit message. "
        "Output ONLY the commit message (no markdown code fences, no preamble). "
        "Line 1: <type>: <concise imperative summary <= 72 chars> using types feat, fix, refactor, docs, test, or chore. "
        "Follow with a blank line and 2-4 brief bullet points summarizing the key changes."
    )
    user_prompt = (
        f"Repository: {root.name}\n"
        f"Changed files (git status --short):\n{status_block}\n\n"
        f"Diff:\n{diff_excerpt}"
    )

    caller = llm_caller or _default_llm_chat
    commit_msg = ""
    try:
        commit_msg = _clean_commit_message(caller(model, sys_prompt, user_prompt))
    except Exception:
        commit_msg = ""

    if not commit_msg:
        commit_msg = _fallback_commit_message(status_lines)

    subject = commit_msg.splitlines()[0].strip()
    body = "\n".join(commit_msg.splitlines()[1:]).strip()

    if dry_run:
        trunc_note = "\n(Note: Diff was truncated to fit context budget.)" if was_truncated else ""
        return (
            f"[DRY RUN] Git Auto-Commit Preview for '{root}'\n"
            f"Changed files ({len(status_lines)}):\n{status_block}\n\n"
            f"Proposed Commit Message:\n{commit_msg}{trunc_note}\n\n"
            f"Re-run with dry_run=false to stage and commit."
        )

    if not stage_all:
        # Ensure something is actually staged when stage_all=False
        staged_check = _run_git(["diff", "--cached", "--name-only"], cwd=root).stdout.strip()
        if not staged_check:
            return "[NOTICE] No staged changes to commit (stage_all=False)."

    commit_args = ["commit", "-m", subject]
    if body:
        commit_args.extend(["-m", body])

    commit_res = _run_git(commit_args, cwd=root)
    if commit_res.returncode != 0:
        err = commit_res.stderr.strip() or commit_res.stdout.strip()
        return f"[ERROR] git commit failed: {err}"

    sha_res = _run_git(["rev-parse", "--short", "HEAD"], cwd=root)
    commit_sha = sha_res.stdout.strip() if sha_res.returncode == 0 else "HEAD"
    return (
        f"[SUCCESS] Committed {commit_sha} in '{root.name}': {subject}\n"
        f"Files ({len(status_lines)}):\n{status_block}"
    )


def _fallback_static_review(content: str, label: str) -> str:
    """Minimal heuristic check if local LLM review is unavailable."""
    findings: List[str] = []
    if "except Exception:\n        pass" in content or "except:\n" in content:
        findings.append("- Broad silent exception handler (`except` / `pass`) may hide runtime errors.")
    if "shell=True" in content:
        findings.append("- Uses `shell=True`; verify inputs cannot be shell-injected.")
    if "TODO" in content or "FIXME" in content:
        findings.append("- Contains unresolved `TODO`/`FIXME` markers.")
    if not findings:
        findings.append("- No obvious static anti-patterns detected (LLM reviewer unavailable).")
    return f"Code Review ({label}) [Fallback Static Check]:\n" + "\n".join(findings)


def review_code(
    target_path: str = ".",
    mode: str = "diff",
    model: str = LLM_MODEL,
    base_dir: Path = BASE_DIR,
    llm_caller: Optional[Callable[[str, str, str], str]] = None,
) -> str:
    """
    Review code changes or a specific file for bugs, security risks, edge cases, and style.

    Modes:
      - 'diff': Uncommitted working tree + staged diff (auto-switches to 'file' if target_path is a file and mode wasn't forced)
      - 'staged': Staged diff only (`git diff --cached`)
      - 'last_commit': Latest commit patch (`git show HEAD`)
      - 'file': Full file contents with line numbers
    """
    target = _resolve_target(target_path, base_dir=base_dir)
    if not target.exists():
        return f"[ERROR] Target path does not exist: {target}"

    mode_norm = (mode or "diff").strip().lower()
    if target.is_file() and mode_norm == "diff":
        # If caller passed a specific file and left mode at default 'diff', check git diff for that file first;
        # if no diff (or not a git repo), fall back to reviewing the file directly.
        if _is_git_repo(target):
            root = _git_root(target) or target.parent
            rel = target.relative_to(root)
            diff_out = _run_git(["diff", "HEAD", "--", str(rel)], cwd=root).stdout
            if not diff_out.strip():
                mode_norm = "file"
        else:
            mode_norm = "file"

    review_label = str(target)
    payload = ""

    if mode_norm == "file":
        if not target.is_file():
            return f"[ERROR] '{target}' is not a regular file."
        try:
            raw = target.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            return f"[ERROR] Failed to read '{target}': {exc}"
        if not raw.strip():
            return f"[NOTICE] File '{target}' is empty; nothing to review."
        numbered = "\n".join(f"{i:4d}: {ln}" for i, ln in enumerate(raw.splitlines(), start=1))
        payload, truncated = _truncate_text(numbered, MAX_FILE_REVIEW_CHARS)
        review_label = f"file: {target.name}" + (" (truncated)" if truncated else "")
    else:
        if not _is_git_repo(target):
            return f"[NOTICE] '{target}' is not inside a Git repository. Pass a file path or use mode='file'."
        root = _git_root(target) or (target if target.is_dir() else target.parent)
        path_filter: List[str] = []
        if target != root:
            try:
                path_filter = ["--", str(target.relative_to(root))]
            except ValueError:
                path_filter = []

        if mode_norm == "staged":
            diff_out = _run_git(["diff", "--cached", "--no-color", *path_filter], cwd=root).stdout
            review_label = f"staged diff ({root.name})"
        elif mode_norm == "last_commit":
            diff_out = _run_git(["show", "--no-color", "HEAD", *path_filter], cwd=root).stdout
            review_label = f"last commit ({root.name})"
        else:
            # Combine staged + unstaged diff against HEAD when HEAD exists, else plain diff
            has_head = _run_git(["rev-parse", "--verify", "HEAD"], cwd=root).returncode == 0
            if has_head:
                diff_out = _run_git(["diff", "HEAD", "--no-color", *path_filter], cwd=root).stdout
            else:
                staged = _run_git(["diff", "--cached", "--no-color", *path_filter], cwd=root).stdout
                unstaged = _run_git(["diff", "--no-color", *path_filter], cwd=root).stdout
                diff_out = "\n".join(p for p in (staged, unstaged) if p.strip())
            review_label = f"working diff ({root.name})"

        if not diff_out.strip():
            return f"[NOTICE] No changes found for {review_label}."
        payload, truncated = _truncate_text(diff_out, MAX_DIFF_CHARS)
        if truncated:
            review_label += " (truncated)"

    sys_prompt = (
        "You are a meticulous senior code reviewer. Review the provided code/diff concisely. "
        "Focus ONLY on concrete issues with exact file/line references:\n"
        "1. Critical Bugs / Logic Errors\n"
        "2. Security / Safety Risks\n"
        "3. Edge Cases & Error Handling\n"
        "4. Brief Positive Note / Verdict (Approve or Request Changes).\n"
        "Avoid nitpicks or rewriting unchanged code."
    )
    user_prompt = f"Review target: {review_label}\n\n```text\n{payload}\n```"

    caller = llm_caller or _default_llm_chat
    try:
        review_text = caller(model, sys_prompt, user_prompt).strip()
        if review_text:
            return f"Code Review ({review_label}):\n{review_text}"
    except Exception:
        pass

    return _fallback_static_review(payload, review_label)
