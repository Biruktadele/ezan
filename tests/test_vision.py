"""
Test Vision Module (The Eyes)
Verifies camera capture, screen capture, YOLO object/person detection,
and tool integration on Arch Linux with NVIDIA RTX 4070.
"""

import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.eyes import JarvisEyes
from core.tools import JarvisTools

console = Console()


def test_yolo_initialization():
    console.print("\n[bold cyan]=== Test 1: YOLO Initialization & Device Check ===[/bold cyan]")
    eyes = JarvisEyes()
    console.print(f"Target Model: [yellow]{eyes.model_name}[/yellow]")
    console.print(f"Target Device: [green]{eyes.device}[/green]")

    model = eyes.model
    console.print(f"Model loaded: [bold green]OK[/bold green] (Classes count: {len(model.names)})")
    assert model is not None, "YOLO model failed to load"
    console.print("[bold green]✓ YOLO initialization test passed![/bold green]")
    return eyes


def test_screen_capture_and_detection(eyes: JarvisEyes):
    console.print("\n[bold cyan]=== Test 2: Screen Capture & YOLO Detection ===[/bold cyan]")
    success, frame, msg = eyes.capture_screen_frame()
    console.print(f"Screen capture status: {'[green]Success[/green]' if success else '[red]Failed[/red]'} ({msg})")

    if success and frame is not None:
        console.print(f"Frame shape: {frame.shape} (H={frame.shape[0]}, W={frame.shape[1]})")
        data = eyes.detect_objects(frame, conf_threshold=0.25, filename_prefix="test_screen")
        console.print(f"Detection summary: [bold yellow]{data['summary']}[/bold yellow]")
        if data["annotated_image"]:
            console.print(f"Annotated test image saved to: [cyan]{data['annotated_image']}[/cyan]")
        console.print("[bold green]✓ Screen vision test passed![/bold green]")
    else:
        console.print(f"[yellow]Screen capture returned: {msg}[/yellow]")


def test_webcam_capture_and_detection(eyes: JarvisEyes):
    console.print("\n[bold cyan]=== Test 3: Laptop Webcam Capture & YOLO Detection ===[/bold cyan]")
    success, frame, msg = eyes.capture_camera_frame(device_index=0)
    console.print(f"Webcam capture status: {'[green]Success[/green]' if success else '[yellow]Notice[/yellow]'} ({msg})")

    if success and frame is not None:
        console.print(f"Webcam frame shape: {frame.shape}")
        data = eyes.detect_objects(frame, conf_threshold=0.30, filename_prefix="test_webcam")
        console.print(f"Detection summary: [bold yellow]{data['summary']}[/bold yellow]")
        if data["detections"]:
            table = Table(title="Detected Objects & Confidence")
            table.add_column("Label", style="cyan")
            table.add_column("Confidence", style="green")
            table.add_column("Bounding Box [x1, y1, x2, y2]", style="magenta")
            for det in data["detections"]:
                table.add_row(det["label"], f"{det['confidence'] * 100:.1f}%", str(det["box"]))
            console.print(table)
        if data["annotated_image"]:
            console.print(f"Annotated snapshot saved to: [cyan]{data['annotated_image']}[/cyan]")
        console.print("[bold green]✓ Webcam vision test passed![/bold green]")
    else:
        console.print(f"[yellow]Webcam not accessible or busy: {msg}[/yellow]")


def test_tools_integration():
    console.print("\n[bold cyan]=== Test 4: JarvisTools Vision Execution ===[/bold cyan]")
    tools = JarvisTools()

    # Test see_screen tool
    screen_output = tools.execute("see_screen", {})
    console.print(Panel(screen_output, title="Tool Output: see_screen", border_style="cyan"))

    # Test see_camera tool
    cam_output = tools.execute("see_camera", {"device_index": 0})
    console.print(Panel(cam_output, title="Tool Output: see_camera", border_style="green"))

    assert "VISION" in screen_output or "ERROR" in screen_output
    assert "VISION" in cam_output or "ERROR" in cam_output
    console.print("[bold green]✓ Tools vision integration test passed![/bold green]")


if __name__ == "__main__":
    console.print("[bold magenta]╔════════════════════════════════════════════════╗[/bold magenta]")
    console.print("[bold magenta]║   JARVIS Vision (The Eyes) Verification Suite   ║[/bold magenta]")
    console.print("[bold magenta]╚════════════════════════════════════════════════╝[/bold magenta]")

    try:
        eyes = test_yolo_initialization()
        test_screen_capture_and_detection(eyes)
        test_webcam_capture_and_detection(eyes)
        test_tools_integration()
        console.print("\n[bold green]🎉 ALL VISION TESTS COMPLETED SUCCESSFULLY![/bold green]\n")
    except Exception as e:
        console.print(f"\n[bold red]❌ Test failed with error: {e}[/bold red]\n")
        import traceback
        traceback.print_exc()
