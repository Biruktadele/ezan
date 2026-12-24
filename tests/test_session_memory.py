"""
Unit and Integration Test Suite for Stage 2 Item 1:
Persistent Conversational Checkpointing, Token-Limit Management & Episodic Memory.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.session_memory import (
    SessionMemoryManager,
    compact_history,
    estimate_history_tokens,
    estimate_tokens,
)
from core.brain import AssistantBrain
from core.tools import JarvisTools
from main import handle_slash_command


class TestSessionAndEpisodicMemory(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_sessions.db"
        self.chroma_dir = Path(self.tmpdir.name) / "chroma"
        self.sm = SessionMemoryManager(
            db_path=self.db_path,
            chroma_dir=self.chroma_dir,
            enable_vector_episodes=False,  # Fast deterministic SQLite tests
        )

    def tearDown(self):
        self.sm.close()
        self.tmpdir.cleanup()

    def test_token_estimation_and_compaction_preserves_tool_boundaries(self):
        """Compaction preserves system prompt, recent user+tool turns, and generates summary."""
        history = [{"role": "system", "content": "You are JARVIS."}]
        for i in range(8):
            history.append({"role": "user", "content": f"Turn {i}: Please inspect module_{i}.py " + ("x" * 180)})
            history.append({"role": "assistant", "content": f"Turn {i}: Completed inspection of module_{i}.py " + ("y" * 180)})

        # Add a native tool call sequence at the tail that must NOT be split
        history.append({"role": "user", "content": "Check GPU now"})
        history.append({
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "get_system_status", "arguments": {}}}],
        })
        history.append({"role": "tool", "name": "get_system_status", "content": '{"gpu": {"temperature_c": 42}}'})
        history.append({"role": "assistant", "content": "GPU is at 42C, sir."})

        before_tokens = estimate_history_tokens(history)
        self.assertGreater(before_tokens, 600)

        compacted, summary, evicted = compact_history(
            history,
            max_tokens=500,
            target_tokens=350,
            min_recent_messages=4,
        )

        self.assertTrue(len(evicted) > 0, "Expected older turns to be evicted")
        self.assertTrue(bool(summary), "Expected compaction summary to be generated")
        self.assertEqual(compacted[0]["role"], "system")
        self.assertEqual(compacted[0]["content"], "You are JARVIS.")
        self.assertEqual(compacted[1]["role"], "system")
        self.assertIn("CONVERSATION SUMMARY", compacted[1]["content"])

        # Ensure the tail starts on a clean user message (no orphan tool message)
        first_kept_non_sys = compacted[2]
        self.assertEqual(first_kept_non_sys["role"], "user")
        self.assertEqual(compacted[-1]["content"], "GPU is at 42C, sir.")
        self.assertLess(estimate_history_tokens(compacted), before_tokens)

    def test_checkpoint_and_restore_across_restart(self):
        """Conversations saved to SQLite survive full re-instantiation of manager & brain."""
        sid = self.sm.create_session(model="qwen2.5:7b-instruct-q4_K_M")
        history = [
            {"role": "system", "content": "OLD SYSTEM PROMPT"},
            {"role": "user", "content": "What is my favorite editor?", "display_content": "What is my favorite editor?"},
            {"role": "assistant", "content": "You have not told me yet, sir."},
            {"role": "user", "content": "Remember I use Neovim on Arch Linux."},
            {"role": "assistant", "content": "Noted, sir. Neovim on Arch Linux."},
        ]
        meta = self.sm.save_checkpoint(sid, history, model="qwen2.5:7b-instruct-q4_K_M", summary="Earlier context")
        self.assertEqual(meta["turn_count"], 2)
        self.assertIn("favorite editor", meta["title"].lower())

        # Simulate restart with a fresh SessionMemoryManager & AssistantBrain
        self.sm.close()
        sm2 = SessionMemoryManager(
            db_path=self.db_path,
            chroma_dir=self.chroma_dir,
            enable_vector_episodes=False,
        )
        brain2 = AssistantBrain(
            model="qwen2.5:7b-instruct-q4_K_M",
            enable_tools=True,
            session_memory=sm2,
            persist_session=True,
            auto_restore=True,
        )

        self.assertTrue(brain2.was_restored)
        self.assertEqual(brain2.session_id, sid)
        # Live system prompt is preserved at index 0, not the stale saved one
        self.assertIn("EZAN", brain2.history[0]["content"])
        self.assertNotEqual(brain2.history[0]["content"], "OLD SYSTEM PROMPT")

        display = brain2.get_display_messages()
        roles = [m["role"] for m in display]
        self.assertIn("summary", roles)
        self.assertEqual(roles.count("user"), 2)
        self.assertEqual(roles.count("assistant"), 2)
        sm2.close()

    def test_episodic_memory_store_recall_and_forget(self):
        """Episodic memories can be stored, recalled by keyword, deduplicated, and deleted."""
        ep1 = self.sm.record_episode("Biruk prefers Neovim and Hyprland on Arch Linux.", kind="preference")
        ep1_dup = self.sm.record_episode("Biruk prefers Neovim and Hyprland on Arch Linux.", kind="preference")
        self.assertEqual(ep1, ep1_dup)

        ep2 = self.sm.record_episode("RTX 4070 thermal alert threshold is 78 Celsius.", kind="fact")

        recalled = self.sm.recall_episodes("Which Linux editor does Biruk prefer?", top_k=3)
        self.assertTrue(len(recalled) >= 1)
        self.assertIn("Neovim", recalled[0]["content"])

        self.assertTrue(self.sm.forget_episode(ep2))
        remaining = self.sm.list_episodes()
        self.assertEqual(len(remaining), 1)

    def test_brain_stream_persists_and_strips_rag_wrapper(self):
        """AssistantBrain persists clean user_display_text and auto-compacts when budget is tight."""
        brain = AssistantBrain(
            model="qwen2.5:7b-instruct-q4_K_M",
            enable_tools=True,
            session_memory=self.sm,
            persist_session=True,
            auto_restore=False,
            max_context_tokens=900,
            compact_target_tokens=500,
        )

        fake_reply = {"message": {"role": "assistant", "content": "Acknowledged, sir."}}
        with patch("core.brain.ollama.chat", return_value=fake_reply):
            rag_wrapped = brain.build_prompt_with_context(
                "What did we decide about Stage 2?",
                [{"content": "Huge reference text " * 60, "metadata": {"source": "plan.md", "page": 1}}],
                episodic_memories=[{"kind": "project", "content": "Stage 2 starts with persistent memory."}],
            )
            self.assertIn("EPISODIC MEMORY", rag_wrapped)
            self.assertIn("REFERENCE MATERIAL", rag_wrapped)

            tokens = list(brain.stream_response(rag_wrapped, user_display_text="What did we decide about Stage 2?"))
            self.assertEqual("".join(tokens), "Acknowledged, sir.")

        # Verify saved user message in history has the clean display text, NOT the 1,200-char RAG blob
        user_msgs = [m for m in brain.history if m.get("role") == "user"]
        self.assertEqual(len(user_msgs), 1)
        self.assertEqual(user_msgs[0]["content"], "What did we decide about Stage 2?")

        # Verify checkpoint written to SQLite
        loaded = self.sm.load_session(brain.session_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["turn_count"], 1)

        # Trigger new_session and verify old session gets an episodic summary
        old_sid = brain.session_id
        new_sid = brain.new_session()
        self.assertNotEqual(old_sid, new_sid)
        episodes = self.sm.list_episodes(kind="session_summary")
        self.assertTrue(len(episodes) >= 1)

    def test_tools_memory_dispatch_and_cli_slash_commands(self):
        """JarvisTools episodic tools and CLI slash commands work end-to-end."""
        tools = JarvisTools(session_memory=self.sm)
        res = tools.execute("remember_memory", {"fact": "Biruk's GPU is an RTX 4070.", "category": "hardware"})
        self.assertIn("[SUCCESS]", res)

        recalled = tools.execute("recall_memories", {"query": "RTX 4070"})
        self.assertIn("RTX 4070", recalled)

        brain = AssistantBrain(
            model="qwen2.5:7b-instruct-q4_K_M",
            enable_tools=False,
            session_memory=self.sm,
            persist_session=True,
        )
        self.assertTrue(handle_slash_command("/remember I drink black coffee.", brain, self.sm))
        self.assertTrue(handle_slash_command("/stats", brain, self.sm))
        self.assertTrue(handle_slash_command("/sessions", brain, self.sm))
        self.assertTrue(handle_slash_command("/memory", brain, self.sm))
        self.assertTrue(handle_slash_command("/new", brain, self.sm))
        self.assertFalse(handle_slash_command("normal prompt", brain, self.sm))

        sessions_out = tools.execute("list_past_sessions", {"limit": 5})
        self.assertIn("Saved Conversation Sessions", sessions_out)

    def test_brain_auto_compaction_across_many_turns(self):
        """Exceeding max_context_tokens triggers automatic compaction and archives an episode."""
        brain = AssistantBrain(
            model="qwen2.5:7b-instruct-q4_K_M",
            enable_tools=False,
            session_memory=self.sm,
            persist_session=True,
            auto_restore=False,
            max_context_tokens=550,
            compact_target_tokens=300,
        )

        # Force deterministic fallback summary by raising in LLM summarizer call only on summary prompt
        def fake_chat(model, messages, **kwargs):
            sys_txt = messages[0].get("content", "") if messages else ""
            if "memory summaries" in sys_txt:
                return {"message": {"role": "assistant", "content": "- Discussed modules 0 through 4."}}
            return {"message": {"role": "assistant", "content": "Completed step " + ("data " * 25)}}

        with patch("core.brain.ollama.chat", side_effect=fake_chat):
            for i in range(6):
                list(brain.stream_response(f"Run diagnostic check #{i} " + ("detail " * 20)))

        self.assertGreaterEqual(brain.compaction_count, 1)
        self.assertTrue(bool(brain.session_summary))
        stats = brain.get_token_stats()
        self.assertTrue(stats["has_summary"])
        episodes = self.sm.list_episodes(kind="compacted_segment")
        self.assertGreaterEqual(len(episodes), 1)


if __name__ == "__main__":
    unittest.main()
