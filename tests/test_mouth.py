"""
Test Mouth (TTS) Module
"""

import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.mouth import JarvisMouth, clean_text_for_tts


def test_text_cleaning():
    raw = "**Hello world!** Visit [website](https://example.com) and check `python main.py` # Important"
    cleaned = clean_text_for_tts(raw)
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "https://" not in cleaned
    assert "website" in cleaned
    print("[PASS] Text cleaner strips markdown properly:", cleaned)


def test_mouth_playback():
    print("[*] Initializing JarvisMouth...")
    mouth = JarvisMouth()
    assert mouth.voice is not None, "PiperVoice failed to load!"
    print("[PASS] Piper voice loaded successfully.")

    print("[*] Testing speech synthesis: 'Hello Biruk, I am Jarvis. Systems are fully operational.'")
    mouth.speak("Hello Biruk, I am Jarvis. Systems are fully operational.", block=True)
    print("[PASS] Synchronous speech completed.")


def test_streaming_speech():
    mouth = JarvisMouth()
    print("[*] Testing token stream pipelining...")

    sample_tokens = [
        "First ", "sentence ", "is ", "streaming. ",
        "And ", "here ", "comes ", "the ", "second ", "sentence! ",
        "Finally, ", "ready ", "for ", "action."
    ]

    def mock_generator():
        for t in sample_tokens:
            time.sleep(0.05)  # Simulate LLM token generation latency
            yield t

    output_tokens = []
    for token in mouth.speak_stream(mock_generator()):
        print(token, end="", flush=True)
        output_tokens.append(token)
    print()

    mouth.wait_until_done()
    assert "".join(output_tokens) == "".join(sample_tokens)
    print("[PASS] Streaming speech pipelining completed successfully.")


if __name__ == "__main__":
    test_text_cleaning()
    test_mouth_playback()
    test_streaming_speech()
    print("\n[ALL TESTS PASSED]")
