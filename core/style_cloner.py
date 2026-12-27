"""
Pixel- & Frame-Level Reference Video Style Cloner for EZAN AI Video Studio.

Combines:
  1. Local OpenCV 30fps frame-by-frame analysis:
       - Exact cut timestamps (histogram + MAD pixel delta at native FPS)
       - Transition classification (hard_cut, flash_white, flash_cream,
         fade_to_black, fade_from_black, dissolve, slide_left)
       - Horizontal 3-panel split-screen seam detection (row edge-energy spikes)
       - Per-scene dominant background/accent hex colors & corner vignette/shadow strength
       - Audio RMS boom/impact peak detection from extracted 44.1kHz WAV
  2. Native Gemini Video Understanding (`inline_data: video/mp4`):
       - Sends the ACTUAL reference MP4 + exact frame-level CV telemetry JSON
       - Produces a frame-accurate Pydantic `StyleBlueprint` covering every cut,
         transition_in/out, shadow/vignette/glow, text box style, end-card shadow fade,
         and original soundtrack path.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import uuid
import wave
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import cv2
import numpy as np
import requests
from pydantic import BaseModel, Field

from core.llm_providers import load_dotenv_file
from core.security import redact_secrets

CLONER_MODELS = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")


class StyleSceneSpec(BaseModel):
    index: int = 0
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    layout: Literal["full", "split_3_horizontal", "black_title", "phone_card"] = "full"
    transition_in: Literal["none", "dissolve", "hard_cut", "flash_white", "flash_cream", "slide_left", "zoom_blur", "fade_from_black"] = "hard_cut"
    transition_out: Literal["none", "dissolve", "hard_cut", "flash_white", "flash_cream", "fade_to_black", "shadow_fade"] = "none"
    motion: Literal["ken_burns_in", "ken_burns_out", "pan_left", "pan_right", "static"] = "ken_burns_in"
    text_style: Literal["none", "boxed_editorial", "minimal_clean", "glitch_punch", "centered_bold"] = "boxed_editorial"
    text_position: Literal["center", "lower", "upper"] = "center"
    text_reveal: Literal["typewriter_bar", "spring_pop", "fade", "instant"] = "typewriter_bar"
    accent_last_word: bool = True
    sample_text: str = ""
    top_header: str = ""
    vignette_strength: float = Field(default=0.55, ge=0.0, le=1.0)
    shadow_fade_sec: float = Field(default=0.0, ge=0.0, le=5.0)
    bg_color: str = "#000000"
    glow_color: str = ""
    ghost_echo: bool = False
    media_slot: Literal["none", "broll", "phone_showcase", "phone_endcard", "split_3"] = "none"


class StyleBlueprint(BaseModel):
    style_id: str
    name: str
    source_video: str = ""
    extracted_audio: str = ""
    width: int = 1080
    height: int = 1920
    fps: float = 30.0
    duration_sec: float = 18.9
    background_hex: str = "#000000"
    bar_bg_hex: str = "#FFFFFF"
    bar_text_hex: str = "#060606"
    accent_hex: str = "#A61B1B"
    glow_hex: str = "#0E3E4A"
    shadow_hex: str = "#000000"
    font_asset_id: str = "font_anton_regular"
    lut_asset_id: str = "lut_moody_dark"
    global_vignette: float = Field(default=0.55, ge=0.0, le=1.0)
    end_shadow_fade_sec: float = Field(default=1.4, ge=0.0, le=6.0)
    boom_hits_sec: List[float] = Field(default_factory=list)
    cv_summary: Dict[str, Any] = Field(default_factory=dict)
    scenes: List[StyleSceneSpec] = Field(default_factory=list)
    analysis_notes: str = ""


def _rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    r, g, b = [max(0, min(255, int(round(c)))) for c in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def detect_audio_booms(wav_path: Path, top_k: int = 14) -> List[float]:
    """Detect loud transient beat/boom hits at 20ms RMS resolution."""
    if not wav_path.is_file():
        return []
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if ch > 1:
            samples = samples.reshape(-1, ch).mean(axis=1)
        win = max(1, int(sr * 0.02))  # 20ms window
        n_win = len(samples) // win
        if n_win < 4:
            return []
        rms = np.sqrt(np.mean(samples[: n_win * win].reshape(n_win, win) ** 2, axis=1) + 1e-6)
        flux = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
        thresh = np.mean(flux) + 1.1 * np.std(flux)
        peaks: List[Tuple[float, float]] = []
        min_gap = int(0.45 / 0.02)
        last_i = -min_gap
        for i in range(n_win):
            if flux[i] >= thresh and i - last_i >= min_gap:
                peaks.append((round(i * 0.02, 2), float(flux[i])))
                last_i = i
        peaks.sort(key=lambda x: x[1], reverse=True)
        return sorted(p[0] for p in peaks[:top_k])
    except Exception:
        return []


def analyze_video_frames_cv(video_path: Path) -> Dict[str, Any]:
    """Scan EVERY frame of the reference video at native FPS with OpenCV."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video for CV analysis: {video_path}")

    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 720)
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1280)

    prev_small = None
    prev_hist = None
    diffs: List[float] = []
    hist_diffs: List[float] = []
    lumas: List[float] = []
    rgb_means: List[Tuple[float, float, float]] = []
    corner_ratios: List[float] = []
    split3_scores: List[float] = []

    idx = 0
    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            break
        # Downscale cleanly for fast exact per-frame pixel analysis
        small = cv2.resize(frame, (180, 320), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
        luma = float(np.mean(gray))
        lumas.append(luma)

        # BGR -> RGB mean
        b_m, g_m, r_m, _ = cv2.mean(small)
        rgb_means.append((r_m, g_m, b_m))

        # Corner vignette / shadow measurement
        h, w = gray.shape
        cy0, cy1, cx0, cx1 = int(h * 0.3), int(h * 0.7), int(w * 0.25), int(w * 0.75)
        center_l = float(np.mean(gray[cy0:cy1, cx0:cx1])) + 1.0
        tl = gray[:36, :28]
        tr = gray[:36, -28:]
        bl = gray[-36:, :28]
        br = gray[-36:, -28:]
        corner_l = float(np.mean([np.mean(tl), np.mean(tr), np.mean(bl), np.mean(br)]))
        corner_ratios.append(min(1.5, corner_l / center_l))

        # Horizontal 3-panel split seam detector (sharp horizontal edge spikes near 33% & 66% height)
        row_diff = np.mean(np.abs(np.diff(gray, axis=0)), axis=1)
        s1 = float(np.max(row_diff[int(h * 0.30) : int(h * 0.37)]))
        s2 = float(np.max(row_diff[int(h * 0.63) : int(h * 0.70)]))
        base_r = float(np.median(row_diff)) + 1.0
        split3_scores.append(min(s1, s2) / base_r)

        # Color histogram correlation delta (robust cut detector)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)

        if prev_small is not None and prev_hist is not None:
            mad = float(np.mean(np.abs(small.astype(np.float32) - prev_small.astype(np.float32))))
            hd = float(1.0 - max(-1.0, min(1.0, cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL))))
            diffs.append(mad)
            hist_diffs.append(hd)
        else:
            diffs.append(0.0)
            hist_diffs.append(0.0)

        prev_small = small
        prev_hist = hist
        idx += 1

    cap.release()
    n_frames = len(lumas)
    dur_sec = round(n_frames / fps, 3) if fps > 0 else 0.0

    # Detect exact cut frames (histogram jump OR huge MAD jump, min 0.65s spacing)
    min_gap = max(12, int(fps * 0.65))
    cut_frames: List[int] = [0]
    for f in range(3, n_frames - 3):
        if f - cut_frames[-1] < min_gap:
            continue
        is_cut = (diffs[f] > 28.0) or (hist_diffs[f] > 0.42 and diffs[f] > 14.0)
        if is_cut:
            cut_frames.append(f)

    # Also detect cream/white flash frames
    flash_frames: List[Dict[str, Any]] = []
    for f in range(1, n_frames - 1):
        if lumas[f] > 155.0 and lumas[f] > lumas[max(0, f - 4)] + 45.0:
            r, g, b = rgb_means[f]
            kind = "flash_cream" if (r > 180 and g > 175 and b < r - 8) else "flash_white"
            flash_frames.append({"frame": f, "sec": round(f / fps, 2), "kind": kind, "luma": round(lumas[f], 1)})

    # Build per-segment telemetry
    segments: List[Dict[str, Any]] = []
    for si, sf in enumerate(cut_frames):
        ef = cut_frames[si + 1] if si + 1 < len(cut_frames) else n_frames
        if ef <= sf:
            continue
        seg_luma = lumas[sf:ef]
        seg_rgb = rgb_means[sf:ef]
        seg_cr = corner_ratios[sf:ef]
        seg_sp = split3_scores[sf:ef]
        mean_l = float(np.mean(seg_luma))
        start_l = float(np.mean(seg_luma[: min(6, len(seg_luma))]))
        end_l = float(np.mean(seg_luma[-min(12, len(seg_luma)) :]))
        avg_rgb = (
            float(np.mean([c[0] for c in seg_rgb])),
            float(np.mean([c[1] for c in seg_rgb])),
            float(np.mean([c[2] for c in seg_rgb])),
        )
        # Transition in classification
        tr_in = "hard_cut"
        if any(abs(fl["frame"] - sf) <= 8 for fl in flash_frames):
            tr_in = next(fl["kind"] for fl in flash_frames if abs(fl["frame"] - sf) <= 8)
        elif sf > 0 and start_l < 12.0 and mean_l > 22.0:
            tr_in = "fade_from_black"
        elif sf > 0 and hist_diffs[sf] < 0.35:
            tr_in = "dissolve"
        # Transition out classification
        tr_out = "none"
        if end_l < 8.0 and mean_l > 16.0:
            tr_out = "shadow_fade" if si == len(cut_frames) - 1 else "fade_to_black"

        segments.append({
            "index": si,
            "start_frame": sf,
            "end_frame": ef,
            "start_sec": round(sf / fps, 2),
            "end_sec": round(ef / fps, 2),
            "duration_sec": round((ef - sf) / fps, 2),
            "mean_luma": round(mean_l, 1),
            "start_luma": round(start_l, 1),
            "end_luma": round(end_l, 1),
            "avg_hex": _rgb_to_hex(avg_rgb),
            "vignette_strength": round(max(0.0, min(1.0, 1.0 - float(np.mean(seg_cr)))), 2),
            "split3_score": round(float(np.max(seg_sp)), 2),
            "mostly_black": mean_l < 18.0,
            "transition_in_hint": tr_in,
            "transition_out_hint": tr_out,
        })

    # Detect end-of-video shadow/black fade duration
    end_fade_sec = 0.0
    if n_frames > 15:
        tail_l = lumas[-min(int(fps * 3.0), n_frames):]
        peak_tail = max(tail_l)
        if peak_tail > 12.0 and tail_l[-1] < peak_tail * 0.45:
            drop_idx = next((i for i in range(len(tail_l) - 1, -1, -1) if tail_l[i] >= peak_tail * 0.8), 0)
            end_fade_sec = round((len(tail_l) - drop_idx) / fps, 2)

    return {
        "fps": round(fps, 3),
        "width": orig_w,
        "height": orig_h,
        "total_frames": n_frames,
        "duration_sec": dur_sec,
        "cut_count": len(segments),
        "flash_events": flash_frames[:10],
        "end_shadow_fade_sec": end_fade_sec,
        "mean_vignette_strength": round(max(0.0, min(1.0, 1.0 - float(np.mean(corner_ratios)))), 2) if corner_ratios else 0.5,
        "segments": segments,
    }


def _call_gemini_video_cloner(video_path: Path, cv_telemetry: Dict[str, Any], boom_hits: List[float], font_ids: List[str], lut_ids: List[str]) -> Dict[str, Any]:
    """Send the REAL reference MP4 + exact 30fps CV telemetry to Gemini native video understanding."""
    load_dotenv_file()
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in .env.")

    size_mb = video_path.stat().st_size / (1024 * 1024)
    if size_mb > 18.0:
        raise RuntimeError(f"Reference clip is {size_mb:.1f} MB; trim to <=18 MB for inline frame-level Gemini video inspection.")

    video_b64 = base64.b64encode(video_path.read_bytes()).decode("ascii")
    prompt = (
        "You are an ELITE Hollywood film editor & reverse-engineering motion director.\n"
        "WATCH the attached reference video carefully — EVERY frame, cut, pixel color, text box, "
        "font style, glow, shadow, vignette, split-screen, flash wipe, and the END-OF-VIDEO shadow/fade transition.\n"
        "Cross-reference what you see directly with the exact 30fps OpenCV telemetry & audio boom timestamps below.\n"
        "Ignore any tiny AI-generation typos or watermarks (e.g. 'Make', 'ASTNN', 'reallygreatsite') — clone only the CLEAN intentional design!\n\n"
        "Return ONLY a strict JSON object matching this schema:\n"
        '{"name": str, "background_hex": "#hex", "bar_bg_hex": "#hex", "bar_text_hex": "#hex", '
        '"accent_hex": "#hex", "glow_hex": "#hex", "shadow_hex": "#000000", '
        '"font_asset_id": str, "lut_asset_id": str, "global_vignette": 0.0-1.0, '
        '"end_shadow_fade_sec": float, "analysis_notes": str, '
        '"scenes": [{"index": int, "start_sec": float, "end_sec": float, '
        '"layout": "full"|"split_3_horizontal"|"black_title"|"phone_card", '
        '"transition_in": "none"|"dissolve"|"hard_cut"|"flash_white"|"flash_cream"|"slide_left"|"zoom_blur"|"fade_from_black", '
        '"transition_out": "none"|"dissolve"|"hard_cut"|"flash_white"|"flash_cream"|"fade_to_black"|"shadow_fade", '
        '"motion": "ken_burns_in"|"ken_burns_out"|"pan_left"|"pan_right"|"static", '
        '"text_style": "none"|"boxed_editorial"|"minimal_clean"|"glitch_punch"|"centered_bold", '
        '"text_position": "center"|"lower"|"upper", '
        '"text_reveal": "typewriter_bar"|"spring_pop"|"fade"|"instant", '
        '"accent_last_word": bool, "sample_text": str, "top_header": str, '
        '"vignette_strength": 0.0-1.0, "shadow_fade_sec": float, '
        '"bg_color": "#hex", "glow_color": "#hex", "ghost_echo": bool, '
        '"media_slot": "none"|"broll"|"phone_showcase"|"phone_endcard"|"split_3"}]}\n\n'
        "CRITICAL PRECISION RULES:\n"
        "- Cover the FULL timeline cleanly from 0.0s to exact duration_sec with ZERO gaps.\n"
        "- Use '||' inside sample_text for exact multi-line breaks matching the reference (e.g. 'THE COUNTDOWN||HAS STARTED').\n"
        "- On scenes with solid white bars + crimson/red final punch word -> text_style='boxed_editorial', accent_last_word=true.\n"
        "- On the 3-panel stacked horizontal scene -> layout='split_3_horizontal', media_slot='split_3'.\n"
        "- On the dark moody end card with glowing corners, phone frame & giant faded date echo -> layout='phone_card', ghost_echo=true, media_slot='phone_endcard', transition_out='shadow_fade' (set shadow_fade_sec to exact fade duration!).\n"
        "- Pick the closest font_asset_id from Available Fonts and lut_asset_id from Available LUTs.\n\n"
        f"Available Fonts: {json.dumps(font_ids)}\n"
        f"Available LUTs: {json.dumps(lut_ids)}\n"
        f"Exact Audio Boom Hits (sec): {json.dumps(boom_hits)}\n"
        f"Exact 30fps OpenCV Telemetry:\n{json.dumps(cv_telemetry, indent=2)}"
    )

    last_err = ""
    for model_name in CLONER_MODELS:
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                params={"key": api_key},
                json={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"inline_data": {"mime_type": "video/mp4", "data": video_b64}},
                                {"text": prompt},
                            ],
                        }
                    ],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseMimeType": "application/json",
                    },
                },
                timeout=90,
            )
            if resp.status_code != 200:
                last_err = f"{model_name} HTTP {resp.status_code}: {resp.text[:180]}"
                continue
            raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(raw)
        except Exception as exc:
            last_err = f"{model_name}: {redact_secrets(str(exc))}"
    raise RuntimeError(f"Gemini video style cloning failed: {last_err}")


def clone_style_from_video(
    video_path: Path,
    extracted_audio: Path,
    out_dir: Path,
    font_ids: List[str],
    lut_ids: List[str],
    style_name: str = "",
) -> Tuple[StyleBlueprint, Path]:
    """Run full local 30fps CV + audio boom scan + Gemini native MP4 inspection -> StyleBlueprint JSON."""
    cv_tel = analyze_video_frames_cv(video_path)
    booms = detect_audio_booms(extracted_audio)
    raw = _call_gemini_video_cloner(video_path, cv_tel, booms, font_ids, lut_ids)

    raw_id = re.sub(r"[^a-z0-9_]+", "_", (style_name or raw.get("name") or video_path.stem).lower()).strip("_")[:36]
    style_id = raw_id or f"style_{uuid.uuid4().hex[:6]}"
    if raw.get("font_asset_id") not in font_ids:
        raw["font_asset_id"] = "font_anton_regular" if "font_anton_regular" in font_ids else ""
    if raw.get("lut_asset_id") not in lut_ids:
        raw["lut_asset_id"] = ""

    raw["style_id"] = style_id
    raw["name"] = style_name or str(raw.get("name") or style_id)
    raw["source_video"] = str(video_path)
    raw["extracted_audio"] = str(extracted_audio)
    raw["width"] = 1080
    raw["height"] = 1920
    raw["fps"] = float(cv_tel["fps"])
    raw["duration_sec"] = float(cv_tel["duration_sec"])
    raw["boom_hits_sec"] = booms
    raw["cv_summary"] = {
        "total_frames": cv_tel["total_frames"],
        "cut_count": cv_tel["cut_count"],
        "flash_events": cv_tel["flash_events"],
        "end_shadow_fade_sec": cv_tel["end_shadow_fade_sec"],
        "mean_vignette_strength": cv_tel["mean_vignette_strength"],
    }
    if not raw.get("end_shadow_fade_sec") and cv_tel["end_shadow_fade_sec"] > 0:
        raw["end_shadow_fade_sec"] = cv_tel["end_shadow_fade_sec"]

    bp = StyleBlueprint.model_validate(raw)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{bp.style_id}.json"
    out_file.write_text(bp.model_dump_json(indent=2), encoding="utf-8")
    return bp, out_file
