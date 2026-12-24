"""
Mouth Module
Text-to-Speech (TTS) for JARVIS voice output.
Uses Piper TTS with low-latency in-memory streaming and sentence pipelining.
"""

import os
import re
import time
import queue
import threading
from pathlib import Path
from typing import Generator, Optional, Iterable
import numpy as np

try:
    import sounddevice as sd
except ImportError:
    sd = None

from config import VOICE_MODEL_PATH


def clean_text_for_tts(text: str) -> str:
    """Strip markdown, control tags, code blocks, URLs, and formatting symbols for natural voice reading."""
    # Remove hidden avatar control tags like [[emotion:happy, gesture:Hello_Wave]]
    text = re.sub(r"\[\[[^\]]*\]\]", "", text)
    # Remove fenced code blocks entirely (do not read raw code or language labels aloud)
    text = re.sub(r"```[\s\S]*?```", "", text)
    # Remove inline backticks while keeping the inner word
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # Convert markdown links [Label](URL) -> Label
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Remove standalone URLs
    text = re.sub(r"https?://\S+", "", text)
    # Remove markdown table separator rows (e.g. |---|---|) and pipe characters
    text = re.sub(r"^\s*\|?[\s:-]+\|[\s|:-]*$", "", text, flags=re.MULTILINE)
    text = text.replace("|", ", ")
    # Remove markdown headings, blockquotes, bullets, bold/italics, and decorative symbols
    text = re.sub(r"[*_#~>•]", "", text)
    # Remove brackets, braces, parentheses, and quotes so TTS never reads symbol names
    text = re.sub(r"[\[\]{}()\"'<>]", "", text)
    # Collapse repeated punctuation and normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


class JarvisMouth:
    def __init__(self, voice_model_path: Path = VOICE_MODEL_PATH):
        self.voice_model_path = Path(voice_model_path)
        self.voice = None
        self.sample_rate = 22050
        self._speech_queue = queue.Queue()
        self._stop_event = threading.Event()
        self._interrupted = threading.Event()
        self._is_speaking = False
        self._worker_thread = None

        self._init_piper()
        self._start_worker()

    @property
    def is_speaking(self) -> bool:
        """Check if audio is actively playing or queued."""
        return self._is_speaking or not self._speech_queue.empty()

    def reset_interrupt(self):
        """Reset interrupted flag to allow new speech."""
        self._interrupted.clear()

    def _init_piper(self):
        """Initialize Piper TTS engine if model files exist."""
        if self.voice_model_path.exists():
            try:
                from piper import PiperVoice
                self.voice = PiperVoice.load(str(self.voice_model_path))
                if hasattr(self.voice, "config") and hasattr(self.voice.config, "sample_rate"):
                    self.sample_rate = self.voice.config.sample_rate
                print(f"[+] Loaded Piper voice model: {self.voice_model_path.name}")
            except Exception as e:
                print(f"[-] Could not load Piper TTS: {e}")
                self.voice = None
        else:
            print(f"[!] Voice model not found at {self.voice_model_path}. Running in text-only mode.")

    def _start_worker(self):
        """Start background audio playback worker thread."""
        self._worker_thread = threading.Thread(target=self._audio_worker, daemon=True)
        self._worker_thread.start()

    def _audio_worker(self):
        """Worker loop that synthesizes and plays queued sentences sequentially."""
        while not self._stop_event.is_set():
            try:
                item = self._speech_queue.get(timeout=0.08)
            except queue.Empty:
                continue

            if item is None:  # Sentinel to exit or flush
                self._speech_queue.task_done()
                continue

            sentence = item
            if not self._interrupted.is_set():
                self._play_sentence(sentence)
            self._speech_queue.task_done()

    def _play_sentence(self, text: str):
        """Synthesize and play an individual sentence directly from memory."""
        if self._interrupted.is_set() or self._stop_event.is_set():
            return
        cleaned = clean_text_for_tts(text)
        if not cleaned or not self.voice or sd is None:
            return

        try:
            self._is_speaking = True
            for chunk in self.voice.synthesize(cleaned):
                if self._stop_event.is_set() or self._interrupted.is_set():
                    break
                audio_data = chunk.audio_int16_array
                rate = getattr(chunk, "sample_rate", self.sample_rate)
                sd.play(audio_data, rate)
                # Short polling sleep so stop() interrupts playback immediately (<20ms)
                while sd.get_stream() and sd.get_stream().active:
                    if self._interrupted.is_set() or self._stop_event.is_set():
                        sd.stop()
                        break
                    time.sleep(0.015)
        except Exception as e:
            print(f"[-] TTS playback error: {e}")
        finally:
            if self._speech_queue.empty():
                self._is_speaking = False

    def speak(self, text: str, block: bool = True):
        """Queue text to be spoken. If block=True, waits until playback completes."""
        if not self.voice:
            return

        self.reset_interrupt()
        # Split full text into natural sentence boundaries
        sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
        for s in sentences:
            if self._interrupted.is_set():
                break
            s = s.strip()
            if s:
                self._speech_queue.put(s)

        if block and not self._interrupted.is_set():
            self.wait_until_done()

    def speak_stream(self, token_generator: Generator[str, None, None]) -> Generator[str, None, None]:
        """
        Consumes tokens from an LLM stream, immediately yields them,
        and pipelines completed sentences into the audio playback queue.
        """
        self.reset_interrupt()
        buffer = ""
        # Sentence boundary delimiter: period, exclamation, question mark, or newline followed by space
        sentence_endings = re.compile(r"([.!?\n])")

        for token in token_generator:
            yield token
            if not self.voice or self._interrupted.is_set():
                continue

            buffer += token
            # Check if buffer contains sentence end punctuation
            parts = sentence_endings.split(buffer)
            if len(parts) > 2:
                # We have at least one complete sentence: parts[0] + parts[1]
                complete_sentence = parts[0] + parts[1]
                buffer = "".join(parts[2:])
                cleaned = complete_sentence.strip()
                if cleaned and not self._interrupted.is_set():
                    self._speech_queue.put(cleaned)

        # Flush any remaining text in buffer
        remaining = buffer.strip()
        if remaining and self.voice and not self._interrupted.is_set():
            self._speech_queue.put(remaining)

    def wait_until_done(self, timeout: Optional[float] = None):
        """Block until all queued audio finishes playing or until interrupted."""
        start_time = time.time()
        while self.is_speaking and not self._interrupted.is_set():
            if timeout and (time.time() - start_time) > timeout:
                break
            time.sleep(0.02)

    def stop(self):
        """Clear queued speech and stop playback immediately."""
        self._interrupted.set()
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass
        # Clear any pending queued speech
        try:
            while not self._speech_queue.empty():
                self._speech_queue.get_nowait()
                self._speech_queue.task_done()
        except Exception:
            with self._speech_queue.mutex:
                self._speech_queue.queue.clear()
        self._is_speaking = False
