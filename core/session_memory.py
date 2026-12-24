"""
Conversational Checkpointing, Token-Limit Management & Episodic Memory Module.

Provides:
1. Multi-turn session checkpointing in SQLite (`data/sessions/jarvis_sessions.db`)
   so conversations survive restarts and can be resumed, listed, or switched.
2. Token-limit estimation and smart history compaction that preserves the system
   prompt, keeps recent turns intact (never splitting tool-call pairs), and
   summarizes/archives evicted turns.
3. Long-term Episodic Memory backed by SQLite + ChromaDB (`jarvis_episodes`
   collection via `nomic-embed-text`, with automatic keyword fallback).
"""

import json
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config import (
    CHROMA_DIR,
    CONTEXT_COMPACT_TARGET,
    CONTEXT_TOKEN_LIMIT,
    EMBED_MODEL,
    MAX_EPISODIC_RECALL,
    MIN_RECENT_MESSAGES,
    SESSION_DB_PATH,
)


def estimate_tokens(text: str) -> int:
    """Fast heuristic token estimator (~3.6 chars/token for English + code)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.6) + 1)


def estimate_message_tokens(msg: Dict[str, Any]) -> int:
    """Estimate tokens for a single Ollama/OpenAI chat message dictionary."""
    tokens = 6  # role + framing overhead
    content = msg.get("content") or ""
    tokens += estimate_tokens(str(content))
    tool_calls = msg.get("tool_calls")
    if tool_calls:
        try:
            tokens += estimate_tokens(json.dumps(tool_calls, default=str))
        except Exception:
            tokens += 64
    if msg.get("name"):
        tokens += estimate_tokens(str(msg["name"]))
    return tokens


def estimate_history_tokens(messages: List[Dict[str, Any]]) -> int:
    """Estimate total tokens across a full message list."""
    return sum(estimate_message_tokens(m) for m in messages)


def _extractive_summary(messages: List[Dict[str, Any]], max_chars: int = 900) -> str:
    """
    Deterministic fallback summarizer when an LLM call is unavailable or skipped.
    Extracts concise user intents and assistant conclusions from evicted turns.
    """
    snippets: List[str] = []
    for msg in messages:
        role = msg.get("role", "")
        content = (msg.get("display_content") or msg.get("content") or "").strip()
        if not content or role == "system":
            continue
        # Skip internal tool-result prompts injected by prompt-based tool mode
        if content.startswith("[TOOL RESULT for "):
            continue
        clean = re.sub(r"\s+", " ", content)
        if len(clean) > 140:
            clean = clean[:137] + "..."
        if role == "user":
            snippets.append(f"Biruk: {clean}")
        elif role == "assistant":
            # Skip raw JSON tool call blobs
            if clean.startswith("{") and '"tool"' in clean:
                continue
            snippets.append(f"JARVIS: {clean}")
        elif role == "tool":
            tname = msg.get("name", "tool")
            snippets.append(f"[Tool {tname} executed]")

    joined = " | ".join(snippets)
    if len(joined) > max_chars:
        joined = joined[: max_chars - 3] + "..."
    return joined


def _find_safe_tail_start(messages: List[Dict[str, Any]], candidate_idx: int) -> int:
    """
    Ensure we never start the kept recent tail in the middle of a tool-call sequence
    or on an orphan assistant/tool reply. Advances/rewinds to a `user` message boundary
    when possible.
    """
    n = len(messages)
    idx = max(1, min(candidate_idx, n))
    # Walk forward to the next clean 'user' message that is NOT a synthetic tool-result wrapper
    while idx < n:
        msg = messages[idx]
        role = msg.get("role")
        content = msg.get("content") or ""
        if role == "user" and not str(content).startswith("[TOOL RESULT for "):
            return idx
        idx += 1

    # If walking forward hit the end, walk backward from candidate_idx instead
    idx = max(1, min(candidate_idx, n - 1))
    while idx > 1:
        msg = messages[idx]
        role = msg.get("role")
        content = msg.get("content") or ""
        if role == "user" and not str(content).startswith("[TOOL RESULT for "):
            return idx
        idx -= 1
    return max(1, candidate_idx)


def compact_history(
    messages: List[Dict[str, Any]],
    max_tokens: int = CONTEXT_TOKEN_LIMIT,
    target_tokens: int = CONTEXT_COMPACT_TARGET,
    min_recent_messages: int = MIN_RECENT_MESSAGES,
    existing_summary: Optional[str] = None,
    summarizer: Optional[Callable[[List[Dict[str, Any]], Optional[str]], str]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str], List[Dict[str, Any]]]:
    """
    Compact conversation history when estimated tokens exceed `max_tokens`.

    Returns:
        (compacted_messages, updated_summary, evicted_messages)
    """
    if not messages:
        return messages, existing_summary, []

    total_tokens = estimate_history_tokens(messages)
    if total_tokens <= max_tokens:
        return messages, existing_summary, []

    system_msg = messages[0] if messages[0].get("role") == "system" else None
    body_start = 1 if system_msg is not None else 0
    body = messages[body_start:]

    # Filter out any previous synthetic summary message so we don't nest summaries
    prev_summary = existing_summary
    clean_body: List[Dict[str, Any]] = []
    for m in body:
        if m.get("role") == "system" and str(m.get("content", "")).startswith("[CONVERSATION SUMMARY"):
            if not prev_summary:
                prev_summary = str(m["content"]).split(":", 1)[-1].strip()
            continue
        clean_body.append(m)

    if len(clean_body) <= min_recent_messages:
        return messages, prev_summary, []

    # Determine how many recent messages to keep under `target_tokens`
    sys_tokens = estimate_message_tokens(system_msg) if system_msg else 0
    summary_budget = 300
    remaining_budget = max(400, target_tokens - sys_tokens - summary_budget)

    kept_count = 0
    running = 0
    for m in reversed(clean_body):
        m_tok = estimate_message_tokens(m)
        if kept_count >= min_recent_messages and (running + m_tok > remaining_budget):
            break
        running += m_tok
        kept_count += 1

    split_idx_in_body = max(0, len(clean_body) - kept_count)
    if split_idx_in_body == 0:
        return messages, prev_summary, []

    # Align split boundary to a clean user turn in clean_body
    # Wrap with dummy offset 0 -> _find_safe_tail_start expects index >= 1 if system exists
    padded = ([{"role": "system", "content": ""}] + clean_body)
    safe_padded_idx = _find_safe_tail_start(padded, split_idx_in_body + 1)
    safe_split = max(0, safe_padded_idx - 1)

    if safe_split == 0:
        return messages, prev_summary, []

    evicted = clean_body[:safe_split]
    kept = clean_body[safe_split:]

    if not evicted:
        return messages, prev_summary, []

    # Summarize evicted turns
    new_summary = ""
    if summarizer is not None:
        try:
            new_summary = (summarizer(evicted, prev_summary) or "").strip()
        except Exception:
            new_summary = ""

    if not new_summary:
        evicted_text = _extractive_summary(evicted)
        if prev_summary and evicted_text:
            new_summary = f"{prev_summary}\nRecent earlier context: {evicted_text}"
        else:
            new_summary = evicted_text or (prev_summary or "")
        if len(new_summary) > 1400:
            new_summary = "..." + new_summary[-1397:]

    compacted: List[Dict[str, Any]] = []
    if system_msg is not None:
        compacted.append(system_msg)
    if new_summary:
        compacted.append({
            "role": "system",
            "content": f"[CONVERSATION SUMMARY OF EARLIER TURNS]:\n{new_summary}",
        })
    compacted.extend(kept)

    return compacted, new_summary, evicted


def _normalize_tool_calls(tool_calls: Any) -> List[Dict[str, Any]]:
    """Convert Ollama Pydantic ToolCall objects into plain JSON-serializable dicts."""
    if not tool_calls or not isinstance(tool_calls, list):
        return []
    out: List[Dict[str, Any]] = []
    for tc in tool_calls:
        if isinstance(tc, dict):
            fn = tc.get("function")
            if isinstance(fn, dict) and fn.get("name"):
                out.append({
                    "function": {
                        "name": str(fn["name"]),
                        "arguments": fn.get("arguments") if isinstance(fn.get("arguments"), dict) else {},
                    }
                })
        elif hasattr(tc, "model_dump"):
            dumped = tc.model_dump()
            if isinstance(dumped, dict) and isinstance(dumped.get("function"), dict):
                out.append(dumped)
        elif hasattr(tc, "function"):
            fn = tc.function
            name = getattr(fn, "name", None)
            args = getattr(fn, "arguments", None)
            if name:
                out.append({"function": {"name": str(name), "arguments": dict(args) if isinstance(args, dict) else {}}})
    return out


class SessionMemoryManager:
    """
    Unified manager for:
    - Multi-turn session checkpointing (SQLite)
    - Long-term episodic memory (SQLite + optional ChromaDB vector store)
    - Context token-limit management
    """

    def __init__(
        self,
        db_path: Path = SESSION_DB_PATH,
        chroma_dir: Path = CHROMA_DIR,
        enable_vector_episodes: bool = True,
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.chroma_dir = Path(chroma_dir)
        self.enable_vector_episodes = enable_vector_episodes
        self._lock = threading.Lock()

        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()

        self._chroma_collection = None

    def _init_schema(self):
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    model TEXT NOT NULL,
                    summary TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    turn_count INTEGER DEFAULT 0,
                    token_estimate INTEGER DEFAULT 0,
                    is_archived INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    display_content TEXT,
                    tool_calls_json TEXT,
                    tool_name TEXT,
                    created_at REAL NOT NULL,
                    token_estimate INTEGER NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_session_seq
                    ON messages (session_id, seq);

                CREATE TABLE IF NOT EXISTS episodes (
                    episode_id TEXT PRIMARY KEY,
                    session_id TEXT,
                    kind TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL,
                    tags_json TEXT DEFAULT '[]',
                    importance REAL DEFAULT 1.0,
                    created_at REAL NOT NULL
                );
                """
            )
            self._conn.commit()

    def _get_episode_collection(self):
        """Lazy-load ChromaDB collection for semantic episodic memory."""
        if not self.enable_vector_episodes:
            return None
        if self._chroma_collection is not None:
            return self._chroma_collection
        try:
            import chromadb

            self.chroma_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(self.chroma_dir))
            self._chroma_collection = client.get_or_create_collection(name="jarvis_episodes")
            return self._chroma_collection
        except Exception:
            return None

    def _embed_text(self, text: str) -> Optional[List[float]]:
        """Generate embedding via Ollama nomic-embed-text, returning None on failure."""
        if not self.enable_vector_episodes:
            return None
        try:
            import ollama

            resp = ollama.embeddings(model=EMBED_MODEL, prompt=text)
            return resp.get("embedding")
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Session Checkpointing
    # ------------------------------------------------------------------

    @staticmethod
    def _generate_session_id() -> str:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        return f"sess_{stamp}_{uuid.uuid4().hex[:6]}"

    @staticmethod
    def _derive_title(messages: List[Dict[str, Any]], fallback: str = "New Session") -> str:
        for m in messages:
            if m.get("role") == "user":
                raw = (m.get("display_content") or m.get("content") or "").strip()
                if not raw or raw.startswith("[TOOL RESULT for "):
                    continue
                clean = re.sub(r"\s+", " ", raw)
                return clean[:56] + ("..." if len(clean) > 56 else "")
        return fallback

    def create_session(
        self,
        title: Optional[str] = None,
        model: str = "unknown",
        session_id: Optional[str] = None,
    ) -> str:
        sid = session_id or self._generate_session_id()
        now = time.time()
        clean_title = title or f"Session {time.strftime('%b %d %H:%M')}"
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO sessions
                    (session_id, title, model, summary, created_at, updated_at, turn_count, token_estimate, is_archived)
                VALUES (?, ?, ?, '', ?, ?, 0, 0, 0)
                """,
                (sid, clean_title, model, now, now),
            )
            self._conn.commit()
        return sid

    def save_checkpoint(
        self,
        session_id: str,
        history: List[Dict[str, Any]],
        model: str = "unknown",
        summary: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Persist conversation turns (excluding the dynamic base system prompt at index 0
        and synthetic summary message) atomically to SQLite.
        """
        now = time.time()
        persistable: List[Dict[str, Any]] = []
        extracted_summary = summary

        for idx, msg in enumerate(history):
            role = msg.get("role", "")
            content = msg.get("content") or ""
            # Skip base system prompt (re-injected dynamically on load)
            if idx == 0 and role == "system":
                continue
            # Extract synthetic summary instead of storing it as a raw turn
            if role == "system" and str(content).startswith("[CONVERSATION SUMMARY"):
                if extracted_summary is None:
                    extracted_summary = str(content).split(":\n", 1)[-1].strip()
                continue
            persistable.append(msg)

        turn_count = sum(
            1
            for m in persistable
            if m.get("role") == "user" and not str(m.get("content", "")).startswith("[TOOL RESULT for ")
        )
        token_est = estimate_history_tokens(persistable)
        if extracted_summary:
            token_est += estimate_tokens(extracted_summary)

        with self._lock:
            row = self._conn.execute(
                "SELECT title, summary FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()

            if row is None:
                final_title = title or self._derive_title(persistable)
                final_summary = extracted_summary or ""
                self._conn.execute(
                    """
                    INSERT INTO sessions
                        (session_id, title, model, summary, created_at, updated_at, turn_count, token_estimate, is_archived)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (session_id, final_title, model, final_summary, now, now, turn_count, token_est),
                )
            else:
                existing_title = row["title"]
                if title:
                    final_title = title
                elif existing_title.startswith("Session ") or existing_title == "New Session":
                    final_title = self._derive_title(persistable, fallback=existing_title)
                else:
                    final_title = existing_title
                final_summary = extracted_summary if extracted_summary is not None else (row["summary"] or "")
                self._conn.execute(
                    """
                    UPDATE sessions
                    SET title = ?, model = ?, summary = ?, updated_at = ?,
                        turn_count = ?, token_estimate = ?
                    WHERE session_id = ?
                    """,
                    (final_title, model, final_summary, now, turn_count, token_est, session_id),
                )

            self._conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            for seq, msg in enumerate(persistable):
                role = msg.get("role", "user")
                content = msg.get("content") or ""
                display_content = msg.get("display_content")
                tool_calls = _normalize_tool_calls(msg.get("tool_calls"))
                tool_calls_json = json.dumps(tool_calls) if tool_calls else None
                tool_name = msg.get("name")
                msg_tok = estimate_message_tokens(msg)
                self._conn.execute(
                    """
                    INSERT INTO messages
                        (session_id, seq, role, content, display_content, tool_calls_json, tool_name, created_at, token_estimate)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        seq,
                        role,
                        str(content),
                        str(display_content) if display_content is not None else None,
                        tool_calls_json,
                        tool_name,
                        now,
                        msg_tok,
                    ),
                )
            self._conn.commit()

        return {
            "session_id": session_id,
            "title": final_title,
            "turn_count": turn_count,
            "message_count": len(persistable),
            "token_estimate": token_est,
        }

    def load_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Load a checkpointed session and its ordered message list."""
        with self._lock:
            sess = self._conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if sess is None:
                # Allow prefix matching for convenient CLI `/resume <prefix>`
                sess = self._conn.execute(
                    "SELECT * FROM sessions WHERE session_id LIKE ? ORDER BY updated_at DESC LIMIT 1",
                    (f"{session_id}%",),
                ).fetchone()
            if sess is None:
                return None

            rows = self._conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY seq ASC",
                (sess["session_id"],),
            ).fetchall()

        messages: List[Dict[str, Any]] = []
        for r in rows:
            msg: Dict[str, Any] = {
                "role": r["role"],
                "content": r["content"],
            }
            if r["display_content"] is not None:
                msg["display_content"] = r["display_content"]
            if r["tool_calls_json"]:
                try:
                    loaded_tc = _normalize_tool_calls(json.loads(r["tool_calls_json"]))
                    if loaded_tc:
                        msg["tool_calls"] = loaded_tc
                except Exception:
                    pass
            if r["tool_name"]:
                msg["name"] = r["tool_name"]
            messages.append(msg)

        data = dict(sess)
        data["messages"] = messages
        return data

    def get_latest_session(self, include_empty: bool = False) -> Optional[Dict[str, Any]]:
        """Retrieve the most recently updated non-archived session."""
        with self._lock:
            if include_empty:
                row = self._conn.execute(
                    "SELECT session_id FROM sessions WHERE is_archived = 0 ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
            else:
                row = self._conn.execute(
                    "SELECT session_id FROM sessions WHERE is_archived = 0 AND turn_count > 0 ORDER BY updated_at DESC LIMIT 1"
                ).fetchone()
        if row is None:
            return None
        return self.load_session(row["session_id"])

    def list_sessions(self, limit: int = 20, include_archived: bool = False) -> List[Dict[str, Any]]:
        """List saved conversation checkpoints ordered by most recently updated."""
        with self._lock:
            if include_archived:
                rows = self._conn.execute(
                    "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM sessions WHERE is_archived = 0 ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def archive_session(self, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE sessions SET is_archived = 1 WHERE session_id = ?",
                (session_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Episodic Memory (Long-Term Recall across Sessions)
    # ------------------------------------------------------------------

    def record_episode(
        self,
        content: str,
        kind: str = "fact",
        session_id: Optional[str] = None,
        tags: Optional[List[str]] = None,
        importance: float = 1.0,
    ) -> str:
        """
        Store a long-term episodic memory (fact, user preference, or session summary)
        into SQLite and, when available, ChromaDB `jarvis_episodes`.
        """
        clean = (content or "").strip()
        if not clean:
            return ""

        episode_id = f"ep_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        now = time.time()
        tags_list = tags or []

        with self._lock:
            # Avoid exact duplicate content
            dup = self._conn.execute(
                "SELECT episode_id FROM episodes WHERE content = ? AND kind = ?",
                (clean, kind),
            ).fetchone()
            if dup is not None:
                return dup["episode_id"]

            self._conn.execute(
                """
                INSERT INTO episodes (episode_id, session_id, kind, content, tags_json, importance, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (episode_id, session_id, kind, clean, json.dumps(tags_list), importance, now),
            )
            self._conn.commit()

        # Index into ChromaDB if embeddings are available
        col = self._get_episode_collection()
        emb = self._embed_text(clean)
        if col is not None and emb is not None:
            try:
                col.upsert(
                    ids=[episode_id],
                    documents=[clean],
                    embeddings=[emb],
                    metadatas=[{
                        "kind": kind,
                        "session_id": session_id or "",
                        "created_at": now,
                        "importance": float(importance),
                    }],
                )
            except Exception:
                pass

        return episode_id

    def recall_episodes(
        self,
        query: str,
        top_k: int = MAX_EPISODIC_RECALL,
        max_distance: float = 340.0,
    ) -> List[Dict[str, Any]]:
        """
        Recall relevant episodic memories using semantic ChromaDB search (when available)
        combined with deterministic SQLite keyword matching fallback.
        """
        results_by_id: Dict[str, Dict[str, Any]] = {}
        clean_q = (query or "").strip()
        if not clean_q:
            return []

        # 1. Semantic vector search via ChromaDB
        col = self._get_episode_collection()
        if col is not None:
            try:
                count = col.count()
                if count > 0:
                    q_emb = self._embed_text(clean_q)
                    if q_emb is not None:
                        res = col.query(
                            query_embeddings=[q_emb],
                            n_results=min(top_k, count),
                        )
                        if res and res.get("ids") and res["ids"][0]:
                            for ep_id, doc, meta, dist in zip(
                                res["ids"][0],
                                res["documents"][0],
                                res["metadatas"][0],
                                res["distances"][0] if "distances" in res else [0.0] * len(res["ids"][0]),
                            ):
                                if dist <= max_distance:
                                    results_by_id[ep_id] = {
                                        "episode_id": ep_id,
                                        "content": doc,
                                        "kind": (meta or {}).get("kind", "fact"),
                                        "session_id": (meta or {}).get("session_id", ""),
                                        "created_at": (meta or {}).get("created_at", 0.0),
                                        "score": max(0.0, 1.0 - (dist / max_distance)),
                                        "source": "vector",
                                    }
            except Exception:
                pass

        # 2. SQLite keyword search (catches exact names, paths, recent facts, or offline mode)
        keywords = [w.lower() for w in re.findall(r"[A-Za-z0-9_]{3,}", clean_q)]
        # Filter ultra-common stop words
        stop = {"the", "and", "for", "with", "that", "this", "what", "when", "where", "how", "are", "you", "did", "can", "from", "have", "about", "sir", "jarvis"}
        keywords = [k for k in keywords if k not in stop][:6]

        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM episodes ORDER BY created_at DESC LIMIT 100"
            ).fetchall()

        for r in rows:
            ep_id = r["episode_id"]
            content_lower = r["content"].lower()
            hits = sum(1 for kw in keywords if kw in content_lower)
            if hits > 0:
                score = min(1.0, 0.35 * hits + 0.1 * float(r["importance"] or 1.0))
                if ep_id not in results_by_id:
                    results_by_id[ep_id] = {
                        "episode_id": ep_id,
                        "content": r["content"],
                        "kind": r["kind"],
                        "session_id": r["session_id"] or "",
                        "created_at": r["created_at"],
                        "score": score,
                        "source": "keyword",
                    }
                else:
                    results_by_id[ep_id]["score"] = max(results_by_id[ep_id]["score"], score)

        ranked = sorted(
            results_by_id.values(),
            key=lambda x: (x.get("score", 0.0), x.get("created_at", 0.0)),
            reverse=True,
        )
        return ranked[:top_k]

    def list_episodes(self, limit: int = 20, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if kind:
                rows = self._conn.execute(
                    "SELECT * FROM episodes WHERE kind = ? ORDER BY created_at DESC LIMIT ?",
                    (kind, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM episodes ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def forget_episode(self, episode_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM episodes WHERE episode_id = ?",
                (episode_id,),
            )
            self._conn.commit()
            deleted = cur.rowcount > 0

        col = self._get_episode_collection()
        if col is not None:
            try:
                col.delete(ids=[episode_id])
            except Exception:
                pass
        return deleted

    def close(self):
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
