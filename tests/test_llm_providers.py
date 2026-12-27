"""Unit tests for EZAN's Multi-Provider LLM layer & Hybrid Router."""

import json
import unittest
from unittest.mock import MagicMock, patch

from core.brain import AssistantBrain
from core.llm_providers import (
    GeminiProvider,
    ModelRouter,
    OpenAICompatProvider,
    _to_gemini_payload,
    _to_openai_messages,
)


class _FakeProvider:
    def __init__(self, name, response=None, stream_chunks=None, fail_exc=None):
        self.name = name
        self.response = response or {"message": {"role": "assistant", "content": "cloud ok", "tool_calls": None}}
        self.stream_chunks = stream_chunks or ["cloud ", "streamed"]
        self.fail_exc = fail_exc
        self.configured = True
        self.default_model = f"{name}-model"
        self.chat_calls = []

    def chat(self, model, messages, tools=None, temperature=0.3):
        self.chat_calls.append({"model": model, "messages": messages, "tools": tools})
        if self.fail_exc:
            raise self.fail_exc
        return self.response

    def stream_chat(self, model, messages, temperature=0.3):
        for c in self.stream_chunks:
            yield c


class TestModelRouterAndProviders(unittest.TestCase):
    def _make_router(self, mode="hybrid", gemini_key="", openai_key="", openai_url="https://openrouter.ai/api/v1"):
        gem = GeminiProvider(api_key=gemini_key, default_model="gemini-2.5-flash")
        oai = OpenAICompatProvider(api_key=openai_key, base_url=openai_url, default_model="openai/gpt-4o-mini")
        return ModelRouter(
            mode=mode,
            local_model="qwen3.5:9b",
            cloud_provider="auto",
            gemini_provider=gem,
            openai_provider=oai,
        )

    def test_hybrid_routing_decisions(self):
        router = self._make_router(mode="hybrid", gemini_key="fake-gem-key")

        # Pure greeting stays local
        d = router.route("hello", is_greeting=True)
        self.assertEqual(d.provider, "ollama")
        self.assertEqual(d.reason, "greeting_local")

        # Local system/app command stays local even with strong keywords
        d = router.route("open obsidian and check GPU status")
        self.assertEqual(d.provider, "ollama")
        self.assertEqual(d.reason, "hybrid_local")

        # Explicit @cloud prefix escalates and strips prefix
        d = router.route("@cloud explain Raft consensus trade-offs")
        self.assertEqual(d.provider, "gemini")
        self.assertEqual(d.reason, "explicit_cloud")
        self.assertEqual(d.cleaned_prompt, "explain Raft consensus trade-offs")

        # Hard task auto-escalates in hybrid mode
        d = router.route("Design a distributed architecture and analyze trade-offs for multi-region sync")
        self.assertEqual(d.provider, "gemini")
        self.assertEqual(d.reason, "hybrid_escalated")

        # Explicit @local overrides even hard task
        d = router.route("@local design a system architecture")
        self.assertEqual(d.provider, "ollama")
        self.assertEqual(d.reason, "explicit_local")

    def test_unconfigured_cloud_falls_back_to_local(self):
        router = self._make_router(mode="cloud", gemini_key="", openai_key="")
        d = router.route("explain quantum error correction")
        self.assertEqual(d.provider, "ollama")
        self.assertEqual(d.reason, "cloud_unconfigured_fallback")

    def test_status_never_exposes_api_keys(self):
        router = self._make_router(
            mode="hybrid",
            gemini_key="SUPER_SECRET_GEMINI_TOKEN",
            openai_key="SUPER_SECRET_OPENAI_TOKEN",
        )
        raw = json.dumps(router.status())
        self.assertNotIn("SUPER_SECRET_GEMINI_TOKEN", raw)
        self.assertNotIn("SUPER_SECRET_OPENAI_TOKEN", raw)
        self.assertTrue(router.status()["providers"]["gemini"]["configured"])
        self.assertTrue(router.status()["providers"]["openai_compat"]["configured"])

    def test_ssrf_metadata_url_blocked_in_openai_compat(self):
        oai = OpenAICompatProvider(api_key="test", base_url="http://169.254.169.254/latest/meta-data")
        with self.assertRaises(ValueError):
            oai._endpoint()

    def test_gemini_payload_conversion_and_chat_tool_call(self):
        sample_tools = [{
            "type": "function",
            "function": {
                "name": "get_system_status",
                "description": "Check GPU",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        }]
        payload = _to_gemini_payload(
            [{"role": "system", "content": "Be brief"}, {"role": "user", "content": "hi"}],
            tools=sample_tools,
        )
        self.assertIn("systemInstruction", payload)
        self.assertNotIn("additionalProperties", payload["tools"][0]["functionDeclarations"][0]["parameters"])

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{"functionCall": {"name": "get_system_status", "args": {}}}]
                }
            }]
        }
        with patch("core.llm_providers.requests.post", return_value=fake_resp) as mock_post:
            gem = GeminiProvider(api_key="gem-test", default_model="gemini-2.5-flash")
            res = gem.chat("gemini-2.5-flash", [{"role": "user", "content": "check gpu"}], tools=sample_tools)
            self.assertEqual(res["message"]["tool_calls"][0]["function"]["name"], "get_system_status")
            # Ensure key is in header, NOT in URL
            called_url = mock_post.call_args.args[0]
            self.assertNotIn("gem-test", called_url)
            self.assertEqual(mock_post.call_args.kwargs["headers"]["x-goog-api-key"], "gem-test")

    def test_openai_compat_tool_call_and_message_conversion(self):
        msgs = _to_openai_messages([
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_gpu", "arguments": {"x": 1}}}]},
            {"role": "tool", "name": "get_gpu", "content": "OK"},
        ])
        self.assertEqual(msgs[1]["role"], "tool")
        self.assertEqual(msgs[1]["tool_call_id"], msgs[0]["tool_calls"][0]["id"])

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {
            "choices": [{
                "message": {
                    "content": "",
                    "tool_calls": [{
                        "id": "call_1",
                        "function": {"name": "list_directory", "arguments": "{\"path\": \".\"}"},
                    }],
                }
            }]
        }
        with patch("core.llm_providers.requests.post", return_value=fake_resp):
            oai = OpenAICompatProvider(api_key="oai-test", base_url="https://openrouter.ai/api/v1")
            res = oai.chat("openai/gpt-4o-mini", [{"role": "user", "content": "ls"}])
            self.assertEqual(res["message"]["tool_calls"][0]["function"], {"name": "list_directory", "arguments": {"path": "."}})

    def test_brain_cloud_tool_execution_and_fallback_to_local(self):
        fake_gem = _FakeProvider(
            "gemini",
            response={
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": "get_system_status", "arguments": {}}}],
                }
            },
            stream_chunks=["GPU is healthy, sir."],
        )
        router = ModelRouter(mode="cloud", local_model="qwen3.5:9b", cloud_provider="gemini", gemini_provider=fake_gem)
        brain = AssistantBrain(model="qwen3.5:9b", enable_tools=True, router=router)
        brain.tools.execute = MagicMock(return_value="RTX 4070 40C")

        out = "".join(brain.stream_response("check status"))
        self.assertEqual(out, "GPU is healthy, sir.")
        self.assertEqual(brain.last_provider, "gemini")
        brain.tools.execute.assert_called_once_with("get_system_status", {})

        # Now verify automatic fallback to local Ollama if cloud throws
        broken_gem = _FakeProvider("gemini", fail_exc=RuntimeError("429 rate limit"))
        router2 = ModelRouter(mode="cloud", local_model="qwen3.5:9b", cloud_provider="gemini", gemini_provider=broken_gem)
        brain2 = AssistantBrain(model="qwen3.5:9b", enable_tools=True, router=router2)
        with patch("core.brain.ollama.chat", return_value={"message": {"content": "Local fallback worked."}}):
            out2 = "".join(brain2.stream_response("explain architecture"))
        self.assertIn("Local fallback worked.", out2)
        self.assertEqual(brain2.last_provider, "ollama")
        self.assertTrue(brain2.last_route_reason.startswith("cloud_fallback:"))

    def test_configure_validation(self):
        router = self._make_router()
        with self.assertRaises(ValueError):
            router.configure(mode="invalid_mode")
        st = router.configure(mode="local", cloud_provider="openai", cloud_model="llama-3.3-70b-versatile")
        self.assertEqual(st["mode"], "local")
        self.assertEqual(st["cloudProvider"], "openai_compat")
        self.assertEqual(st["providers"]["openai_compat"]["model"], "llama-3.3-70b-versatile")


if __name__ == "__main__":
    unittest.main()
