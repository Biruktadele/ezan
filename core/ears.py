"""
Ears Module (The Ears)
Speech-to-Text (STT) for JARVIS using faster-whisper and sounddevice.
Provides Push-to-Talk and Voice Activity Detection (VAD) audio transcription.
"""

import time
import queue
import numpy as np
from pathlib import Path
from typing import Optional, Generator

try:
    import sounddevice as sd
except ImportError:
    sd = None

from faster_whisper import WhisperModel


class JarvisEars:
    def __init__(
        self,
        model_size: str = "base.en",
        sample_rate: int = 16000,
        preferred_device: str = "auto"
    ):
        self.sample_rate = sample_rate
        self.model_size = model_size
        self.model: Optional[WhisperModel] = None
        self._init_whisper(preferred_device)

    def _init_whisper(self, preferred_device: str):
        """Initialize faster-whisper with automatic GPU fallback to CPU."""
        if preferred_device in ("auto", "cuda"):
            try:
                print(f"[*] Attempting to load Whisper ({self.model_size}) on GPU (CUDA)...")
                # Try CUDA float16
                test_model = WhisperModel(self.model_size, device="cuda", compute_type="float16")
                # Quick test encoding to ensure libcublas is present
                dummy_audio = np.zeros(self.sample_rate, dtype=np.float32)
                list(test_model.transcribe(dummy_audio, beam_size=1)[0])
                self.model = test_model
                print(f"[+] Loaded faster-whisper on NVIDIA RTX 4070 (CUDA)!")
                return
            except Exception as e:
                print(f"[*] CUDA load error ({e}). Falling back to CPU with int8 quantization...")

        # Fallback to high-performance CPU (int8)
        try:
            self.model = WhisperModel(
                self.model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=4
            )
            print(f"[+] Loaded faster-whisper on CPU (4 threads, int8 optimized)!")
        except Exception as e:
            print(f"[-] Could not load faster-whisper: {e}")
            self.model = None

    def transcribe(self, audio_data: np.ndarray) -> str:
        """
        Transcribe a 16kHz float32 audio numpy array.
        Returns cleaned text string.
        """
        if self.model is None:
            return ""

        if len(audio_data) < int(self.sample_rate * 0.3):
            # Too short (< 300ms), likely empty noise
            return ""

        # Normalize audio if needed
        audio_float = audio_data.astype(np.float32)
        if audio_float.ndim > 1:
            audio_float = np.mean(audio_float, axis=1)

        # Transcribe with faster-whisper
        segments, info = self.model.transcribe(
            audio_float,
            beam_size=1,
            language="en",
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500)
        )

        text_parts = [s.text.strip() for s in segments if s.text.strip()]
        full_text = " ".join(text_parts).strip()

        # Filter out common hallucinated filler tokens
        hallucinations = ["you", "thank you.", "thank you", "thanks for watching!", "bye.", "okay."]
        if full_text.lower() in hallucinations and len(audio_data) < self.sample_rate * 1.0:
            return ""

        return full_text

    def transcribe_file(self, file_path: str) -> str:
        """Transcribe an existing audio file on disk (.wav) without PyAV dependencies."""
        target = Path(file_path)
        if self.model is None or not target.exists():
            return ""

        try:
            import wave
            import scipy.signal

            with wave.open(str(target), "rb") as wf:
                n_channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                n_frames = wf.getnframes()
                raw_bytes = wf.readframes(n_frames)

            dtype = np.int16 if sampwidth == 2 else np.int32
            audio = np.frombuffer(raw_bytes, dtype=dtype).astype(np.float32)
            if sampwidth == 2:
                audio /= 32768.0
            elif sampwidth == 4:
                audio /= 2147483648.0

            if n_channels > 1:
                audio = audio.reshape(-1, n_channels).mean(axis=1)

            if framerate != self.sample_rate:
                num_samples = int(len(audio) * self.sample_rate / framerate)
                audio = scipy.signal.resample(audio, num_samples).astype(np.float32)

            return self.transcribe(audio)
        except Exception as e:
            print(f"[-] Error decoding audio file: {e}")
            return ""

    def record_seconds(self, seconds: float = 4.0) -> np.ndarray:
        """Record audio for a fixed number of seconds."""
        if sd is None:
            raise RuntimeError("sounddevice is not installed or available.")

        frames = int(self.sample_rate * seconds)
        print(f"[*] Recording for {seconds} seconds...")
        audio = sd.rec(frames, samplerate=self.sample_rate, channels=1, dtype="float32")
        sd.wait()
        return audio.flatten()

    def record_push_to_talk(self) -> str:
        """
        Prompt the user to press Enter to start recording,
        speak, and press Enter to finish.
        """
        if sd is None:
            return input("You > ").strip()

        input("\n[🎤 Press ENTER to start speaking... ]")
        print("[🔴 Recording... Press ENTER when finished speaking]")

        audio_buffer = []
        is_recording = True

        def audio_callback(indata, frames, time_info, status):
            if is_recording:
                audio_buffer.append(indata.copy())

        stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            callback=audio_callback
        )

        with stream:
            input()  # Block until user presses Enter again
            is_recording = False

        if not audio_buffer:
            return ""

        audio_data = np.concatenate(audio_buffer, axis=0).flatten()
        print("[*] Transcribing speech...")
        transcript = self.transcribe(audio_data)
        return transcript

    def listen_push_to_talk(self, max_duration: float = 6.0) -> str:
        """
        Record from microphone for GUI push-to-talk using Voice Activity Detection.
        Listens until speech completes or max_duration is reached.
        """
        return self.listen_continuous(energy_threshold=0.015, silence_timeout=1.0, max_duration=max_duration)

    def listen_continuous(
        self,
        energy_threshold: float = 0.015,
        silence_timeout: float = 1.2,
        max_duration: float = 12.0
    ) -> str:
        """
        Listen to the microphone with Voice Activity Detection (VAD).
        Automatically starts recording when speech is detected and stops after silence.
        """
        if sd is None:
            return ""

        print("[👂 Listening for your voice... (Speak anytime)]")

        audio_queue = queue.Queue()

        def stream_callback(indata, frames, time_info, status):
            audio_queue.put(indata.copy())

        stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=1024,
            callback=stream_callback
        )

        recorded_chunks = []
        is_speaking = False
        silence_start = None
        start_time = time.time()

        with stream:
            while True:
                # Max duration safety cutoff
                if time.time() - start_time > max_duration:
                    break

                try:
                    chunk = audio_queue.get(timeout=0.1)
                except queue.Empty:
                    continue

                # Compute energy (RMS) of audio chunk
                rms = float(np.sqrt(np.mean(chunk ** 2)))

                if rms > energy_threshold:
                    if not is_speaking:
                        is_speaking = True
                        print("[🔴 Voice detected, recording...]")
                    silence_start = None
                    recorded_chunks.append(chunk)
                elif is_speaking:
                    recorded_chunks.append(chunk)
                    if silence_start is None:
                        silence_start = time.time()
                    elif time.time() - silence_start > silence_timeout:
                        # User stopped speaking
                        break

        if not recorded_chunks:
            return ""

        audio_data = np.concatenate(recorded_chunks, axis=0).flatten()
        print("[*] Transcribing speech...")
        return self.transcribe(audio_data)
