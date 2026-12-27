"""
Multi-Provider LLM Layer & Hybrid Router for EZAN.

Supports:
  - ollama         : Local Ollama runtime (default, offline, private)
  - gemini         : Google Gemini REST API (native generateContent / SSE)
  - openai_compat  : Any OpenAI-compatible Chat Completions endpoint
                     (OpenRouter, Groq, DeepSeek, OpenAI, Together, etc.)

Security guarantees:
  - API keys are loaded solely from process env or gitignored `.env`.
  - Status / telemetry dicts NEVER expose API key values.
  - Custom `base_url` values are validated against cloud-metadata SSRF targets.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple
from urllib.parse import urlparse

import ollama
import requests

from config import (
    BASE_DIR,
    CLOUD_ESCALATE_CHAR_THRESHOLD,
    CLOUD_PROVIDER,
    GEMINI_MODEL,
    LLM_MODE,
    LLM_MODEL,
    LLM_NUM_CTX,
    LLM_TEMPERATURE,
    LLM_THINK,
    OLLAMA_KEEP_ALIVE,
    OPENAI_COMPAT_BASE_URL,
    OPENAI_COMPAT_MODEL,
)
from core.browser import validate_http_url
from core.security import is_blocked_browser_host

VALID_MODES = ("local", "hybrid", "cloud")
VALID_CLOUD_PROVIDERS = ("auto", "gemini", "openai_compat")

_ENV_LOADED = False

# Explicit user prefixes / triggers to force cloud routing on a single turn
_CLOUD_PREFIX_RE = re.compile(r"^\s*(?:@cloud|/cloud|@online)\s+", re.IGNORECASE)
_CLOUD_ASK_RE = re.compile(
    r"\b(?:use|ask|switch\s+to)\s+(?:the\s+)?(?:cloud|online\s+model|gemini|openai|claude|gpt)\b",
    re.IGNORECASE,
)
_LOCAL_PREFIX_RE = re.compile(r"^\s*(?:@local|/local)\s+", re.IGNORECASE)

# Tasks that benefit from stronger cloud reasoning when mode == "hybrid"
_HARD_TASK_RE = re.compile(
    r"\b(?:"
    r"system\s+design|architect(?:ure)?|trade-?offs?|compare\s+.*\s+and\s+|"
    r"refactor\s+(?:this|the|my)\s+(?:entire|whole|module|codebase)|"
    r"security\s+audit|threat\s+model|debug\s+.*race\s+condition|"
    r"time\s+complexity|prove\s+that|derive\s+the|optimize\s+this\s+algorithm|"
    r"deep\s+dive|comprehensive\s+(?:plan|analysis|strategy|guide)|"
    r"military\s+strategy|ooda\s+loop"
    r")\b",
    re.IGNORECASE,
)

# Simple local-only intents that should NEVER escalate to cloud
_LOCAL_INTENT_RE = re.compile(
    r"\b(?:"
    r"open|launch|start|close|kill|camera|webcam|eyeglasses|glasses|screen|"
    r"obsidian|note|journal|reminder|alert|battery|gpu|vram|cpu|ram|disk|"
    r"ls|list\s+files|read\s+file|terminal|command|pong|2048"
    r")\b",
    re.IGNORECASE,
)


def load_dotenv_file(env_path: Optional[Path] = None) -> None:
    """Minimal `.env` loader (no external dependency). Does not override existing env vars."""
    global _ENV_LOADED
    if _ENV_LOADED and env_path is None:
        return
    path = env_path or (BASE_DIR / ".env")
    if env_path is None:
        _ENV_LOADED = True
    if not path.is_file():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


def _is_thinking_model(model: str) -> bool:
    low = (model or "").lower()
    return any(tag in low for tag in ("qwen3", "deepseek-r1"))


def _thinking_kwargs(model: str) -> Dict[str, Any]:
    return {"think": LLM_THINK} if _is_thinking_model(model) else {}


def _safe_base_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    if not clean:
        return ""
    normalized = validate_http_url(clean)
    if not normalized or is_blocked_browser_host(normalized):
        raise ValueError(f"Blocked unsafe cloud base URL: {clean}")
    return normalized.rstrip("/")


def _mask_host(url: str) -> str:
    try:
        return urlparse(url).netloc or ""
    except Exception:
        return ""


def _parse_json_args(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return {}


def _strip_keys_recursive(obj: Any, drop_keys: Tuple[str, ...]) -> Any:
    """Recursively strip JSON Schema keys unsupported by Gemini functionDeclarations."""
    if isinstance(obj, dict):
        return {k: _strip_keys_recursive(v, drop_keys) for k, v in obj.items() if k not in drop_keys}
    if isinstance(obj, list):
        return [_strip_keys_recursive(v, drop_keys) for v in obj]
    return obj


def _to_gemini_payload(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]] = None,
    temperature: float = LLM_TEMPERATURE,
) -> Dict[str, Any]:
    system_parts: List[str] = []
    contents: List[Dict[str, Any]] = []

    for m in messages:
        role = m.get("role", "")
        text = str(m.get("content") or "")
        if role == "system":
            if text.strip():
                system_parts.append(text.strip())
            continue

        if role == "user":
            contents.append({"role": "user", "parts": [{"text": text}]})
        elif role == "assistant":
            parts: List[Dict[str, Any]] = []
            if text:
                parts.append({"text": text})
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") if isinstance(tc, dict) else None
                if isinstance(fn, dict) and fn.get("name"):
                    parts.append({
                        "functionCall": {
                            "name": str(fn["name"]),
                            "args": _parse_json_args(fn.get("arguments")),
                        }
                    })
            if parts:
                contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            fn_name = str(m.get("name") or "tool")
            contents.append({
                "role": "user",
                "parts": [{
                    "functionResponse": {
                        "name": fn_name,
                        "response": {"result": text},
                    }
                }],
            })

    payload: Dict[str, Any] = {
        "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
        "generationConfig": {"temperature": float(temperature)},
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    if tools:
        decls = []
        for t in tools:
            fn = t.get("function") if isinstance(t, dict) else None
            if not isinstance(fn, dict) or not fn.get("name"):
                continue
            params = fn.get("parameters") or {"type": "object", "properties": {}}
            decls.append({
                "name": str(fn["name"]),
                "description": str(fn.get("description") or ""),
                "parameters": _strip_keys_recursive(params, ("additionalProperties", "$schema", "default")),
            })
        if decls:
            payload["tools"] = [{"functionDeclarations": decls}]
    return payload


def _to_openai_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for idx, m in enumerate(messages):
        role = m.get("role", "user")
        content = str(m.get("content") or "")
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for tc_i, tc in enumerate(m.get("tool_calls") or []):
                fn = tc.get("function") if isinstance(tc, dict) else None
                if not isinstance(fn, dict) or not fn.get("name"):
                    continue
                calls.append({
                    "id": str(tc.get("id") or f"call_{idx}_{tc_i}"),
                    "type": "function",
                    "function": {
                        "name": str(fn["name"]),
                        "arguments": json.dumps(_parse_json_args(fn.get("arguments"))),
                    },
                })
            out.append({"role": "assistant", "content": content or None, "tool_calls": calls})
        elif role == "tool":
            # Match synthetic tool_call_id if present in prior assistant message
            call_id = str(m.get("tool_call_id") or "")
            fn_name = str(m.get("name") or "")
            if not call_id:
                for prev in reversed(out):
                    if prev.get("role") == "assistant" and prev.get("tool_calls"):
                        matched = [c for c in prev["tool_calls"] if c["function"]["name"] == fn_name]
                        call_id = (matched[0] if matched else prev["tool_calls"][0])["id"]
                        break
            out.append({
                "role": "tool",
                "tool_call_id": call_id or f"call_{idx}",
                "content": content,
            })
        else:
            out.append({"role": role if role in ("system", "user", "assistant") else "user", "content": content})
    return out


class OllamaProvider:
    name = "ollama"

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = LLM_TEMPERATURE,
        num_ctx: int = LLM_NUM_CTX,
    ) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "keep_alive": OLLAMA_KEEP_ALIVE,
            "options": {"num_ctx": num_ctx, "temperature": temperature},
            **_thinking_kwargs(model),
        }
        if tools:
            kwargs["tools"] = tools
        resp = ollama.chat(**kwargs)
        msg = resp.get("message", {}) if isinstance(resp, dict) else getattr(resp, "message", {})
        if isinstance(msg, dict):
            content = msg.get("content") or ""
            tool_calls = msg.get("tool_calls")
        else:
            content = getattr(msg, "content", "") or ""
            tool_calls = getattr(msg, "tool_calls", None)
        return {
            "message": {"role": "assistant", "content": content, "tool_calls": tool_calls},
            "provider": self.name,
            "model": model,
        }

    def stream_chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        temperature: float = LLM_TEMPERATURE,
        num_ctx: int = LLM_NUM_CTX,
    ) -> Generator[str, None, None]:
        stream = ollama.chat(
            model=model,
            messages=messages,
            stream=True,
            keep_alive=OLLAMA_KEEP_ALIVE,
            options={"num_ctx": num_ctx, "temperature": temperature},
            **_thinking_kwargs(model),
        )
        for chunk in stream:
            t = chunk.get("message", {}).get("content") or ""
            if t:
                yield t


class GeminiProvider:
    name = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, api_key: Optional[str] = None, default_model: str = GEMINI_MODEL):
        load_dotenv_file()
        self._explicit_key = api_key
        self.default_model = default_model

    @property
    def api_key(self) -> str:
        if self._explicit_key is not None:
            return self._explicit_key
        return (os.environ.get("EZAN_GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = LLM_TEMPERATURE,
        timeout: float = 45.0,
    ) -> Dict[str, Any]:
        if not self.configured:
            raise RuntimeError("Gemini API key not configured (set GEMINI_API_KEY in env or .env).")
        use_model = model or self.default_model
        url = f"{self.BASE_URL}/models/{use_model}:generateContent"
        payload = _to_gemini_payload(messages, tools=tools, temperature=temperature)
        resp = requests.post(url, headers=self._headers(), json=payload, timeout=timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:240]}")
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []

        text_parts: List[str] = []
        tool_calls: List[Dict[str, Any]] = []
        for p in parts:
            if isinstance(p.get("text"), str):
                text_parts.append(p["text"])
            fc = p.get("functionCall")
            if isinstance(fc, dict) and fc.get("name"):
                tool_calls.append({
                    "function": {
                        "name": str(fc["name"]),
                        "arguments": _parse_json_args(fc.get("args")),
                    }
                })
        return {
            "message": {
                "role": "assistant",
                "content": "".join(text_parts),
                "tool_calls": tool_calls or None,
            },
            "provider": self.name,
            "model": use_model,
        }

    def stream_chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        temperature: float = LLM_TEMPERATURE,
        timeout: float = 60.0,
    ) -> Generator[str, None, None]:
        if not self.configured:
            raise RuntimeError("Gemini API key not configured (set GEMINI_API_KEY in env or .env).")
        use_model = model or self.default_model
        url = f"{self.BASE_URL}/models/{use_model}:streamGenerateContent?alt=sse"
        payload = _to_gemini_payload(messages, tools=None, temperature=temperature)
        with requests.post(url, headers=self._headers(), json=payload, stream=True, timeout=timeout) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:240]}")
            for raw_line in resp.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                data_str = raw_line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    data = json.loads(data_str)
                except Exception:
                    continue
                candidates = data.get("candidates") or []
                parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
                for p in parts:
                    txt = p.get("text")
                    if isinstance(txt, str) and txt:
                        yield txt


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        default_model: str = OPENAI_COMPAT_MODEL,
    ):
        load_dotenv_file()
        self._explicit_key = api_key
        self._explicit_base_url = base_url
        self.default_model = default_model

    @property
    def api_key(self) -> str:
        if self._explicit_key is not None:
            return self._explicit_key
        return (os.environ.get("EZAN_OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()

    @property
    def base_url(self) -> str:
        raw = (
            self._explicit_base_url
            if self._explicit_base_url is not None
            else (
                os.environ.get("EZAN_OPENAI_BASE_URL")
                or os.environ.get("OPENAI_BASE_URL")
                or os.environ.get("OPENAI_API_BASE")
                or OPENAI_COMPAT_BASE_URL
            )
        )
        return (raw or OPENAI_COMPAT_BASE_URL).strip().rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.base_url)

    def _endpoint(self) -> str:
        safe_base = _safe_base_url(self.base_url)
        if safe_base.endswith("/chat/completions"):
            return safe_base
        return f"{safe_base}/chat/completions"

    def _headers(self) -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = LLM_TEMPERATURE,
        timeout: float = 45.0,
    ) -> Dict[str, Any]:
        if not self.configured:
            raise RuntimeError("OpenAI-compatible API key not configured (set EZAN_OPENAI_API_KEY or OPENAI_API_KEY).")
        use_model = model or self.default_model
        payload: Dict[str, Any] = {
            "model": use_model,
            "messages": _to_openai_messages(messages),
            "temperature": float(temperature),
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        resp = requests.post(self._endpoint(), headers=self._headers(), json=payload, timeout=timeout)
        if resp.status_code != 200:
            raise RuntimeError(f"OpenAI-compat HTTP {resp.status_code}: {resp.text[:240]}")
        data = resp.json()
        choices = data.get("choices") or []
        msg = choices[0].get("message", {}) if choices else {}
        content = msg.get("content") or ""
        raw_calls = msg.get("tool_calls") or []
        tool_calls: List[Dict[str, Any]] = []
        for tc in raw_calls:
            fn = tc.get("function") if isinstance(tc, dict) else None
            if isinstance(fn, dict) and fn.get("name"):
                tool_calls.append({
                    "id": tc.get("id"),
                    "function": {
                        "name": str(fn["name"]),
                        "arguments": _parse_json_args(fn.get("arguments")),
                    },
                })
        return {
            "message": {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls or None,
            },
            "provider": self.name,
            "model": use_model,
        }

    def stream_chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        temperature: float = LLM_TEMPERATURE,
        timeout: float = 60.0,
    ) -> Generator[str, None, None]:
        if not self.configured:
            raise RuntimeError("OpenAI-compatible API key not configured (set EZAN_OPENAI_API_KEY or OPENAI_API_KEY).")
        use_model = model or self.default_model
        payload: Dict[str, Any] = {
            "model": use_model,
            "messages": _to_openai_messages(messages),
            "temperature": float(temperature),
            "stream": True,
        }
        with requests.post(self._endpoint(), headers=self._headers(), json=payload, stream=True, timeout=timeout) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"OpenAI-compat HTTP {resp.status_code}: {resp.text[:240]}")
            for raw_line in resp.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                data_str = raw_line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    data = json.loads(data_str)
                except Exception:
                    continue
                choices = data.get("choices") or []
                delta = choices[0].get("delta", {}) if choices else {}
                txt = delta.get("content")
                if isinstance(txt, str) and txt:
                    yield txt


@dataclass
class RouteDecision:
    provider: str
    model: str
    reason: str
    cleaned_prompt: str


class ModelRouter:
    """Chooses between local Ollama and optional cloud providers with safe local fallback."""

    def __init__(
        self,
        mode: Optional[str] = None,
        local_model: Optional[str] = None,
        cloud_provider: Optional[str] = None,
        gemini_model: Optional[str] = None,
        openai_compat_model: Optional[str] = None,
        escalate_char_threshold: int = CLOUD_ESCALATE_CHAR_THRESHOLD,
        ollama_provider: Optional[OllamaProvider] = None,
        gemini_provider: Optional[GeminiProvider] = None,
        openai_provider: Optional[OpenAICompatProvider] = None,
    ):
        load_dotenv_file()
        eff_mode = (mode or os.environ.get("EZAN_LLM_MODE") or LLM_MODE).strip().lower()
        eff_cloud = (cloud_provider or os.environ.get("EZAN_CLOUD_PROVIDER") or CLOUD_PROVIDER).strip().lower()
        if eff_cloud == "openai":
            eff_cloud = "openai_compat"
        eff_gemini_model = (gemini_model or os.environ.get("EZAN_GEMINI_MODEL") or GEMINI_MODEL).strip()
        eff_openai_model = (openai_compat_model or os.environ.get("EZAN_OPENAI_MODEL") or OPENAI_COMPAT_MODEL).strip()

        self.mode = eff_mode if eff_mode in VALID_MODES else "hybrid"
        self.local_model = local_model or LLM_MODEL
        self.cloud_provider = eff_cloud if eff_cloud in VALID_CLOUD_PROVIDERS else "auto"
        self.gemini_model = eff_gemini_model
        self.openai_compat_model = eff_openai_model
        self.escalate_char_threshold = escalate_char_threshold

        self.ollama = ollama_provider or OllamaProvider()
        self.gemini = gemini_provider or GeminiProvider(default_model=eff_gemini_model)
        self.openai_compat = openai_provider or OpenAICompatProvider(default_model=eff_openai_model)

    def _pick_cloud(self) -> Optional[Tuple[str, str]]:
        if self.cloud_provider == "gemini":
            return ("gemini", self.gemini_model) if self.gemini.configured else None
        if self.cloud_provider == "openai_compat":
            return ("openai_compat", self.openai_compat_model) if self.openai_compat.configured else None
        # Auto: prefer Gemini, then OpenAI-compatible
        if self.gemini.configured:
            return ("gemini", self.gemini_model)
        if self.openai_compat.configured:
            return ("openai_compat", self.openai_compat_model)
        return None

    def get_provider(self, name: str):
        if name == "gemini":
            return self.gemini
        if name == "openai_compat":
            return self.openai_compat
        return self.ollama

    def route(self, user_text: str, is_greeting: bool = False) -> RouteDecision:
        raw = (user_text or "").strip()

        # 1. Explicit per-message override prefixes
        if _LOCAL_PREFIX_RE.match(raw):
            return RouteDecision("ollama", self.local_model, "explicit_local", _LOCAL_PREFIX_RE.sub("", raw, count=1).strip())

        if _CLOUD_PREFIX_RE.match(raw):
            cleaned = _CLOUD_PREFIX_RE.sub("", raw, count=1).strip()
            cloud = self._pick_cloud()
            if cloud:
                return RouteDecision(cloud[0], cloud[1], "explicit_cloud", cleaned)
            return RouteDecision("ollama", self.local_model, "cloud_unconfigured_fallback", cleaned)

        # 2. Pure greetings always stay fast & local
        if is_greeting:
            return RouteDecision("ollama", self.local_model, "greeting_local", raw)

        # 3. Mode-based routing
        if self.mode == "local":
            return RouteDecision("ollama", self.local_model, "mode_local", raw)

        cloud = self._pick_cloud()
        if self.mode == "cloud":
            if cloud:
                return RouteDecision(cloud[0], cloud[1], "mode_cloud", raw)
            return RouteDecision("ollama", self.local_model, "cloud_unconfigured_fallback", raw)

        # 4. Hybrid mode: smart escalation only when cloud is configured
        if cloud is not None:
            if _CLOUD_ASK_RE.search(raw):
                return RouteDecision(cloud[0], cloud[1], "user_requested_cloud", raw)
            if not _LOCAL_INTENT_RE.search(raw):
                if len(raw) >= self.escalate_char_threshold or _HARD_TASK_RE.search(raw):
                    return RouteDecision(cloud[0], cloud[1], "hybrid_escalated", raw)

        return RouteDecision("ollama", self.local_model, "hybrid_local", raw)

    def configure(
        self,
        mode: Optional[str] = None,
        local_model: Optional[str] = None,
        cloud_provider: Optional[str] = None,
        cloud_model: Optional[str] = None,
    ) -> Dict[str, Any]:
        if mode is not None:
            m = mode.strip().lower()
            if m not in VALID_MODES:
                raise ValueError(f"Invalid mode '{mode}'. Choose from: {', '.join(VALID_MODES)}")
            self.mode = m
        if local_model is not None and local_model.strip():
            self.local_model = local_model.strip()
        if cloud_provider is not None:
            cp = cloud_provider.strip().lower()
            if cp == "openai":
                cp = "openai_compat"
            if cp not in VALID_CLOUD_PROVIDERS:
                raise ValueError(f"Invalid cloud provider '{cloud_provider}'. Choose from: auto, gemini, openai_compat")
            self.cloud_provider = cp
        if cloud_model is not None and cloud_model.strip():
            cm = cloud_model.strip()
            target = self.cloud_provider
            if target == "auto":
                target = "gemini" if cm.lower().startswith("gemini") else "openai_compat"
            if target == "gemini":
                self.gemini_model = cm
                self.gemini.default_model = cm
            else:
                self.openai_compat_model = cm
                self.openai_compat.default_model = cm
        return self.status()

    def status(self, list_local_models: bool = False) -> Dict[str, Any]:
        cloud = self._pick_cloud()
        local_models: List[str] = []
        if list_local_models:
            try:
                listed = ollama.list()
                raw_models = listed.get("models", []) if isinstance(listed, dict) else getattr(listed, "models", [])
                for item in raw_models:
                    name = item.get("name") or item.get("model") if isinstance(item, dict) else getattr(item, "model", None)
                    if name:
                        local_models.append(str(name))
            except Exception:
                pass
        return {
            "mode": self.mode,
            "localModel": self.local_model,
            "cloudProvider": self.cloud_provider,
            "activeCloudProvider": cloud[0] if cloud else None,
            "activeCloudModel": cloud[1] if cloud else None,
            "defaultProvider": cloud[0] if (self.mode == "cloud" and cloud) else "ollama",
            "defaultModel": cloud[1] if (self.mode == "cloud" and cloud) else self.local_model,
            "localModels": local_models,
            "providers": {
                "ollama": {"configured": True, "model": self.local_model},
                "gemini": {"configured": self.gemini.configured, "model": self.gemini_model},
                "openai_compat": {
                    "configured": self.openai_compat.configured,
                    "model": self.openai_compat_model,
                    "host": _mask_host(self.openai_compat.base_url),
                },
            },
        }
