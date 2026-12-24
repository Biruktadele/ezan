"""
Test Suite for Jarvis Tools (The Hands)
"""

import sys
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.tools import JarvisTools
from core.brain import AssistantBrain


def test_system_status():
    print("[*] Testing get_system_status()...")
    tools = JarvisTools()
    status = tools.get_system_status()
    assert "gpu" in status or "gpu_error" in status
    assert "disk" in status
    if "gpu" in status:
        gpu = status["gpu"]
        print(f"  [+] GPU Detected: {gpu['model']}")
        print(f"  [+] VRAM Total: {gpu['memory_total_mb']} MB, Free: {gpu['memory_free_mb']} MB")
        print(f"  [+] GPU Temp: {gpu['temperature_c']} C")
    print(f"  [+] Disk: {status['disk']['free_gb']} GB free of {status['disk']['total_gb']} GB")
    print("[PASS] System inspection verified.")


def test_command_execution():
    print("[*] Testing run_terminal_command()...")
    tools = JarvisTools()

    # Normal command
    out = tools.run_terminal_command("echo 'JARVIS_AUTONOMOUS_TEST'")
    assert "JARVIS_AUTONOMOUS_TEST" in out
    print("  [+] Echo command executed successfully.")

    # Safety blacklist check
    blocked = tools.run_terminal_command("rm -rf /")
    assert "[SAFETY ERROR]" in blocked
    print("  [+] Dangerous command blocked successfully.")
    print("[PASS] Command runner verified.")


def test_file_operations():
    print("[*] Testing file operations...")
    tools = JarvisTools()
    test_path = "tests/temp_test_artifact.txt"

    # Write file
    res = tools.write_file(test_path, "Hello from autonomous Jarvis tool test!")
    assert "[SUCCESS]" in res

    # Read file
    content = tools.read_file(test_path)
    assert "Hello from autonomous Jarvis tool test!" in content

    # Clean up test file
    Path(test_path).unlink(missing_ok=True)
    print("[PASS] File read/write operations verified.")


def test_brain_tool_calling_loop():
    print("[*] Testing AssistantBrain agentic tool loop...")
    brain = AssistantBrain(enable_tools=True)

    tools_triggered = []

    def on_tool(name, args):
        tools_triggered.append(name)
        print(f"  [+] Agent triggered tool: {name}({args})")

    tokens = list(brain.stream_response("What is my GPU temperature right now?", on_tool_call=on_tool))
    full_reply = "".join(tokens)
    print("  [+] Model synthesized reply:\n", full_reply.strip())

    assert "get_system_status" in tools_triggered, f"Expected get_system_status, got: {tools_triggered}"
    assert len(full_reply) > 10
    print("[PASS] Agentic tool calling loop passed.")


if __name__ == "__main__":
    test_system_status()
    test_command_execution()
    test_file_operations()
    test_brain_tool_calling_loop()
    print("\n[ALL TOOL TESTS PASSED]")
