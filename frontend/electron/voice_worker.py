#!/usr/bin/env python3
"""
Lightweight persistent voice worker for the Electron HUD.
Reuses existing core/ears.py (faster-whisper STT) and core/mouth.py (Piper TTS)
without duplicating voice models or breaking standalone CLI/GUI modes.
"""

import sys
import io
import os
import json
import wave
import base64
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import VOICE_MODEL_PATH, STT_MODEL
from core.mouth import clean_text_for_tts

_ears = None
_piper_voice = None


def get_ears():
    global _ears
    if _ears is None:
        from core.ears import JarvisEars
        _ears = JarvisEars(model_size=STT_MODEL)
    return _ears


def get_piper():
    global _piper_voice
    if _piper_voice is None:
        if not VOICE_MODEL_PATH.exists():
            return None
        from piper import PiperVoice
        _piper_voice = PiperVoice.load(str(VOICE_MODEL_PATH))
    return _piper_voice


def handle_transcribe(req):
    wav_b64 = req.get("wavBase64", "")
    if not wav_b64:
        return {"ok": False, "error": "Empty audio payload"}

    ears = get_ears()
    if not ears or ears.model is None:
        return {"ok": False, "error": "Whisper STT model unavailable"}

    raw = base64.b64decode(wav_b64)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(raw)
            tmp_path = tmp.name
        text = ears.transcribe_file(tmp_path)
        return {"ok": True, "text": text or ""}
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def handle_speak(req):
    raw_text = req.get("text", "")
    clean = clean_text_for_tts(raw_text)
    if not clean:
        return {"ok": False, "error": "No speakable text"}

    voice = get_piper()
    if voice is None:
        return {"ok": False, "error": f"Piper model missing at {VOICE_MODEL_PATH.name}"}

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        try:
            from piper import SynthesisConfig
            syn_cfg = SynthesisConfig(length_scale=0.92)
            voice.synthesize_wav(clean, wf, syn_config=syn_cfg)
        except Exception:
            voice.synthesize_wav(clean, wf)

    wav_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {"ok": True, "wavBase64": wav_b64, "cleanedText": clean}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req_id = None
        try:
            req = json.loads(line)
            req_id = req.get("id")
            action = req.get("action")
            if action == "ping":
                res = {
                    "ok": True,
                    "voiceModelExists": VOICE_MODEL_PATH.exists(),
                    "sttModel": STT_MODEL,
                }
            elif action == "transcribe":
                res = handle_transcribe(req)
            elif action == "speak":
                res = handle_speak(req)
            else:
                res = {"ok": False, "error": f"Unknown action: {action}"}
        except Exception as e:
            res = {"ok": False, "error": str(e)}

        res["id"] = req_id
        sys.stdout.write(json.dumps(res) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
