"""
Obsidian Vault & Local Notes Integration (Week 03).

Provides sandboxed read, search, and append operations against Biruk's
Obsidian vault (configured via `EZAN_OBSIDIAN_VAULT` env var), strictly blocking
any path traversal outside the vault root.
"""

import difflib
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from core.llm_providers import load_dotenv_file

load_dotenv_file()
DEFAULT_VAULT_PATH = Path(os.environ.get("EZAN_OBSIDIAN_VAULT") or (Path.home() / "Documents" / "Obsidian"))


class ObsidianVault:
    """Safe Markdown vault accessor scoped to a single root directory."""

    def __init__(self, vault_path: Path = DEFAULT_VAULT_PATH):
        self.vault_path = Path(vault_path).expanduser().resolve()

    def _safe_resolve(self, note_path: str) -> Optional[Path]:
        raw = (note_path or "").strip()
        if not raw:
            return None
        candidate = (self.vault_path / raw).resolve()
        try:
            candidate.relative_to(self.vault_path)
        except ValueError:
            return None
        if candidate.suffix.lower() != ".md":
            candidate = candidate.with_suffix(".md")
            try:
                candidate.relative_to(self.vault_path)
            except ValueError:
                return None
        return candidate

    def _iter_notes(self) -> List[Path]:
        if not self.vault_path.exists():
            return []
        return sorted(
            p for p in self.vault_path.rglob("*.md")
            if ".obsidian" not in p.parts and ".trash" not in p.parts
        )

    def _find_note(self, note_path: str) -> Optional[Path]:
        direct = self._safe_resolve(note_path)
        if direct and direct.is_file():
            return direct
        if not self.vault_path.exists():
            return None

        target_low = Path(note_path or "").stem.lower().strip()
        notes = self._iter_notes()
        for p in notes:
            if p.stem.lower() == target_low or target_low in p.stem.lower():
                return p
        stems = {p.stem.lower(): p for p in notes}
        matches = difflib.get_close_matches(target_low, list(stems.keys()), n=1, cutoff=0.65)
        return stems[matches[0]] if matches else None

    def search_notes(self, query: str, limit: int = 6) -> str:
        """Search note titles and Markdown content inside the Obsidian vault (supports OR terms)."""
        if not self.vault_path.exists():
            return f"Obsidian vault not found at {self.vault_path}."
        raw_q = (query or "").strip()
        if not raw_q:
            return "Please provide a search query for your Obsidian notes."

        # Split boolean-style OR queries (e.g. "birth day OR birthday") into clean terms
        clauses = [c.strip().lower() for c in re.split(r"\s+(?:OR|\|)\s+", raw_q, flags=re.IGNORECASE) if c.strip()]
        if not clauses:
            clauses = [raw_q.lower()]
        tokens = [t for c in clauses for t in c.split() if len(t) >= 2]

        hits: List[Dict[str, str]] = []
        for p in self._iter_notes():
            rel = str(p.relative_to(self.vault_path))
            stem_low = p.stem.lower()
            rel_low = rel.lower()
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            text_low = text.lower()

            score = None
            matched_term = None
            for c in clauses:
                if c in stem_low or c in rel_low:
                    score = 0
                    matched_term = c
                    break
                if c in text_low:
                    score = 1 if score is None else min(score, 1)
                    matched_term = matched_term or c
            if score is None and len(tokens) > 1:
                if any(t in stem_low or t in rel_low for t in tokens):
                    score = 2
                    matched_term = next(t for t in tokens if t in stem_low or t in rel_low)
                elif all(t in text_low for t in tokens):
                    score = 3
                    matched_term = tokens[0]

            if score is not None:
                body_idx = text_low.find(matched_term) if matched_term else -1
                snippet = ""
                if body_idx != -1:
                    start = max(0, body_idx - 50)
                    end = min(len(text), body_idx + 110)
                    snippet = text[start:end].replace("\n", " ").strip()
                hits.append({"path": rel, "snippet": snippet, "score": score})

        if not hits:
            return f"No Obsidian notes matched '{raw_q}'."

        hits.sort(key=lambda h: (h["score"], h["path"]))
        lines = [f"Found {min(len(hits), limit)} Obsidian note(s) matching '{raw_q}':"]
        for idx, h in enumerate(hits[:limit], start=1):
            lines.append(f"{idx}. **{h['path']}**")
            if h["snippet"]:
                lines.append(f"   {h['snippet']}...")
        return "\n".join(lines)

    def read_note(self, note_path: str, max_chars: int = 4000) -> str:
        """Read a Markdown note from the vault by path or fuzzy name."""
        if not self.vault_path.exists():
            return f"Obsidian vault not found at {self.vault_path}."
        raw_path = (note_path or "").strip()
        if "\x00" in raw_path:
            return "[ERROR] Access denied: invalid path."
        if ".." in raw_path or Path(raw_path).is_absolute():
            resolved = self._safe_resolve(raw_path)
            if resolved is None:
                return "[ERROR] Access denied: path is outside the Obsidian vault."
        found = self._find_note(raw_path)
        if not found:
            return f"Note '{note_path}' was not found in your Obsidian vault."
        try:
            text = found.read_text(encoding="utf-8", errors="ignore")
        except Exception as exc:
            return f"[ERROR] Could not read note: {exc}"
        rel = found.relative_to(self.vault_path)
        if len(text) > max_chars:
            text = text[:max_chars] + "\n... [truncated]"
        return f"**{rel}**\n\n{text}"

    def append_note(self, note_path: str, content: str, heading: str = "") -> str:
        """Append a clean Markdown line/block to a note inside the Obsidian vault."""
        body = (content or "").strip()
        # Avoid duplicating the heading if the LLM repeated it inside `content`
        heading_clean = (heading or "").strip()
        if heading_clean and body.lower().startswith(heading_clean.lower()):
            body = body[len(heading_clean):].lstrip("\r\n ").strip()
        if not body:
            return "[ERROR] Cannot append empty content to a note."
        target = self._safe_resolve(note_path)
        if target is None:
            return "[ERROR] Invalid note path or path traversal blocked."

        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = f"- [{stamp}] {body}" if not body.startswith(("-", "*", "#", ">")) else body

        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            existing = target.read_text(encoding="utf-8", errors="ignore")
            if heading.strip() and heading.strip().lower() in existing.lower():
                lines = existing.splitlines()
                inserted = False
                new_lines = []
                h_low = heading.strip().lower()
                for i, ln in enumerate(lines):
                    new_lines.append(ln)
                    if not inserted and ln.strip().lower() == h_low:
                        new_lines.append(entry)
                        inserted = True
                target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            else:
                sep = "\n\n" if heading.strip() else "\n"
                block = f"{heading.strip()}\n{entry}" if heading.strip() else entry
                target.write_text(existing.rstrip() + sep + block + "\n", encoding="utf-8")
        else:
            header = f"{heading.strip()}\n" if heading.strip() else f"# {target.stem}\n\n"
            target.write_text(header + entry + "\n", encoding="utf-8")

        rel = target.relative_to(self.vault_path)
        return f"Updated Obsidian note **{rel}** successfully."
