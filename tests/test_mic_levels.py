"""
Live Microphone Volume & Sensitivity Visualizer
Run this to see your microphone levels in real time and test whispering.
"""

import sys
import time
import numpy as np
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sounddevice as sd

SAMPLE_RATE = 16000
BLOCK_SIZE = 1024

print("=" * 60)
print("  JARVIS Microphone Level & Whisper Sensitivity Monitor")
print("=" * 60)
print("[*] Speak normally, whisper, or stay silent to test sensitivity.")
print("[*] Press Ctrl+C anytime to exit.\n")


def callback(indata, frames, time_info, status):
    if status:
        print(f"Status: {status}", file=sys.stderr)
    rms = float(np.sqrt(np.mean(indata ** 2)))

    # Visual meter bar (0 to 50 characters)
    level = int(min(rms * 500, 50))
    bar = "█" * level + "░" * (50 - level)

    status_tag = "SILENT "
    if rms > 0.03:
        status_tag = "LOUD   "
    elif rms > 0.01:
        status_tag = "NORMAL "
    elif rms > 0.003:
        status_tag = "WHISPER"

    sys.stdout.write(f"\rLevel: [{bar}] RMS: {rms:.5f} | {status_tag}")
    sys.stdout.flush()


try:
    with sd.InputStream(samplerate=SAMPLE_RATE, blocksize=BLOCK_SIZE, channels=1, dtype="float32", callback=callback):
        while True:
            time.sleep(0.1)
except KeyboardInterrupt:
    print("\n\n[ Exited mic monitor ]")
