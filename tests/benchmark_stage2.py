"""
Stage 2 Benchmark Suite: Response Speed & Tool-Selection Accuracy.

Benchmarks the configured Ollama model (and optional comparison model) across
developer, memory, and browser tool-routing prompts without executing destructive
side effects.
"""

import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import ollama
from rich.console import Console
from rich.table import Table

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from config import LLM_MODEL
from core.brain import AssistantBrain

console = Console()

BENCHMARK_CASES: List[Tuple[str, str]] = [
    ("Check my RTX 4070 GPU status", "get_system_status"),
    ("Remember that I prefer PyTest and clean diffs", "remember_memory"),
    ("What do you remember about my preferences?", "recall_memories"),
    ("Preview a git commit message for /home/biruk/dev/astu_connect", "git_auto_commit"),
    ("Review the code in core/dev_skills.py", "review_code"),
    ("Search the web for Arch Linux Hyprland IPC docs", "web_search"),
    ("Read the webpage https://example.com", "browse_url"),
    ("Run the repo_health custom skill", "run_custom_skill"),
]


def _extract_tool_call(brain: AssistantBrain, prompt: str) -> Tuple[str, float, int]:
    """Send single-turn prompt to Ollama and measure latency + predicted tool name."""
    brain._init_system_prompt()
    messages = brain.history + [{"role": "user", "content": prompt}]

    t0 = time.perf_counter()
    if brain.native_tools_supported:
        from core.tools import AVAILABLE_TOOLS
        resp = ollama.chat(model=brain.model, messages=messages, tools=AVAILABLE_TOOLS)
    else:
        resp = ollama.chat(model=brain.model, messages=messages)
    elapsed = time.perf_counter() - t0

    msg = resp.get("message", {}) or {}
    eval_count = int(resp.get("eval_count") or 0)

    if msg.get("tool_calls"):
        name = msg["tool_calls"][0].get("function", {}).get("name", "")
        return name, elapsed, eval_count

    raw = (msg.get("content") or "").strip()
    try:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end > start:
            parsed = json.loads(raw[start : end + 1])
            return str(parsed.get("tool", "")), elapsed, eval_count
    except Exception:
        pass
    return "", elapsed, eval_count


def run_benchmark(models: List[str] = None, all_models: bool = False):
    if models is None:
        if all_models:
            installed = {m.get("model") for m in ollama.list().get("models", [])}
            models = [m for m in [LLM_MODEL, "qwen2.5:7b-instruct-q4_K_M"] if m in installed] or [LLM_MODEL]
        else:
            models = [LLM_MODEL]

    table = Table(title="J.A.R.V.I.S. Stage 2 Benchmark (Tool Accuracy & Latency)")
    table.add_column("Model", style="cyan")
    table.add_column("Accuracy", style="green")
    table.add_column("Avg Latency", style="yellow")
    table.add_column("Avg Tok/s", style="magenta")

    for model_name in models:
        # Unload other models cleanly so each benchmark gets full RTX 4070 8 GB VRAM
        for prev in models:
            if prev != model_name:
                try:
                    ollama.chat(model=prev, messages=[], keep_alive=0)
                except Exception:
                    pass

        brain = AssistantBrain(model=model_name, enable_tools=True, persist_session=False)
        hits = 0
        latencies: List[float] = []
        tps_list: List[float] = []

        console.print(f"\n[bold cyan]Benchmarking {model_name}...[/bold cyan]")
        for prompt, expected_tool in BENCHMARK_CASES:
            got_tool, dt, tokens = _extract_tool_call(brain, prompt)
            ok = got_tool == expected_tool
            if ok:
                hits += 1
            latencies.append(dt)
            if dt > 0 and tokens > 0:
                tps_list.append(tokens / dt)
            mark = "[green]✓[/green]" if ok else "[red]✗[/red]"
            console.print(f"  {mark} '{prompt}' -> {got_tool or '(none)'} (expected {expected_tool}, {dt:.2f}s)")

        acc = f"{hits}/{len(BENCHMARK_CASES)} ({(hits / len(BENCHMARK_CASES)) * 100:.0f}%)"
        avg_lat = f"{sum(latencies) / len(latencies):.2f}s"
        avg_tps = f"{sum(tps_list) / len(tps_list):.1f}" if tps_list else "n/a"
        table.add_row(model_name, acc, avg_lat, avg_tps)

    console.print()
    console.print(table)


if __name__ == "__main__":
    run_benchmark(all_models="--all" in sys.argv)
