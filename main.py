#!/usr/bin/env python3
"""
Main entry point for EZAN - Local Autonomous AI Assistant.
"""

import sys
import time
import argparse
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from core.brain import AssistantBrain, is_simple_greeting_or_ack
from core.memory import JarvisMemory
from core.session_memory import SessionMemoryManager
from core.mouth import JarvisMouth
from core.ears import JarvisEars
from config import AUTO_RESTORE_SESSION, BOOKS_DIR

console = Console()


def parse_args():
    parser = argparse.ArgumentParser(description="EZAN - Local Autonomous AI Assistant")
    parser.add_argument("--mute", action="store_true", help="Run in text-only mode (disable TTS voice output)")
    parser.add_argument("--gui", action="store_true", help="Launch the EZAN Holographic Qt Quick HUD Application")
    parser.add_argument("--legacy-gui", action="store_true", help="Launch the legacy PyQt6 QWidgets HUD Application")
    parser.add_argument("--game", action="store_true", help="Launch CYBERPONG: Biruk vs. EZAN (Pygame)")
    parser.add_argument("--game-2048", "--2048", action="store_true", help="Launch J.A.R.V.I.S. 2048 Cyberpunk Tactical Solver in Chrome")
    parser.add_argument("--voice-in", action="store_true", help="Enable voice input via microphone (Push-to-Talk)")
    parser.add_argument("--continuous", action="store_true", help="Continuous hands-free listening with Voice Activity Detection (VAD)")
    parser.add_argument("--audio-file", type=str, default=None, help="Test by processing an existing audio file (.wav) instead of live microphone")
    parser.add_argument("--new-session", action="store_true", help="Start a fresh conversation session instead of restoring the last checkpoint")
    parser.add_argument("--session", type=str, default=None, help="Resume a specific saved session ID (or ID prefix)")
    parser.add_argument("--list-sessions", action="store_true", help="List saved conversation sessions and exit")
    return parser.parse_args()


def print_cli_help():
    table = Table(title="J.A.R.V.I.S. CLI Commands", border_style="cyan", header_style="bold cyan")
    table.add_column("Command", style="bold green", no_wrap=True)
    table.add_column("Description", style="white")
    for cmd, desc in (
        ("/sessions", "List saved conversation checkpoints"),
        ("/resume <id_prefix>", "Restore a specific saved session"),
        ("/new", "Archive/summarize current session and start fresh"),
        ("/memory", "List recent long-term episodic memories"),
        ("/remember <fact>", "Store a fact or preference in episodic memory"),
        ("/stats", "Show context token usage and session metrics"),
        ("/compact", "Manually compact & summarize older turns"),
        ("/model [local|hybrid|cloud]", "View or switch LLM routing mode / model"),
        ("/help", "Show this command reference"),
        ("exit / quit", "Save checkpoint and exit EZAN"),
    ):
        table.add_row(cmd, desc)
    console.print(table)


def handle_slash_command(
    raw_input: str,
    brain: AssistantBrain,
    session_memory: SessionMemoryManager,
) -> bool:
    """Handle interactive CLI slash commands. Returns True if handled."""
    if not raw_input.startswith("/"):
        return False

    parts = raw_input.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/help":
        print_cli_help()
        return True

    if cmd == "/sessions":
        sessions = session_memory.list_sessions(limit=15)
        if not sessions:
            console.print("\n[yellow]* No saved sessions yet.[/yellow]")
        else:
            table = Table(title="Saved Conversation Checkpoints", border_style="cyan", header_style="bold cyan")
            table.add_column("Session ID", style="dim")
            table.add_column("Title", style="white")
            table.add_column("Turns", justify="right", style="cyan")
            table.add_column("Tokens", justify="right", style="magenta")
            table.add_column("Updated", style="green")
            for s in sessions:
                sid = f"{s['session_id']} [bold green](active)[/bold green]" if s["session_id"] == brain.session_id else s["session_id"]
                ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
                table.add_row(sid, s["title"], str(s["turn_count"]), f"~{s['token_estimate']}", ts)
            console.print(table)
        return True

    if cmd == "/resume":
        if not arg:
            print("\n[-] Usage: /resume <session_id_or_prefix>")
            return True
        brain.finalize_session(record_summary=True)
        if brain.restore_session(arg):
            stats = brain.get_token_stats()
            print(
                f"\n[+] Restored session {brain.session_id}: \"{brain.session_title}\" "
                f"({stats['turns']} turns, ~{stats['tokens']}/{stats['limit']} tokens)"
            )
            recent = brain.get_display_messages()[-4:]
            for m in recent:
                label = "You" if m["role"] == "user" else ("Summary" if m["role"] == "summary" else "EZAN")
                snippet = m["content"].replace("\n", " ")[:140]
                print(f"    [{label}] {snippet}")
        else:
            print(f"\n[-] Session matching '{arg}' not found.")
        return True

    if cmd == "/new":
        new_id = brain.new_session()
        print(f"\n[+] Started fresh session: {new_id}")
        return True

    if cmd in ("/memory", "/episodes"):
        episodes = session_memory.list_episodes(limit=15)
        if not episodes:
            console.print("\n[yellow]* No episodic memories stored yet.[/yellow]")
        else:
            table = Table(title="Long-Term Episodic Memories", border_style="cyan", header_style="bold cyan")
            table.add_column("Kind", style="bold magenta", no_wrap=True)
            table.add_column("Memory", style="white")
            table.add_column("Saved", style="green", no_wrap=True)
            for ep in episodes:
                ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(ep["created_at"]))
                table.add_row(str(ep["kind"]), str(ep["content"]), ts)
            console.print(table)
        return True

    if cmd == "/remember":
        if not arg:
            print("\n[-] Usage: /remember <fact or preference>")
            return True
        ep_id = session_memory.record_episode(content=arg, kind="fact", session_id=brain.session_id, importance=1.2)
        print(f"\n[+] Stored episodic memory ({ep_id}): {arg}")
        return True

    if cmd == "/stats":
        s = brain.get_token_stats()
        color = "green" if s["percent"] < 60 else ("yellow" if s["percent"] < 85 else "red")
        console.print(
            Panel.fit(
                f"[bold cyan]Session:[/bold cyan] {s['session_id']} (\"{s['session_title']}\")\n"
                f"[bold cyan]Turns / Messages:[/bold cyan] {s['turns']} / {s['messages_count']}\n"
                f"[bold cyan]Token Budget:[/bold cyan] [{color}]~{s['tokens']}/{s['limit']} ({s['percent']}%)[/{color}]\n"
                f"[bold cyan]Compactions:[/bold cyan] {s['compaction_count']}",
                title="Context & Session Telemetry",
                border_style="cyan",
            )
        )
        return True

    if cmd == "/compact":
        summary = brain.compact_context(force=True, use_llm_summary=True)
        s = brain.get_token_stats()
        if summary:
            print(f"\n[+] Context compacted to ~{s['tokens']}/{s['limit']} tokens.\n    Summary: {summary}")
        else:
            print(f"\n[*] Nothing to compact right now (~{s['tokens']}/{s['limit']} tokens).")
        return True

    if cmd == "/model":
        if arg:
            tokens = arg.split(maxsplit=1)
            sub = tokens[0].lower()
            rest = tokens[1].strip() if len(tokens) > 1 else ""
            try:
                if sub in ("local", "hybrid", "cloud"):
                    st = brain.router.configure(mode=sub)
                    console.print(f"\n[green][+] Routing mode set to [bold]{st['mode'].upper()}[/bold][/green]")
                elif sub == "use" and rest:
                    brain.set_local_model(rest)
                    console.print(f"\n[green][+] Active local model set to [bold]{brain.model}[/bold][/green]")
                elif sub == "cloud-provider" and rest:
                    st = brain.router.configure(cloud_provider=rest)
                    console.print(f"\n[green][+] Preferred cloud provider: [bold]{st['cloudProvider']}[/bold][/green]")
                elif sub == "cloud-model" and rest:
                    st = brain.router.configure(cloud_model=rest)
                    console.print(f"\n[green][+] Cloud model updated (gemini={st['providers']['gemini']['model']}, openai_compat={st['providers']['openai_compat']['model']})[/green]")
                else:
                    print("\n[-] Usage: /model [local|hybrid|cloud | use <ollama_model> | cloud-provider <auto|gemini|openai> | cloud-model <name>]")
                    return True
            except ValueError as exc:
                console.print(f"\n[red][-] {exc}[/red]")
                return True

        st = brain.get_model_status(list_local_models=True)
        table = Table(title="Multi-Model Brain Status", border_style="cyan", header_style="bold cyan")
        table.add_column("Setting", style="bold cyan", no_wrap=True)
        table.add_column("Value", style="white")
        table.add_row("Routing Mode", f"[bold green]{st['mode'].upper()}[/bold green] (prefixes: @cloud / @local)")
        table.add_row("Local Model (Ollama)", st["localModel"])
        gem = st["providers"]["gemini"]
        oai = st["providers"]["openai_compat"]
        table.add_row("Gemini Cloud", f"{'[green]READY[/green]' if gem['configured'] else '[dim]NO KEY[/dim]'} · {gem['model']}")
        table.add_row("OpenAI-Compat Cloud", f"{'[green]READY[/green]' if oai['configured'] else '[dim]NO KEY[/dim]'} · {oai['model']} ({oai['host'] or 'unset'})")
        table.add_row("Last Route", f"{st['lastProvider']} / {st['lastModel']} ({st['lastRouteReason']})")
        console.print(table)
        return True

    print(f"\n[-] Unknown command '{cmd}'. Type /help for options.")
    return True


def main():
    args = parse_args()

    # List saved sessions and exit if requested
    if args.list_sessions:
        sm = SessionMemoryManager()
        sessions = sm.list_sessions(limit=25)
        if not sessions:
            print("No saved conversation sessions found.")
        else:
            print("Saved EZAN Conversation Checkpoints:")
            for s in sessions:
                ts = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["updated_at"]))
                print(
                    f"  {s['session_id']} | \"{s['title']}\" | "
                    f"{s['turn_count']} turns | ~{s['token_estimate']} tok | {ts}"
                )
        return

    # Launch Holographic Qt Quick HUD GUI if requested
    if args.gui:
        print("[+] Launching EZAN Holographic Qt Quick HUD (PyQt6)...")
        from gui.qml_app import run_qml_app
        run_qml_app()
        return

    if args.legacy_gui:
        print("[+] Launching EZAN Legacy Desktop HUD (PyQt6 Widgets)...")
        from gui.app import run_app
        run_app()
        return

    # Launch CyberPong Game if requested
    if args.game:
        print("[+] Launching CYBERPONG: Biruk vs. EZAN...")
        from games.cyber_pong import launch_game
        launch_game()
        return

    # Launch 2048 Tactical Solver if requested
    if args.game_2048:
        print("[+] Launching J.A.R.V.I.S. 2048 Cyberpunk Tactical Solver...")
        from games.game_2048 import launch_game
        launch_game()
        return

    console.print(
        Panel.fit(
            "[bold cyan]J.A.R.V.I.S.[/bold cyan] — Local Autonomous AI Assistant\n"
            "[dim]Arch Linux · RTX 4070 CUDA · Type /help for commands[/dim]",
            border_style="cyan",
        )
    )

    # Initialize modules
    memory = JarvisMemory()
    session_memory = SessionMemoryManager()
    should_restore = (not args.new_session) and (AUTO_RESTORE_SESSION or args.session is not None)
    brain = AssistantBrain(
        enable_tools=True,
        session_memory=session_memory,
        session_id=args.session,
        persist_session=not bool(args.audio_file),
        auto_restore=should_restore and not bool(args.audio_file),
    )
    mouth = None if args.mute else JarvisMouth()
    ears = JarvisEars() if (args.voice_in or args.continuous or args.audio_file) else None

    # Status summary
    if mouth and mouth.voice:
        print("[+] Voice Output (The Mouth) : ACTIVE (Piper TTS)")
    else:
        print("[*] Voice Output (The Mouth) : MUTED")

    if ears and ears.model:
        if args.audio_file:
            mode = f"AUDIO FILE ({args.audio_file})"
        else:
            mode = "CONTINUOUS VAD" if args.continuous else "PUSH-TO-TALK"
        print(f"[+] Voice Input  (The Ears)  : ACTIVE ({mode})")
    else:
        print("[*] Voice Input  (The Ears)  : KEYBOARD / TEXT-ONLY (Run with --voice-in to enable microphone)")

    if not args.audio_file:
        stats = brain.get_token_stats()
        if brain.was_restored:
            print(
                f"[+] Session Restored         : {brain.session_id} (\"{brain.session_title}\")\n"
                f"    History & Budget         : {stats['turns']} turns · ~{stats['tokens']}/{stats['limit']} tokens ({stats['percent']}%)"
            )
            recent_preview = brain.get_display_messages()[-2:]
            for m in recent_preview:
                role_lbl = "You" if m["role"] == "user" else ("Summary" if m["role"] == "summary" else "EZAN")
                snippet = m["content"].replace("\n", " ")[:110]
                print(f"    └─ [{role_lbl}] {snippet}")
        else:
            print(f"[+] New Session Checkpointed : {brain.session_id}")

    # If testing a single audio file
    if args.audio_file:
        audio_path = Path(args.audio_file)
        if not audio_path.exists():
            print(f"[-] Error: Audio file not found at {audio_path}")
            sys.exit(1)

        print(f"\n[*] Processing audio file: {audio_path}...")
        user_input = ears.transcribe_file(str(audio_path))
        print(f"\nYou (Audio File) > {user_input}\n")
        if not user_input:
            print("[-] No speech detected in audio file.")
            sys.exit(0)

        # Retrieve & answer
        context_chunks = memory.query(user_input)
        episodes = session_memory.recall_episodes(user_input)
        prompt = brain.build_prompt_with_context(user_input, context_chunks, episodic_memories=episodes)
        print("AI > ", end="", flush=True)

        def on_tool(fn_name, tool_args):
            print(f"\n[*] ⚡ Executing tool: {fn_name}({tool_args})", flush=True)
            print("AI > ", end="", flush=True)

        token_stream = brain.stream_response(prompt, on_tool_call=on_tool, user_display_text=user_input)
        if mouth and mouth.voice:
            for token in mouth.speak_stream(token_stream):
                print(token, end="", flush=True)
            mouth.wait_until_done()
        else:
            for token in token_stream:
                print(token, end="", flush=True)
        print("\n\n[ Finished audio file test ]")
        sys.exit(0)

    # Check for unindexed books in data/books/
    book_files = list(BOOKS_DIR.glob("*.pdf")) + list(BOOKS_DIR.glob("*.txt"))
    if book_files:
        print(f"\n[+] Found {len(book_files)} document(s) in {BOOKS_DIR}:")
        for f in book_files:
            print(f"    - {f.name}")
        ans = input("\nWould you like to index any new documents into memory? (y/N): ").strip().lower()
        if ans == "y":
            for f in book_files:
                memory.ingest_book(f)

    print("\n[ Ready. Type '/help' for session commands, or 'exit' / 'quit' to stop ]\n")

    while True:
        try:
            user_input = ""

            if args.continuous and ears:
                user_input = ears.listen_continuous()
                if not user_input:
                    continue
                print(f"\nYou (Voice) > {user_input}")

            elif args.voice_in and ears:
                user_input = ears.record_push_to_talk()
                if not user_input:
                    # Fallback to text prompt if no voice captured
                    user_input = input("You > ").strip()
                else:
                    print(f"You (Voice) > {user_input}")

            else:
                user_input = input("\nYou > ").strip()

            if not user_input:
                continue

            if user_input.lower() in ("exit", "quit"):
                brain.finalize_session(record_summary=True)
                if mouth:
                    mouth.speak("Goodbye, sir.", block=True)
                print("Goodbye!")
                break

            if handle_slash_command(user_input, brain, session_memory):
                continue

            # 1. Retrieve knowledge from RAG & episodic memory (skip noise on pure greetings)
            context_chunks = []
            episodes = []
            if not is_simple_greeting_or_ack(user_input):
                context_chunks = memory.query(user_input)
                if context_chunks:
                    console.print(f"[dim cyan]* Retrieved {len(context_chunks)} knowledge section(s).[/dim cyan]")

                episodes = session_memory.recall_episodes(user_input)
                if episodes:
                    console.print(f"[dim cyan]* Recalled {len(episodes)} episodic memory(ies).[/dim cyan]")

            # 2. Build augmented prompt
            prompt = brain.build_prompt_with_context(user_input, context_chunks, episodic_memories=episodes)

            # 3. Stream reply (simultaneously display text, run tools, & speak audio)
            console.print("\n[bold cyan]EZAN >[/bold cyan] ", end="")

            def on_tool(fn_name, tool_args):
                console.print(f"\n[dim yellow]  ⚡ {fn_name}({tool_args})[/dim yellow]")
                console.print("[bold cyan]EZAN >[/bold cyan] ", end="")

            token_stream = brain.stream_response(prompt, on_tool_call=on_tool, user_display_text=user_input)
            if mouth and mouth.voice:
                for token in mouth.speak_stream(token_stream):
                    print(token, end="", flush=True)
                mouth.wait_until_done()
            else:
                for token in token_stream:
                    print(token, end="", flush=True)
            print()

        except KeyboardInterrupt:
            brain.finalize_session(record_summary=True)
            if mouth:
                mouth.stop()
            print("\nSession checkpointed. Exiting.")
            sys.exit(0)


if __name__ == "__main__":
    main()
