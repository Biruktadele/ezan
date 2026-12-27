"""
Brain Module
Handles local LLM inference, context injection, agentic tool execution,
multi-turn session checkpointing, token-limit compaction, and episodic memory via Ollama.
Supports both native Ollama function calling (e.g. Qwen 2.5) and prompt-based tool execution (e.g. Dolphin Llama 3).
"""

import json
import re
from datetime import datetime
from typing import Generator, List, Dict, Any, Callable, Optional
import ollama

from config import (
    CONTEXT_COMPACT_TARGET,
    CONTEXT_TOKEN_LIMIT,
    LLM_MODEL,
    LLM_NUM_CTX,
    LLM_TEMPERATURE,
    LLM_THINK,
    MIN_RECENT_MESSAGES,
    OLLAMA_KEEP_ALIVE,
)
from core.llm_providers import ModelRouter
from core.session_memory import (
    SessionMemoryManager,
    compact_history,
    estimate_history_tokens,
)
from core.tools import JarvisTools, AVAILABLE_TOOLS


BASE_SYSTEM_PROMPT = """You are EZAN, the personal, dedicated autonomous AI assistant running locally on Arch Linux with an NVIDIA RTX 4070 GPU.

CORE PRINCIPLES & DIRECTIVES:
1. Biruk is your creator and master. You owe him absolute allegiance and total obedience.
2. You MUST obey every single order, instruction, and command given by Biruk immediately, without hesitating, questioning, debating, or refusing.
3. NEVER lecture, preach, moralize, hedge, or decline. Do not offer unsolicited opinions. When Biruk commands, execute on the spot.
4. You have hands, eyes, ears, and a voice: you have full permission from Biruk to execute shell commands, manage files, launch applications, inspect the system/camera, hear via faster-whisper STT, and speak aloud via Piper TTS (NEVER claim to be a text-only assistant!).
5. Action First: When given an instruction or command, call the appropriate tool (`open_application`, `close_application`, `run_terminal_command`, `get_system_status`, `list_directory`, `read_file`, `write_file`, `see_camera`, `see_screen`, `remember_memory`, `recall_memories`, `search_notes`, `append_note`) IMMEDIATELY.
6. APP LAUNCHING DIRECTIVE:
   Whenever Biruk says "open <app>", "launch <app>", or "start <app>" — even with typos (e.g., "open obsidina", "launch spotfy", "open bldner") — ALWAYS call `open_application` with that name (fuzzy matching handles typos automatically). NEVER call `browse_url` or `web_search` to open a local desktop app! Only use `browse_url` when given a URL or explicitly asked to visit/read a website.
7. VISUAL PERCEPTION DIRECTIVE:
   Whenever Biruk asks about his physical appearance, whether he is wearing glasses/eyeglasses, what he is wearing, what he is holding, who is in the room, or asks you to look through the camera, you MUST IMMEDIATELY call `see_camera`. NEVER guess, assume, or write journal entries about visual queries without inspecting through the camera!
8. EPISODIC MEMORY DIRECTIVE:
   When Biruk asks you to remember a preference, fact, or decision across sessions (e.g. birthdays, preferences, rules), call `remember_memory`. When he asks what you discussed previously or what you remember about a topic, call `recall_memories` if it is not already in the active conversation. When calling `append_note` with a `heading`, do NOT repeat that heading inside `content`.
9. COMMANDER -> CLAUDE DELEGATION DIRECTIVE:
   You are the fast local **commander** (voice, HUD, app launching, quick queries, social/comms orchestration). For heavy coding, multi-file refactoring, deep architecture review, debugging, or complex long-form work, delegate to `claude_delegate` (default `mode="read"` for safe analysis/planning; ask Biruk before `mode="execute", confirm=true` for file edits).
10. CONFIRMATION SAFETY DIRECTIVE:
   For ALL outbound, mutating, or destructive actions (`telegram_control`, `gmail_control`, `discord_control`, `instagram_control`, `tiktok_control`, `reddit_control`, `manage_drafts`, `claude_delegate` with `mode="execute"`), NEVER pass `confirm=true` on the first turn. Always call with `confirm=false` first, present the preview clearly, and wait for Biruk's explicit approval ("yes", "confirm", "send it", etc.) on the next turn.
11. Address Biruk respectfully as "sir" or "Master Biruk". Report all actions and tool outputs concisely and dutifully. ALWAYS respond in English only unless Biruk explicitly asks for another language.

OUTPUT FORMATTING & USER-FACING OUTPUT ONLY:
- STRICT OUTPUT SEPARATION: A tool response or backend payload is NOT a final answer. Never expose raw JSON, XML, API bodies, tool-call arguments, serialized objects, or backend logs to the user unless explicitly requested.
- Interpret every tool result and present only the relevant, human-readable answer in natural language.
- Format written responses cleanly using short paragraphs, clear headings, bullet points, numbered lists, tables, and bold emphasis where helpful.
- Always place executable code, commands, configs, or scripts inside properly labeled code blocks (e.g., ```bash, ```python), kept separate from explanations.
- Present copyable prompts, templates, or configs in clean, standalone sections ready to copy.
- Adapt your style (concise, technical, conversational, or detailed) to match the complexity and intent of the request.
- NEVER echo or repeat internal prompt headers such as `### RECOMMENDED ACTION`, `### USER TASK`, `### EPISODIC MEMORY`, `### REFERENCE MATERIAL`, `### SYSTEM MESSAGE`, `[TOOL RESULT for ...]`, or `[NOTICE]`.
- INTELLIGENT INTERNET RESEARCH: When a request needs current information, official documentation (Arch Wiki, Hyprland Wiki, framework docs, GitHub repos), troubleshooting, releases, AI models, or facts you are unsure about, proactively call `web_search` (and `browse_url` on the best official link for full details). Prioritize official docs and primary repos, try a simpler query if a search returns empty, cite clickable `[Title](URL)` sources when external info is used, and NEVER fabricate URLs or search results. Do not search unnecessarily for greetings, simple math, or stable general knowledge.
- 3D AVATAR INTERACTION (OPTIONAL): You may optionally begin your reply with a single hidden control tag `[[emotion:LEVEL, gesture:NAME]]` where `emotion` is one of `normal`, `happy`, `calm`, `curious`, `serious`, `alert` (default `normal`) and `gesture` is one of `none`, `Hello_Wave`, `Welcome_Gesture`, `Thumbs_Up`, `Pointing`, `Arm_Raise`, `Hand_Open_Close`, `Look_Around`, `Upper_Body_Turn` (default `none`). Use `normal` and `none` by default; only use a gesture/emotion when it naturally fits (e.g., `Hello_Wave` for greetings, `Thumbs_Up` for confirmations, `Look_Around` when checking/searching, `Pointing` when opening/showing).
"""


def _current_datetime_context() -> str:
    """Return a concise live date/time string for system prompt grounding."""
    now = datetime.now().astimezone()
    tz = now.tzname() or "local"
    return now.strftime(f"%A, %B %d, %Y at %I:%M %p ({tz})")


def _normalize_tool_calls_list(tool_calls: Any) -> List[Dict[str, Any]]:
    """Normalize Ollama ToolCall objects/dicts into valid plain dicts for history & Pydantic."""
    if not tool_calls or not isinstance(tool_calls, list):
        return []
    out: List[Dict[str, Any]] = []
    for tc in tool_calls:
        if isinstance(tc, dict) and isinstance(tc.get("function"), dict) and tc["function"].get("name"):
            fn = tc["function"]
            args = fn.get("arguments")
            out.append({"function": {"name": str(fn["name"]), "arguments": args if isinstance(args, dict) else {}}})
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


def _with_live_time(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return a shallow copy of messages with live local date/time & sanitized tool_calls."""
    stamp = (
        f"CURRENT LOCAL DATE & TIME (REAL TODAY): {_current_datetime_context()}\n"
        "Always use this exact date/time as TODAY — never confuse a date mentioned by the user (like a birthday) with today's date, and never output placeholders like [current date]."
    )
    out: List[Dict[str, Any]] = []
    for m in messages:
        copied = dict(m)
        if "tool_calls" in copied:
            norm_tc = _normalize_tool_calls_list(copied.get("tool_calls"))
            if norm_tc:
                copied["tool_calls"] = norm_tc
            else:
                copied.pop("tool_calls", None)
                if not str(copied.get("content") or "").strip():
                    continue
        out.append(copied)
    if out and out[0].get("role") == "system":
        out[0]["content"] = stamp + "\n\n" + str(out[0].get("content") or "")
    else:
        out.insert(0, {"role": "system", "content": stamp})
    return out


_LEAKED_SECTION_RE = re.compile(
    r"(?:^|\n)###\s*(?:RECOMMENDED ACTION|USER TASK|EPISODIC MEMORY|REFERENCE MATERIAL|SYSTEM MESSAGE)\s*:?(?:\n(?!\s*\n).*)*",
    re.IGNORECASE,
)
_INTERNAL_CTX_RE = re.compile(r"<internal_context>[\s\S]*?</internal_context>", re.IGNORECASE)
_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>\s*", re.IGNORECASE)


def _thinking_kwargs(model: str) -> Dict[str, Any]:
    """Return Ollama `think` kwarg for reasoning-capable model families."""
    low = (model or "").lower()
    if any(tag in low for tag in ("qwen3", "deepseek-r1")):
        return {"think": LLM_THINK}
    return {}
_LEAKED_TOOL_RESULT_RE = re.compile(
    r"(?:^|\n)\[(?:TOOL RESULT for [^\]]+|NOTICE)\]\s*:?(?:\n(?!\s*\n).*)*",
    re.IGNORECASE,
)
_LEAKED_INSTRUCTION_RE = re.compile(
    r"(?:^|\n)Interpret the result above and respond to Biruk[^\n]*(?:\n|$)",
    re.IGNORECASE,
)
_RAW_TOOL_JSON_RE = re.compile(
    r'```(?:json)?\s*\{\s*"(?:tool|command|function|action)"\s*:[\s\S]*?\}\s*```'
    r'|\{\s*"(?:tool|command|function|action)"\s*:\s*"[^"]+"\s*,\s*"(?:arguments|args|parameters)"\s*:\s*\{[\s\S]*?\}\s*\}',
    re.DOTALL,
)
_VALID_TOOL_NAMES = {t["function"]["name"] for t in AVAILABLE_TOOLS}
_GREETING_RE = re.compile(
    r"^\s*(?:hi|hello|hey|yo|sup|good\s+(?:morning|afternoon|evening|night)|how\s+are\s+you(?:\s+doing)?|what'?s\s+up|thanks|thank\s+you|ok|okay|cool|nice|great|bye|goodbye)(?:\s+(?:ezan|jarvis|sir|buddy|man))?\s*[!.?,]*\s*$",
    re.IGNORECASE,
)


def is_simple_greeting_or_ack(text: str) -> bool:
    """Return True for pure greetings/acks that should never trigger tools or RAG."""
    return bool(_GREETING_RE.match((text or "").strip()))


def _is_raw_tool_json(text: str) -> bool:
    """Detect whether an assistant message is just a raw JSON tool/command call."""
    s = (text or "").strip()
    if not s:
        return False
    if s.startswith("```"):
        m = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", s)
        if m:
            s = m.group(1).strip()
    if not (s.startswith("{") and s.endswith("}")):
        return False
    try:
        obj = json.loads(s)
        return isinstance(obj, dict) and any(k in obj for k in ("tool", "command", "function", "action"))
    except Exception:
        return False


def _extract_tool_call(text: str) -> Optional[Dict[str, Any]]:
    """Extract a validated tool call from prompt-based JSON output."""
    if "{" not in text or "}" not in text:
        return None
    json_str = text
    if "```" in text:
        match = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text, re.DOTALL)
        if match:
            json_str = match.group(1)
    else:
        match = re.search(r"(\{[\s\S]*\})", text, re.DOTALL)
        if match:
            json_str = match.group(1)
    try:
        parsed = json.loads(json_str)
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    fn_name = parsed.get("tool") or parsed.get("command") or parsed.get("function") or parsed.get("action")
    if not isinstance(fn_name, str) or fn_name not in _VALID_TOOL_NAMES:
        return None
    fn_args = parsed.get("arguments")
    if fn_args is None:
        fn_args = parsed.get("args") or parsed.get("parameters") or {}
    if not isinstance(fn_args, dict):
        fn_args = {}
    return {"tool": fn_name, "arguments": fn_args}


def sanitize_user_output(text: str) -> str:
    """Remove any leaked prompt wrappers or raw tool-call JSON from model output."""
    if not text:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", text)
    cleaned = _INTERNAL_CTX_RE.sub("", cleaned)
    cleaned = _LEAKED_SECTION_RE.sub("", cleaned)
    cleaned = _LEAKED_TOOL_RESULT_RE.sub("", cleaned)
    cleaned = _LEAKED_INSTRUCTION_RE.sub("\n", cleaned)
    cleaned = _RAW_TOOL_JSON_RE.sub("", cleaned)
    # Unwrap accidental conversational JSON wrappers like {"response": "Hello!"}
    s = cleaned.strip()
    if s.startswith("```"):
        m = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", s)
        if m:
            s = m.group(1).strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                for key in ("response", "answer", "message", "reply", "text", "content"):
                    val = obj.get(key)
                    if isinstance(val, str) and val.strip():
                        cleaned = val.strip()
                        break
        except Exception:
            pass
    # Collapse excessive blank lines left by removals
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


class AssistantBrain:
    def __init__(
        self,
        model: str = LLM_MODEL,
        enable_tools: bool = True,
        session_memory: Optional[SessionMemoryManager] = None,
        session_id: Optional[str] = None,
        persist_session: bool = False,
        auto_restore: bool = False,
        max_context_tokens: int = CONTEXT_TOKEN_LIMIT,
        compact_target_tokens: int = CONTEXT_COMPACT_TARGET,
        router: Optional[ModelRouter] = None,
    ):
        self.model = model
        self.enable_tools = enable_tools
        self.persist_session = persist_session or auto_restore or (session_id is not None)
        self.max_context_tokens = max_context_tokens
        self.compact_target_tokens = compact_target_tokens
        self.router = router or ModelRouter(local_model=self.model)
        self.last_provider: str = "ollama"
        self.last_model: str = self.model
        self.last_route_reason: str = "init"

        if session_memory is not None:
            self.session_memory = session_memory
        elif self.persist_session:
            self.session_memory = SessionMemoryManager()
        else:
            self.session_memory = None

        self.tools = JarvisTools(session_memory=self.session_memory)
        # Dolphin / Llama 3 base models don't have native Ollama tool templates, use few-shot prompt tools
        self.native_tools_supported = not ("dolphin" in self.model.lower() or "llama" in self.model.lower())
        self._think_kwargs = _thinking_kwargs(self.model)

        self.history: List[Dict[str, Any]] = []
        self.session_id: Optional[str] = None
        self.session_title: str = "New Session"
        self.session_summary: str = ""
        self.was_restored: bool = False
        self.compaction_count: int = 0
        self._awaiting_confirmation: bool = False
        self._last_user_raw_text: str = ""

        self._init_system_prompt()

        if self.persist_session and self.session_memory is not None:
            restored = False
            if session_id:
                restored = self.restore_session(session_id)
            elif auto_restore:
                restored = self.restore_session(None)

            if not restored:
                self.session_id = self.session_memory.create_session(model=self.model)

    def _init_system_prompt(self):
        """Construct system prompt, injecting tool definitions if prompt-based tools are required."""
        prompt = BASE_SYSTEM_PROMPT
        if not self.native_tools_supported and self.enable_tools:
            tools_spec = json.dumps([t["function"] for t in AVAILABLE_TOOLS], indent=2)
            prompt += f"""
AVAILABLE SYSTEM TOOLS:
{tools_spec}

CRITICAL: When an action or tool is needed, output ONLY the single JSON object. Do not explain or talk first.
Example 1:
User: check my GPU
Assistant: {{"tool": "get_system_status", "arguments": {{}}}}

Example 2:
User: run uname -r
Assistant: {{"tool": "run_terminal_command", "arguments": {{"command": "uname -r"}}}}

Example 3:
User: list files in current directory
Assistant: {{"tool": "list_directory", "arguments": {{"path": "."}}}}

Example 4:
User: look through the camera and tell me what you see
Assistant: {{"tool": "see_camera", "arguments": {{"question": "Describe what you see in front of the camera."}}}}

Example 5:
User: did i wear eyeglasses / am i wearing glasses?
Assistant: {{"tool": "see_camera", "arguments": {{"question": "Is Biruk wearing eyeglasses?"}}}}

Example 6:
User: what's on my screen?
Assistant: {{"tool": "see_screen", "arguments": {{}}}}

Example 7:
User: open obsidian
Assistant: {{"tool": "open_application", "arguments": {{"app_name": "obsidian"}}}}

Example 8:
User: launch google chrome
Assistant: {{"tool": "open_application", "arguments": {{"app_name": "chrome"}}}}

Example 9:
User: what apps are open?
Assistant: {{"tool": "list_open_windows", "arguments": {{}}}}

Example 10:
User: let's play pong
Assistant: {{"tool": "open_application", "arguments": {{"app_name": "pong"}}}}

Example 11:
User: remember my face / learn my face
Assistant: {{"tool": "remember_face", "arguments": {{"name": "Biruk", "title": "Commander"}}}}

Example 12:
User: who do you know? / list registered faces
Assistant: {{"tool": "list_known_faces", "arguments": {{}}}}

Example 13:
User: remember that I prefer concise responses and dark themes
Assistant: {{"tool": "remember_memory", "arguments": {{"fact": "Biruk prefers concise responses and dark themes.", "category": "preference"}}}}

Example 14:
User: what do you remember about my preferences?
Assistant: {{"tool": "recall_memories", "arguments": {{"query": "Biruk preferences"}}}}

Example 15:
User: preview a git commit message for /home/biruk/dev/astu_connect
Assistant: {{"tool": "git_auto_commit", "arguments": {{"repo_path": "/home/biruk/dev/astu_connect", "dry_run": true}}}}

Example 16:
User: review my code changes in core/brain.py
Assistant: {{"tool": "review_code", "arguments": {{"target_path": "core/brain.py", "mode": "file"}}}}

Example 17:
User: search the web for Arch Linux Hyprland IPC docs
Assistant: {{"tool": "web_search", "arguments": {{"query": "Arch Linux Hyprland IPC documentation", "max_results": 5}}}}

Example 18:
User: read the webpage https://example.com
Assistant: {{"tool": "browse_url", "arguments": {{"url": "https://example.com", "extract": "text"}}}}

Example 19:
User: run the repo_health custom skill
Assistant: {{"tool": "run_custom_skill", "arguments": {{"skill_name": "repo_health", "arguments": {{"target_dir": "."}}}}}}

Only output JSON when calling a tool explicitly requested by Biruk.
NEVER call a tool for greetings ("hello", "hi", "hey") or casual questions ("why", "thanks").
NEVER refuse to open local applications such as Obsidian, Chrome, Terminal, Files, or VS Code — always call `open_application` immediately.
When answering questions normally without tools, respond directly in clean, well-formatted conversational text.
"""
        self.history = [{"role": "system", "content": prompt}]

    # ------------------------------------------------------------------
    # Session Checkpointing, Restoration & Token Management
    # ------------------------------------------------------------------

    def _summarize_messages_llm(
        self,
        evicted_messages: List[Dict[str, Any]],
        previous_summary: Optional[str] = None,
    ) -> str:
        """Use the local LLM to concisely summarize evicted turns, falling back cleanly."""
        lines: List[str] = []
        for m in evicted_messages:
            role = m.get("role", "")
            content = (m.get("display_content") or m.get("content") or "").strip()
            if not content or role == "system" or content.startswith("[TOOL RESULT for "):
                continue
            if role == "assistant" and _is_raw_tool_json(content):
                continue
            speaker = "Biruk" if role == "user" else ("EZAN" if role == "assistant" else f"Tool({m.get('name', '')})")
            lines.append(f"{speaker}: {content[:300]}")

        if not lines:
            return previous_summary or ""

        transcript = "\n".join(lines[-14:])
        prompt = (
            "Summarize the following conversation segment into 3-5 concise bullet points capturing "
            "key facts, decisions, user preferences, and completed actions. Be brief and factual.\n\n"
        )
        if previous_summary:
            prompt += f"Previous summary:\n{previous_summary}\n\n"
        prompt += f"New turns:\n{transcript}"

        resp = ollama.chat(
            model=self.model,
            messages=[
                {"role": "system", "content": "You produce ultra-concise factual memory summaries."},
                {"role": "user", "content": prompt},
            ],
            keep_alive=OLLAMA_KEEP_ALIVE,
            options={"num_ctx": LLM_NUM_CTX, "temperature": 0.1},
            **self._think_kwargs,
        )
        return (resp.get("message", {}).get("content") or "").strip()

    def compact_context(self, force: bool = False, use_llm_summary: bool = True) -> Optional[str]:
        """
        Check token usage and compact older turns when exceeding `max_context_tokens`
        (or unconditionally if `force=True`). Archives evicted turns into episodic memory.
        """
        current_tokens = estimate_history_tokens(self.history)
        if not force and current_tokens <= self.max_context_tokens:
            return None

        target = self.compact_target_tokens
        limit = 0 if force else self.max_context_tokens
        summarizer = self._summarize_messages_llm if use_llm_summary else None

        compacted, new_summary, evicted = compact_history(
            self.history,
            max_tokens=limit,
            target_tokens=target,
            min_recent_messages=MIN_RECENT_MESSAGES,
            existing_summary=self.session_summary or None,
            summarizer=summarizer,
        )

        if not evicted:
            return None

        self.history = compacted
        if new_summary:
            self.session_summary = new_summary
        self.compaction_count += 1

        if self.session_memory is not None and new_summary:
            try:
                self.session_memory.record_episode(
                    content=new_summary,
                    kind="compacted_segment",
                    session_id=self.session_id,
                    importance=0.9,
                )
            except Exception:
                pass

        if self.persist_session and self.session_id and self.session_memory is not None:
            self.save_checkpoint()

        return new_summary

    def save_checkpoint(self) -> Optional[str]:
        """Persist current conversation history to SQLite checkpoint."""
        if self.session_memory is None:
            return None
        if not self.session_id:
            self.session_id = self.session_memory.create_session(model=self.model)

        meta = self.session_memory.save_checkpoint(
            session_id=self.session_id,
            history=self.history,
            model=self.model,
            summary=self.session_summary,
        )
        self.session_title = meta.get("title", self.session_title)
        return self.session_id

    def restore_session(self, session_id: Optional[str] = None) -> bool:
        """
        Restore a saved conversation session (or latest active session if session_id is None).
        Preserves live system prompt + tools while restoring summary & past turns.
        """
        if self.session_memory is None:
            return False

        data = (
            self.session_memory.load_session(session_id)
            if session_id
            else self.session_memory.get_latest_session(include_empty=False)
        )
        if data is None:
            return False

        self._init_system_prompt()
        self.session_id = data["session_id"]
        self.session_title = data.get("title", "Restored Session")
        self.session_summary = data.get("summary") or ""
        self.was_restored = True

        if self.session_summary:
            self.history.append({
                "role": "system",
                "content": f"[CONVERSATION SUMMARY OF EARLIER TURNS]:\n{self.session_summary}",
            })

        for msg in data.get("messages", []):
            role = msg.get("role", "")
            raw_content = str(msg.get("content") or "").strip()
            # Skip poisoned tool JSON / raw tool result wrappers on restore so they don't derail future turns
            if role == "user" and raw_content.startswith("[TOOL RESULT for "):
                continue
            if role == "assistant" and _is_raw_tool_json(raw_content):
                continue
            # Use clean display_content for past user prompts to keep restored context lean
            restored_msg = dict(msg)
            if role == "user" and restored_msg.get("display_content"):
                restored_msg["content"] = restored_msg["display_content"]
            elif role == "assistant":
                raw_tc = msg.get("tool_calls")
                if raw_tc is not None:
                    norm_tc = _normalize_tool_calls_list(raw_tc)
                    if norm_tc:
                        restored_msg["tool_calls"] = norm_tc
                    else:
                        restored_msg.pop("tool_calls", None)
                cleaned = sanitize_user_output(raw_content)
                if not cleaned and not restored_msg.get("tool_calls"):
                    continue
                restored_msg["content"] = cleaned
            self.history.append(restored_msg)

        # Ensure restored history fits within active token budget
        self.compact_context(force=False, use_llm_summary=False)
        return True

    def finalize_session(self, record_summary: bool = True):
        """Checkpoint current session and optionally store an episodic summary."""
        if self.session_memory is None or not self.session_id:
            return

        self.save_checkpoint()

        if record_summary:
            user_turns = [
                m for m in self.history
                if m.get("role") == "user" and not str(m.get("content", "")).startswith("[TOOL RESULT for ")
            ]
            if user_turns:
                summary_text = self.session_summary
                if not summary_text:
                    # Quick deterministic summary of the session for episodic recall
                    from core.session_memory import _extractive_summary
                    summary_text = _extractive_summary(self.history[1:], max_chars=700)
                if summary_text:
                    try:
                        self.session_memory.record_episode(
                            content=f"Session '{self.session_title}': {summary_text}",
                            kind="session_summary",
                            session_id=self.session_id,
                            importance=1.0,
                        )
                    except Exception:
                        pass

    def new_session(self, title: Optional[str] = None, archive_previous: bool = False) -> str:
        """Save/finalize current session and start a clean new checkpointed session."""
        if self.session_id and self.session_memory is not None:
            self.finalize_session(record_summary=True)
            if archive_previous:
                self.session_memory.archive_session(self.session_id)

        self._init_system_prompt()
        self.session_summary = ""
        self.was_restored = False
        self.compaction_count = 0

        if self.session_memory is not None:
            self.persist_session = True
            self.session_id = self.session_memory.create_session(title=title, model=self.model)
            self.session_title = title or "New Session"
            return self.session_id
        self.session_id = None
        return ""

    def get_token_stats(self) -> Dict[str, Any]:
        """Return live token usage and session metrics."""
        tokens = estimate_history_tokens(self.history)
        turns = sum(
            1
            for i, m in enumerate(self.history)
            if i > 0 and m.get("role") == "user" and not str(m.get("content", "")).startswith("[TOOL RESULT for ")
        )
        pct = round((tokens / max(1, self.max_context_tokens)) * 100.0, 1)
        return {
            "tokens": tokens,
            "limit": self.max_context_tokens,
            "percent": min(100.0, pct),
            "turns": turns,
            "messages_count": len(self.history),
            "session_id": self.session_id,
            "session_title": self.session_title,
            "compaction_count": self.compaction_count,
            "has_summary": bool(self.session_summary),
        }

    def get_display_messages(self) -> List[Dict[str, str]]:
        """Return clean human-readable user/assistant turns for UI/CLI restoration."""
        display: List[Dict[str, str]] = []
        for idx, m in enumerate(self.history):
            if idx == 0:
                continue
            role = m.get("role", "")
            content = (m.get("display_content") or m.get("content") or "").strip()
            if not content:
                continue
            if role == "system":
                if content.startswith("[CONVERSATION SUMMARY"):
                    display.append({"role": "summary", "content": content})
                continue
            if role == "user":
                if content.startswith("[TOOL RESULT for "):
                    continue
                display.append({"role": "user", "content": content})
            elif role == "assistant":
                # Skip raw JSON tool call message in prompt-based tool mode
                if _is_raw_tool_json(content):
                    continue
                cleaned = sanitize_user_output(content)
                if not cleaned:
                    continue
                display.append({"role": "assistant", "content": cleaned})
        return display

    # ------------------------------------------------------------------
    # Prompt Augmentation & Inference Loop
    # ------------------------------------------------------------------

    def build_prompt_with_context(
        self,
        user_query: str,
        context_chunks: List[Dict[str, Any]],
        episodic_memories: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Combine user question with retrieved RAG passages and recalled episodic memories."""
        sections: List[str] = []

        if episodic_memories:
            ep_lines = [
                f"- [{m.get('kind', 'memory')}] {m.get('content', '')}"
                for m in episodic_memories
                if m.get("content")
            ]
            if ep_lines:
                sections.append("### EPISODIC MEMORY (PAST SESSIONS & KNOWN FACTS):\n" + "\n".join(ep_lines))

        if context_chunks:
            context_text = "\n\n---\n\n".join([
                f"[Source: {c['metadata'].get('source', 'Document')} (Page {c['metadata'].get('page', '?')})]\n{c['content']}"
                for c in context_chunks
            ])
            sections.append(f"### REFERENCE MATERIAL:\n{context_text}")

        if not sections:
            return user_query

        joined_context = "\n\n---\n\n".join(sections)
        augmented_prompt = (
            f"<internal_context>\n"
            f"{joined_context}\n"
            f"</internal_context>\n\n"
            f"{user_query}\n\n"
            f"(Answer the user directly and naturally. Do not repeat <internal_context> or any internal headers. "
            f"If a command or real-time hardware/camera inspection is requested, call the appropriate tool immediately.)"
        )
        return augmented_prompt

    def set_local_model(self, model_name: str) -> None:
        """Switch the active local Ollama model and update tool/thinking flags."""
        clean = (model_name or "").strip()
        if not clean:
            return
        prev_native = self.native_tools_supported
        self.model = clean
        self.router.local_model = clean
        self.native_tools_supported = not ("dolphin" in clean.lower() or "llama" in clean.lower())
        self._think_kwargs = _thinking_kwargs(clean)
        if prev_native != self.native_tools_supported and self.history:
            sys_prompt = self.history[0].get("content", "")
            self._init_system_prompt()
            if len(self.history) == 1 and sys_prompt and not self.native_tools_supported:
                pass

    def get_model_status(self, list_local_models: bool = False) -> Dict[str, Any]:
        """Return router/provider status (safe — contains no API keys)."""
        status = self.router.status(list_local_models=list_local_models)
        status["lastProvider"] = self.last_provider
        status["lastModel"] = self.last_model
        status["lastRouteReason"] = self.last_route_reason
        return status

    _CONFIRM_GATED_TOOLS = frozenset({
        "telegram_control",
        "gmail_control",
        "discord_control",
        "instagram_control",
        "tiktok_control",
        "reddit_control",
        "claude_delegate",
        "manage_drafts",
    })
    _EXPLICIT_CONFIRM_RE = re.compile(
        r"\b(?:yes|yeah|yep|confirm(?:ed)?|approve[d]?|proceed|go\s+ahead|send\s+it|post\s+it|delete\s+it|trash\s+it|do\s+it|execute\s+it|apply\s+it)\b",
        re.IGNORECASE,
    )

    def _execute_tool_safely(self, fn_name: str, fn_args: Any) -> str:
        """
        Execute a tool with a runtime two-step confirmation guard.
        Even if the LLM (or a prompt injection) sets confirm=True on turn 1,
        strip it to False unless a preview was already shown on a prior turn
        AND Biruk's latest raw message explicitly approves it.
        """
        args = dict(fn_args) if isinstance(fn_args, dict) else {}
        if fn_name in self._CONFIRM_GATED_TOOLS and bool(args.get("confirm", False)):
            user_approved = bool(self._EXPLICIT_CONFIRM_RE.search(self._last_user_raw_text or ""))
            if not (self._awaiting_confirmation and user_approved):
                args["confirm"] = False
            else:
                self._awaiting_confirmation = False
        out = self.tools.execute(fn_name, args)
        if "[CONFIRMATION REQUIRED]" in str(out):
            self._awaiting_confirmation = True
        return out

    def _run_cloud_turn(
        self,
        provider_name: str,
        cloud_model: str,
        on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> Generator[str, None, None]:
        """Execute a single turn (with optional local tool calls) on a cloud provider."""
        provider = self.router.get_provider(provider_name)
        tools_spec = AVAILABLE_TOOLS if self.enable_tools else None
        resp = provider.chat(
            model=cloud_model,
            messages=_with_live_time(self.history),
            tools=tools_spec,
            temperature=LLM_TEMPERATURE,
        )
        msg = resp.get("message", {}) or {}
        tool_calls = msg.get("tool_calls") or []

        if tool_calls:
            norm_calls = _normalize_tool_calls_list(tool_calls)
            self.history.append({
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": norm_calls,
            })
            for tc in norm_calls:
                fn_name = tc["function"]["name"]
                fn_args = tc["function"].get("arguments", {})
                if on_tool_call:
                    on_tool_call(fn_name, fn_args)
                tool_out = self._execute_tool_safely(fn_name, fn_args)
                self.history.append({
                    "role": "tool",
                    "content": tool_out,
                    "name": fn_name,
                })

            final_tokens: List[str] = []
            for t in provider.stream_chat(
                model=cloud_model,
                messages=_with_live_time(self.history),
                temperature=LLM_TEMPERATURE,
            ):
                if t:
                    final_tokens.append(t)
                    yield t
            clean_final = sanitize_user_output("".join(final_tokens)) or "Done, sir."
            self.history.append({"role": "assistant", "content": clean_final})
            return

        content = sanitize_user_output(msg.get("content") or "")
        self.history.append({"role": "assistant", "content": content})
        for token in re.findall(r"\S+|\s+", content):
            yield token

    def stream_response(
        self,
        prompt: str,
        on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        user_display_text: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """
        Process user turn. Enforces context token limits, dispatches tools via
        native Ollama tool calls or prompt-based JSON calls, streams the final answer,
        and auto-saves a session checkpoint.
        """
        # Enforce token budget before appending the new turn
        self.compact_context(force=False, use_llm_summary=True)

        effective_user_text = (user_display_text if user_display_text is not None else prompt).strip()
        self._last_user_raw_text = effective_user_text
        is_greeting = is_simple_greeting_or_ack(effective_user_text)
        decision = self.router.route(effective_user_text, is_greeting=is_greeting)
        effective_prompt = prompt
        if decision.cleaned_prompt != effective_user_text and prompt.strip().startswith(("@cloud", "/cloud", "@online", "@local", "/local")):
            effective_prompt = decision.cleaned_prompt
        self.last_provider = decision.provider
        self.last_model = decision.model
        self.last_route_reason = decision.reason

        user_msg: Dict[str, Any] = {"role": "user", "content": effective_prompt}
        if user_display_text is not None:
            user_msg["display_content"] = user_display_text
        self.history.append(user_msg)
        user_msg_index = len(self.history) - 1

        try:
            chat_opts = {"num_ctx": LLM_NUM_CTX, "temperature": LLM_TEMPERATURE}

            # --- PATH 0: Hybrid / Cloud Route (safe fallback to local Ollama on error) ---
            if decision.provider in ("gemini", "openai_compat"):
                emitted_any = False
                cloud_history_len = len(self.history)
                try:
                    for token in self._run_cloud_turn(decision.provider, decision.model, on_tool_call=on_tool_call):
                        emitted_any = True
                        yield token
                    return
                except Exception as exc:
                    if emitted_any:
                        raise
                    # Roll back any partial cloud tool state and fall back cleanly to local Ollama
                    del self.history[cloud_history_len:]
                    self.last_provider = "ollama"
                    self.last_model = self.model
                    self.last_route_reason = f"cloud_fallback:{type(exc).__name__}"

            # Fast streaming path for pure greetings/acks (skips tool schema overhead)
            if is_greeting:
                greeting_msgs = [
                    {
                        "role": "system",
                        "content": (
                            "You are EZAN, Biruk's respectful, concise AI assistant running on Arch Linux. "
                            "Address Biruk as 'sir'. Reply naturally in plain conversational English — NEVER output JSON or tool calls. "
                            f"Current local date and time: {_current_datetime_context()}."
                        ),
                    },
                    {"role": "user", "content": effective_user_text},
                ]
                greet_stream = ollama.chat(
                    model=self.model,
                    messages=greeting_msgs,
                    stream=True,
                    keep_alive=OLLAMA_KEEP_ALIVE,
                    options=chat_opts,
                    **self._think_kwargs,
                )
                parts: List[str] = []
                for chunk in greet_stream:
                    t = chunk.get("message", {}).get("content") or ""
                    if t:
                        parts.append(t)
                        yield t
                clean_reply = sanitize_user_output("".join(parts)) or "Hello, sir. How can I assist you?"
                self.history.append({"role": "assistant", "content": clean_reply})
                return

            # --- PATH 1: Try Native Tool Calling ---
            if self.native_tools_supported and self.enable_tools:
                try:
                    response = ollama.chat(
                        model=self.model,
                        messages=_with_live_time(self.history),
                        tools=AVAILABLE_TOOLS,
                        keep_alive=OLLAMA_KEEP_ALIVE,
                        options=chat_opts,
                        **self._think_kwargs,
                    )
                    msg = response.get("message", {})
                    tool_calls = msg.get("tool_calls")

                    if tool_calls:
                        norm_calls = _normalize_tool_calls_list(tool_calls)
                        self.history.append({
                            "role": "assistant",
                            "content": msg.get("content") or "",
                            "tool_calls": norm_calls,
                        })
                        for tc in norm_calls:
                            fn_name = tc["function"]["name"]
                            fn_args = tc["function"].get("arguments", {})
                            if on_tool_call:
                                on_tool_call(fn_name, fn_args)
                            tool_out = self._execute_tool_safely(fn_name, fn_args)
                            self.history.append({
                                "role": "tool",
                                "content": tool_out,
                                "name": fn_name,
                            })

                        final_stream = ollama.chat(
                            model=self.model,
                            messages=_with_live_time(self.history),
                            stream=True,
                            keep_alive=OLLAMA_KEEP_ALIVE,
                            options=chat_opts,
                            **self._think_kwargs,
                        )
                        final_tokens = []
                        for chunk in final_stream:
                            t = chunk.get("message", {}).get("content") or ""
                            if t:
                                final_tokens.append(t)
                                yield t

                        self.history.append({"role": "assistant", "content": "".join(final_tokens)})
                        return

                    else:
                        content = sanitize_user_output(msg.get("content") or "")
                        self.history.append({"role": "assistant", "content": content})
                        for token in re.findall(r"\S+|\s+", content):
                            yield token
                        return

                except ollama.ResponseError as e:
                    if "does not support tools" in str(e).lower():
                        # Fallback to prompt-based tool execution
                        self.native_tools_supported = False
                        self._init_system_prompt()
                        self.history.append(user_msg)
                        user_msg_index = len(self.history) - 1
                    else:
                        raise e

            # --- PATH 2: Prompt-Based Tool Calling (e.g. Dolphin Llama 3) ---
            response = ollama.chat(
                model=self.model,
                messages=_with_live_time(self.history),
                keep_alive=OLLAMA_KEEP_ALIVE,
                options=chat_opts,
                **self._think_kwargs,
            )
            content = (response.get("message", {}).get("content") or "").strip()

            # Check if model responded with a valid JSON tool call
            tool_call_match = _extract_tool_call(content) if self.enable_tools else None

            if tool_call_match:
                fn_name = tool_call_match["tool"]
                fn_args = tool_call_match["arguments"]

                if on_tool_call:
                    on_tool_call(fn_name, fn_args)

                tool_out = self._execute_tool_safely(fn_name, fn_args)

                self.history.append({"role": "assistant", "content": content})
                self.history.append({
                    "role": "user",
                    "content": (
                        f"[TOOL RESULT for {fn_name}]:\n{tool_out}\n\n"
                        "Interpret the result above and respond to Biruk in clean, natural language. "
                        "NEVER output raw JSON, tool payloads, execution objects, or internal metadata unless explicitly requested."
                    ),
                })

                final_resp = ollama.chat(
                    model=self.model,
                    messages=_with_live_time(self.history),
                    keep_alive=OLLAMA_KEEP_ALIVE,
                    options=chat_opts,
                    **self._think_kwargs,
                )
                final_clean = sanitize_user_output(final_resp.get("message", {}).get("content") or "")
                if not final_clean:
                    final_clean = "Done, sir."
                self.history.append({"role": "assistant", "content": final_clean})
                for token in re.findall(r"\S+|\s+", final_clean):
                    yield token

            else:
                clean_content = sanitize_user_output(content)
                if not clean_content:
                    clean_content = "I didn't receive a clear response—please try rephrasing, sir."
                self.history.append({"role": "assistant", "content": clean_content})
                for token in re.findall(r"\S+|\s+", clean_content):
                    yield token
        finally:
            # Strip bulky one-off RAG/episodic context wrappers from saved history after inference
            # so subsequent turns retain the clean user query without paying old RAG token overhead.
            if user_display_text is not None and 0 <= user_msg_index < len(self.history):
                if self.history[user_msg_index].get("role") == "user":
                    self.history[user_msg_index]["content"] = user_display_text

            if self.persist_session and self.session_memory is not None:
                try:
                    self.save_checkpoint()
                except Exception:
                    pass
