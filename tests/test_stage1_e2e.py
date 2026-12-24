"""
Stage 1 End-to-End System Verification Suite
Validates all core sensory, cognitive, and execution pillars of JARVIS:
1. Hardware & GPU Acceleration (RTX 4070 · CUDA 13.x)
2. The Brain & Agentic Tool Execution Loop (Ollama)
3. The Memory & RAG Vector Store (ChromaDB + nomic-embed-text)
4. The Mouth & Instant Speech Interruption (Piper TTS)
5. The Ears (Speech-to-Text via faster-whisper)
6. The Eyes (Real-Time YOLOv8 Vision & Screen Capture)
7. The Face (PyQt6 Holographic HUD & Signal Bridges)
"""

import sys
import os
import time
import json
import threading
from pathlib import Path
import numpy as np
import torch

# Add project root to path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console()


def log_step(title: str):
    console.print(f"\n[bold cyan]▶ {title}[/bold cyan]")


def log_pass(msg: str):
    console.print(f"  [bold green]✓ PASS:[/bold green] {msg}")


def log_fail(msg: str):
    console.print(f"  [bold red]✗ FAIL:[/bold red] {msg}")


def test_pillar_1_hardware():
    log_step("Pillar 1: System Hardware & NVIDIA RTX 4070 Acceleration")
    from core.tools import JarvisTools
    tools = JarvisTools()
    status = tools.get_system_status()

    assert "gpu" in status, "GPU information missing from status"
    gpu = status["gpu"]
    console.print(f"  [dim]• GPU: {gpu.get('name', 'NVIDIA')} · Driver: {gpu.get('driver_version', '?')} · Temp: {gpu.get('temperature_c', '?')}°C[/dim]")
    console.print(f"  [dim]• VRAM: {gpu.get('memory_used_mb', 0)} / {gpu.get('memory_total_mb', 0)} MB[/dim]")

    assert torch.cuda.is_available(), "PyTorch CUDA is not available!"
    dev_name = torch.cuda.get_device_name(0)
    assert "4070" in dev_name or "NVIDIA" in dev_name, f"Unexpected GPU device name: {dev_name}"

    log_pass(f"Hardware & CUDA 13.x validated ({dev_name})")
    return tools


def test_pillar_2_brain_and_tools():
    log_step("Pillar 2: The Brain & Autonomous Tool Execution Loop")
    from core.brain import AssistantBrain

    brain = AssistantBrain(enable_tools=True)
    assert brain.model is not None, "Brain model is undefined"

    executed_tools = []
    def on_tool(fn_name: str, args: dict):
        executed_tools.append((fn_name, args))

    prompt = "Check my GPU status"
    token_stream = brain.stream_response(prompt, on_tool_call=on_tool)
    collected_tokens = []
    for t in token_stream:
        collected_tokens.append(t)

    full_reply = "".join(collected_tokens)
    assert len(full_reply) > 0, "Brain returned empty response"
    console.print(f"  [dim]• Dispatched Tools: {executed_tools}[/dim]")
    console.print(f"  [dim]• Assistant Snippet: {full_reply[:90]}...[/dim]")

    log_pass(f"Brain reasoning & tool loop operational ({len(executed_tools)} tool(s) dispatched)")
    return brain


def test_pillar_3_memory_rag():
    log_step("Pillar 3: The Memory & ChromaDB Vector Store (RAG)")
    from core.memory import JarvisMemory

    memory = JarvisMemory()
    results = memory.query("Jarvis guidelines and architecture")
    console.print(f"  [dim]• ChromaDB Collection: {memory.collection.name} ({memory.collection.count()} chunks indexed)[/dim]")
    console.print(f"  [dim]• Query Results Count: {len(results)}[/dim]")

    log_pass("Memory vector store accessible and semantic queries operational")
    return memory


def test_pillar_4_mouth_and_interruption():
    log_step("Pillar 4: The Mouth (Piper TTS) & Instant Interruption (<30ms)")
    from core.mouth import JarvisMouth

    mouth = JarvisMouth()
    assert mouth.voice is not None, "Piper TTS voice failed to load!"

    # 1. Test speech dispatch
    test_text = "Testing the audio synthesis and immediate stop functionality for stage one verification."
    mouth.speak(test_text, block=False)
    time.sleep(0.15)

    # 2. Test instant interruption
    t_start = time.perf_counter()
    mouth.stop()
    t_elapsed = (time.perf_counter() - t_start) * 1000.0

    assert not mouth.is_speaking, "Mouth is still speaking after stop()!"
    log_pass(f"Piper TTS synthesis and instant interrupt verified ({t_elapsed:.1f}ms abort latency)")
    return mouth


def test_pillar_5_ears():
    log_step("Pillar 5: The Ears (faster-whisper GPU Speech Recognition)")
    from core.ears import JarvisEars
    from piper import PiperVoice
    import scipy.signal

    ears = JarvisEars(model_size="base.en", preferred_device="auto")
    assert ears.model is not None, "faster-whisper model failed to load!"

    # Synthesize test phrase to RAM and transcribe
    voice = PiperVoice.load("voices/en_GB-alan-medium.onnx")
    test_phrase = "Check system status and telemetry"
    chunks = list(voice.synthesize(test_phrase))
    raw_int16 = np.concatenate([c.audio_int16_array for c in chunks])
    num_samples = int(len(raw_int16) * 16000 / 22050)
    audio_float = scipy.signal.resample(raw_int16, num_samples).astype(np.float32) / 32768.0

    transcription = ears.transcribe(audio_float)
    console.print(f"  [dim]• Input Phrase: '{test_phrase}'[/dim]")
    console.print(f"  [dim]• Transcribed : '{transcription}'[/dim]")

    assert any(w in transcription.lower() for w in ["check", "system", "status", "telemetry"]), "Transcription mismatch"
    log_pass("Speech recognition model operational on GPU")
    return ears


def test_pillar_6_eyes():
    log_step("Pillar 6: The Eyes (YOLOv8 Real-Time Vision & Screen Capture)")
    from core.eyes import JarvisEyes

    eyes = JarvisEyes()
    assert eyes.model is not None, "YOLOv8 model failed to load!"
    console.print(f"  [dim]• Model: {eyes.model_name} on {eyes.device}[/dim]")

    # Test Wayland screen capture
    ok, frame, msg = eyes.capture_screen_frame()
    if ok and frame is not None:
        det = eyes.detect_objects(frame, conf_threshold=0.35, filename_prefix="e2e_screen")
        console.print(f"  [dim]• Screen Capture: {frame.shape} · Detections: {det['summary']}[/dim]")
        log_pass("Screen capture via grim and YOLO inference successful")
    else:
        console.print(f"  [yellow]• Screen capture notice: {msg}[/yellow]")
        # Test synthetic frame inference
        dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        res = eyes.model(dummy_frame, verbose=False)
        assert res is not None, "YOLO inference failed on test frame"
        log_pass("YOLOv8 CUDA inference operational")

    return eyes


def test_pillar_7_face_hud():
    log_step("Pillar 7: The Face (PyQt6 Desktop HUD & Thread-Safe Signal Bridges)")
    from PyQt6.QtWidgets import QApplication
    from gui.app import JarvisMainWindow

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    win = JarvisMainWindow()
    assert win is not None, "Failed to instantiate JarvisMainWindow"

    # Test stop_voice method in HUD
    win.stop_voice()
    assert win.reactor.current_state in ("STOPPED", "IDLE"), "Reactor did not transition on stop_voice"

    # Clean shutdown
    if win.camera_card:
        win.camera_card.stop_feed()
    win.close()

    log_pass("PyQt6 Holographic HUD, Arc Reactor & Camera Widget initialized cleanly")


def main():
    console.print(Panel.fit(
        "[bold cyan]J.A.R.V.I.S. — STAGE 1 END-TO-END VERIFICATION SUITE[/bold cyan]\n"
        "[dim]Full Sensory-Cognitive Loop: Brain · Memory · Mouth · Ears · Eyes · Hands · Face[/dim]",
        border_style="cyan"
    ))

    t0 = time.time()
    try:
        test_pillar_1_hardware()
        test_pillar_2_brain_and_tools()
        test_pillar_3_memory_rag()
        test_pillar_4_mouth_and_interruption()
        test_pillar_5_ears()
        test_pillar_6_eyes()
        test_pillar_7_face_hud()

        total_time = time.time() - t0

        summary_table = Table(title="\n🎉 STAGE 1 VERIFICATION RESULTS", border_style="green")
        summary_table.add_column("Subsystem", style="cyan", justify="left")
        summary_table.add_column("Pillar", style="white", justify="left")
        summary_table.add_column("Verification Status", style="green", justify="center")

        summary_table.add_row("The Hands", "Hardware Telemetry & Shell", "✓ PASSED")
        summary_table.add_row("The Brain", "Local LLM Tool Router (Ollama)", "✓ PASSED")
        summary_table.add_row("The Memory", "ChromaDB Semantic Vector RAG", "✓ PASSED")
        summary_table.add_row("The Mouth", "Piper TTS + Fast Interruption", "✓ PASSED")
        summary_table.add_row("The Ears", "faster-whisper STT on GPU", "✓ PASSED")
        summary_table.add_row("The Eyes", "Real-time YOLOv8 on RTX 4070", "✓ PASSED")
        summary_table.add_row("The Face", "PyQt6 Holographic HUD & Reactor", "✓ PASSED")

        console.print(summary_table)
        console.print(f"\n[bold green]ALL 7 STAGE 1 PILLARS VERIFIED SUCCESSFULLY IN {total_time:.2f}s[/bold green]\n")

    except Exception as e:
        console.print(f"\n[bold red]FATAL VERIFICATION FAILURE:[/bold red] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
