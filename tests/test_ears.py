"""
Test Suite for Jarvis Ears (Speech-to-Text)
"""

import sys
import numpy as np
import scipy.signal
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.ears import JarvisEars
from piper import PiperVoice


def test_ears_initialization():
    print("[*] Initializing JarvisEars...")
    ears = JarvisEars(model_size="base.en", preferred_device="auto")
    assert ears.model is not None, "Failed to load faster-whisper model!"
    print("[PASS] JarvisEars initialized successfully.")
    return ears


def test_synthetic_transcription(ears):
    print("[*] Testing speech transcription accuracy with Piper synthesized phrase...")
    voice = PiperVoice.load("voices/en_GB-alan-medium.onnx")

    test_phrase = "Hello Jarvis, check systems status."
    chunks = list(voice.synthesize(test_phrase))
    raw_int16 = np.concatenate([c.audio_int16_array for c in chunks])

    # Resample 22050Hz -> 16000Hz float32 for Whisper
    num_samples = int(len(raw_int16) * 16000 / 22050)
    audio_float = scipy.signal.resample(raw_int16, num_samples).astype(np.float32) / 32768.0

    result = ears.transcribe(audio_float)
    print(f"  [+] Expected : {test_phrase}")
    print(f"  [+] Result   : {result}")

    assert "hello" in result.lower() or "jarvis" in result.lower() or "system" in result.lower()
    print("[PASS] Synthetic speech transcribed accurately.")


def test_short_audio_filtering(ears):
    print("[*] Testing short noise rejection...")
    short_silence = np.zeros(int(ears.sample_rate * 0.1), dtype=np.float32)
    res = ears.transcribe(short_silence)
    assert res == "", f"Expected empty result on noise, got: '{res}'"
    print("[PASS] Noise filtering verified.")


if __name__ == "__main__":
    ears = test_ears_initialization()
    test_synthetic_transcription(ears)
    test_short_audio_filtering(ears)
    print("\n[ALL EARS TESTS PASSED]")
