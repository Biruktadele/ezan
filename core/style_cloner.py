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
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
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
_MAX_INLINE_VIDEO_MB = 13.5  # 13.5 MB raw -> ~18.0 MB base64 inside JSON (< ~20 MB inline request limit)


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Parse a finite float safely from LLM/JSON output, rejecting booleans and NaN/Inf."""
    if isinstance(val, bool) or val is None or val == "":
        return default
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _parse_json_response(raw_text: str) -> Dict[str, Any]:
    """Parse JSON from Gemini response, tolerating optional markdown ```json fences."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini style cloner returned non-object JSON.")
    return parsed


class StyleSceneSpec(BaseModel):
    index: int = 0
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    layout: Literal["full", "split_3_horizontal", "black_title", "phone_card"] = "full"
    transition_in: Literal[
        "none", "dissolve", "hard_cut", "flash_white", "flash_cream", "slide_left", "zoom_blur", "fade_from_black",
        "circle_portal", "zoom_through", "whip_pan", "camera_shake_cut",
    ] = "hard_cut"
    transition_out: Literal[
        "none", "dissolve", "hard_cut", "flash_white", "flash_cream", "fade_to_black", "shadow_fade",
        "circle_portal", "zoom_through", "whip_pan",
    ] = "none"
    motion: Literal["ken_burns_in", "ken_burns_out", "pan_left", "pan_right", "static"] = "ken_burns_in"
    text_style: Literal[
        "none", "boxed_editorial", "minimal_clean", "glitch_punch", "centered_bold",
        "kinetic_tilt", "circular_orbit", "perspective_3d", "ghost_outline", "neon_glow",
    ] = "boxed_editorial"
    text_position: Literal["center", "lower", "upper"] = "center"
    text_reveal: Literal[
        "typewriter_bar", "spring_pop", "fade", "instant",
        "mask_wipe", "word_bounce", "letter_track",
    ] = "typewriter_bar"
    accent_last_word: bool = True
    sample_text: str = ""
    top_header: str = ""
    vignette_strength: float = Field(default=0.55, ge=0.0, le=1.0)
    shadow_fade_sec: float = Field(default=0.0, ge=0.0, le=5.0)
    clip_start_sec: float = Field(default=0.0, ge=0.0)
    playback_rate: float = Field(default=1.0, ge=0.25, le=4.0)
    speed_ramp: Literal["none", "fast_to_slow", "slow_to_fast", "beat_punch"] = "none"
    focal_x: float = Field(default=0.5, ge=0.0, le=1.0)
    focal_y: float = Field(default=0.5, ge=0.0, le=1.0)
    text_behind_subject: bool = False
    bg_color: str = "#000000"
    glow_color: str = ""
    ghost_echo: bool = False
    media_slot: Literal["none", "broll", "phone_showcase", "phone_endcard", "split_3"] = "none"


class StyleBlueprint(BaseModel):
    style_id: str
    name: str
    recommended_template_id: Literal["trailer_hype", "viral_reel", "tech_explainer", "promo_card"] = "trailer_hype"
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
    overlay_asset_id: str = ""
    community_template_refs: List[str] = Field(default_factory=list)
    mlt_filters: List[str] = Field(default_factory=list)
    mlt_transitions: List[str] = Field(default_factory=list)
    global_vignette: float = Field(default=0.55, ge=0.0, le=1.0)
    end_shadow_fade_sec: float = Field(default=1.4, ge=0.0, le=6.0)
    boom_hits_sec: List[float] = Field(default_factory=list)
    cv_summary: Dict[str, Any] = Field(default_factory=dict)
    scenes: List[StyleSceneSpec] = Field(default_factory=list)
    analysis_notes: str = ""


_ENGINE_CAPABILITY_CONTRACT = """=== EZAN REMOTION RENDER ENGINE CONTRACT (30fps, 1080x1920) ===
Every field you output maps 1:1 to real React/Remotion code:

// 1. Recommended Base Template (recommended_template_id)
//    "trailer_hype"   -> high-contrast boxed editorial cuts, teaser trailers, split-screens, dark phone end-cards
//    "viral_reel"     -> clean modern reels/TikToks, minimal captions, punchy cuts
//    "tech_explainer" -> tutorials, walkthroughs, clean lower-thirds & progress bar
//    "promo_card"     -> product launches, badge + headline + CTA

// 2. LUT CSS Color Grade Mapping (lut_asset_id — matches real manifest.json LUTs)
lut_moody_dark:  "contrast(1.16) brightness(0.84) saturate(0.82)"
lut_cyber_cyan:  "contrast(1.14) saturate(1.12) hue-rotate(-6deg)"
lut_teal_orange: "contrast(1.12) saturate(1.18) hue-rotate(-8deg)"
lut_warm_golden: "contrast(1.08) sepia(0.20) saturate(1.22) brightness(1.02)"

// 3. Layouts (scene.layout) — all video/image slots support both <img> and <OffthreadVideo>
full:               full-bleed 1080x1920 media + subtle dark top/bottom scrim (0.34 top, 0.62 bottom)
split_3_horizontal: 3 stacked slices (33.6% height, 3px dark seam), 9-frame stagger, alternating +/-110px spring X-slide
black_title:        pure solid scene.bg_color canvas (no media)
phone_card:         scene.bg_color + 2 radial scene.glow_color corner glows + optional ghost_echo (0.13 opacity)
                    + centered 650x1150 rounded card (borderRadius: 40, opacity: 0.48) sliding Y: +58px -> 0

// 4. Camera Motion (scene.motion)
ken_burns_in:  cubic scale 1.00 -> 1.09 | ken_burns_out: 1.09 -> 1.00
pan_left:      scale 1.09, X +2.4% -> -2.4% | pan_right: X -2.4% -> +2.4% | static: scale 1.00

// 5. Transitions (scene.transition_in / scene.transition_out — applied uniformly across ALL 4 layouts)
hard_cut / none:  instant cut
dissolve:         transition_in fades 0.22 -> 1 (first 7f); transition_out fades 1 -> 0.18 (last 8f)
fade_from_black:  opacity 0 -> 1 (first 12f)
slide_left:       spring X +14% -> 0%
zoom_blur:        scale 1.18 -> 1.00 + CSS blur 10px -> 0px (first 9f)
flash_white:      #FFFFFF flash overlay (in: first 6f 0.78 -> 0; out: last 6f 0 -> 0.78)
flash_cream:      #EFECE1 curtain wipe (in: first 12f; out: last 10f)
circle_portal:    radial circular clip-path portal wipe (in: expands 0%->150%; out: closes 150%->0%)
zoom_through:     deep punch-through zoom transition (in: 0.58->1.0 + blur; out: 1.0->2.1)
whip_pan:         fast horizontal whip slide with 14px directional motion blur smear
camera_shake_cut: damped XY + rotation impact shake on scene entry
fade_to_black:    radial shadow_hex 0 -> 1.0 over last shadow_fade_sec (default 18f)
shadow_fade:      radial shadow_hex 0 -> 0.96 over last shadow_fade_sec (default 18f)

// 6. Pro Typography (scene.text_style, text_position, text_reveal, accent_last_word)
boxed_editorial:  solid bar_bg_hex bars, bar_text_hex uppercase text, "||" = explicit line break.
kinetic_tilt:     bold white/red tilted kinetic stack (-5deg) with directional motion-blur slam
circular_orbit:   SVG circular rotating text ring orbiting around the subject
perspective_3d:   CSS 3D perspective swinging typography with depth shadow & red glow
ghost_outline:    giant hollow stroked background typography sliding behind subject
neon_glow:        luminous neon signage text with subtle beat-synced pulse
glitch_punch:     first 10f RGB chromatic shadow (accent_hex + #00E5FF) + horizontal shake
centered_bold:    84px uppercase centered text, spring rise +22px -> 0, optional accent_hex final line
minimal_clean:    frosted glass pill (blur 8px, rounded 16px, 44px text)
none:             no text rendered on this scene
text_position:    "upper" (top 150px) | "center" | "lower" (bottom 180px / 280px with footer)
text_reveal:      "typewriter_bar" | "spring_pop" | "fade" | "mask_wipe" | "word_bounce" | "letter_track" | "instant"

// 7. Live Pro FX (community_template_refs — ALL 7 rendered natively in Remotion!)
// zoom-pulse | vignette-pulse | camera-shake | film-grain | depth-of-field | zoom-through | chromatic-split
// Optional per-scene speed_ramp: "none" | "fast_to_slow" | "slow_to_fast" | "beat_punch"
// Optional text_behind_subject: true (places kinetic/ghost text behind AI foreground cutout!)

=== MINIMAL 2-SCENE JSON EXAMPLE ===
{
  "name": "Clean Reference Style",
  "recommended_template_id": "trailer_hype",
  "background_hex": "#000000",
  "bar_bg_hex": "#FFFFFF",
  "bar_text_hex": "#060606",
  "accent_hex": "#E63946",
  "glow_hex": "#0E3E4A",
  "shadow_hex": "#000000",
  "font_asset_id": "font_anton_regular",
  "lut_asset_id": "lut_moody_dark",
  "community_template_refs": ["zoom-pulse"],
  "global_vignette": 0.45,
  "end_shadow_fade_sec": 1.4,
  "analysis_notes": "Crisp hard cuts synced to boom hits with white/accent editorial bars.",
  "scenes": [
    {
      "index": 0, "start_sec": 0.0, "end_sec": 1.8,
      "layout": "black_title", "transition_in": "fade_from_black", "transition_out": "hard_cut",
      "motion": "static", "text_style": "boxed_editorial", "text_position": "center",
      "text_reveal": "typewriter_bar", "accent_last_word": true,
      "sample_text": "THE WAIT||IS OVER", "top_header": "",
      "vignette_strength": 0.15, "shadow_fade_sec": 0.0,
      "bg_color": "#000000", "glow_color": "", "ghost_echo": false, "media_slot": "none"
    },
    {
      "index": 1, "start_sec": 1.8, "end_sec": 4.2,
      "layout": "split_3_horizontal", "transition_in": "flash_cream", "transition_out": "shadow_fade",
      "motion": "ken_burns_in", "text_style": "boxed_editorial", "text_position": "center",
      "text_reveal": "spring_pop", "accent_last_word": false,
      "sample_text": "BUILT FOR||SPEED", "top_header": "",
      "vignette_strength": 0.42, "shadow_fade_sec": 0.6,
      "bg_color": "#000000", "glow_color": "", "ghost_echo": false, "media_slot": "split_3"
    }
  ]
}"""


def _normalize_scenes(raw_scenes: List[Dict[str, Any]], duration_sec: float) -> List[Dict[str, Any]]:
    """Sort, clamp to [0, duration_sec], drop subsumed overlaps, close ALL gaps, and enforce strictly monotonic bounds."""
    if not raw_scenes:
        return []
    dur = round(max(0.5, _safe_float(duration_sec, 15.0)), 2)
    min_len = 0.1
    cleaned: List[Dict[str, Any]] = []
    for s in raw_scenes:
        if not isinstance(s, dict):
            continue
        raw_st = s.get("start_sec", 0.0)
        raw_en = s.get("end_sec", dur)
        if isinstance(raw_st, bool) or isinstance(raw_en, bool):
            continue
        try:
            st_f = float(raw_st if raw_st is not None and raw_st != "" else 0.0)
            en_f = float(raw_en if raw_en is not None and raw_en != "" else dur)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(st_f) and math.isfinite(en_f)):
            continue
        st = max(0.0, min(dur - min_len, st_f))
        en = max(st + min_len, min(dur, en_f))
        item = dict(s)
        item["start_sec"] = round(st, 2)
        item["end_sec"] = round(en, 2)
        cleaned.append(item)
    if not cleaned:
        return []

    # Sort by start ascending; for identical starts keep the longer span first so subsumed tiny duplicates drop cleanly
    cleaned.sort(key=lambda x: (x["start_sec"], -x["end_sec"]))

    merged: List[Dict[str, Any]] = [cleaned[0]]
    for cur in cleaned[1:]:
        prev = merged[-1]
        # Drop scene completely subsumed inside previous scene (prevents inverted start > end)
        if cur["end_sec"] <= prev["start_sec"] + min_len or cur["end_sec"] <= prev["end_sec"]:
            continue
        if cur["start_sec"] < prev["end_sec"]:
            lo = prev["start_sec"] + min_len
            hi = min(dur - min_len, cur["end_sec"] - min_len)
            if hi < lo:
                continue
            mid = round(max(lo, min(hi, (prev["end_sec"] + cur["start_sec"]) / 2.0)), 2)
            prev["end_sec"] = mid
            cur["start_sec"] = mid
        elif cur["start_sec"] > prev["end_sec"]:
            # Close ANY gap so timeline stays contiguous with zero empty frames
            prev["end_sec"] = cur["start_sec"]
        if cur["end_sec"] < round(cur["start_sec"] + min_len, 2):
            cur["end_sec"] = round(min(dur, cur["start_sec"] + min_len), 2)
        if cur["start_sec"] >= dur - min_len + 1e-6:
            continue
        merged.append(cur)

    merged[0]["start_sec"] = 0.0
    while len(merged) > 1 and merged[-1]["start_sec"] >= round(dur - min_len, 2):
        merged.pop()
    merged[-1]["end_sec"] = dur
    for idx, item in enumerate(merged):
        item["index"] = idx
    return merged


def _rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    r, g, b = [max(0, min(255, int(round(c)))) for c in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def detect_audio_booms(wav_path: Optional[Path], top_k: int = 14) -> List[float]:
    """Detect loud transient beat/boom hits at 20ms RMS resolution (supports 16/24/32-bit PCM)."""
    if wav_path is None or not wav_path.is_file():
        return []
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 2:
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            samples = np.frombuffer(raw, dtype=np.int32).astype(np.float32) / 2147483648.0
        elif sw == 3:
            b = np.frombuffer(raw, dtype=np.uint8)
            usable = (len(b) // 3) * 3
            tri = b[:usable].reshape(-1, 3).astype(np.int32)
            vals = tri[:, 0] | (tri[:, 1] << 8) | (tri[:, 2] << 16)
            vals = np.where(vals >= 0x800000, vals - 0x1000000, vals)
            samples = vals.astype(np.float32) / 8388608.0
        else:
            return []
        if ch > 1:
            usable_ch = (len(samples) // ch) * ch
            samples = samples[:usable_ch].reshape(-1, ch).mean(axis=1)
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

    # Detect exact cut frames (histogram jump OR huge MAD jump, min 0.60s spacing so text cards stay readable)
    min_gap = max(14, int(fps * 0.60))
    cut_frames: List[int] = [0]
    for f in range(3, n_frames - 3):
        if f - cut_frames[-1] < min_gap:
            continue
        is_cut = (diffs[f] > 28.0) or (hist_diffs[f] > 0.42 and diffs[f] > 14.0)
        if is_cut:
            cut_frames.append(f)

    # Also detect cream/white flash frames (debounced so one flash never consumes multiple slots)
    flash_frames: List[Dict[str, Any]] = []
    min_flash_gap = max(6, int(fps * 0.35))
    for f in range(1, n_frames - 1):
        if flash_frames and f - flash_frames[-1]["frame"] < min_flash_gap:
            continue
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
        end_l = float(min(float(np.mean(seg_luma[-min(10, len(seg_luma)) :])), float(np.min(seg_luma[-min(4, len(seg_luma)) :]))))
        avg_rgb = (
            float(np.mean([c[0] for c in seg_rgb])),
            float(np.mean([c[1] for c in seg_rgb])),
            float(np.mean([c[2] for c in seg_rgb])),
        )
        # Transition in classification (dissolve checks multi-frame spread vs sharp 1-frame cut spike)
        tr_in = "hard_cut"
        if any(abs(fl["frame"] - sf) <= 8 for fl in flash_frames):
            tr_in = next(fl["kind"] for fl in flash_frames if abs(fl["frame"] - sf) <= 8)
        elif sf > 0 and start_l < 12.0 and mean_l > 22.0:
            tr_in = "fade_from_black"
        elif sf > 0:
            win_lo = max(1, sf - 4)
            win_hi = min(n_frames, sf + 5)
            neighbors = [diffs[k] for k in range(win_lo, win_hi) if k != sf]
            mean_nbr = float(np.mean(neighbors)) if neighbors else 0.0
            if mean_nbr > 4.0 and (diffs[sf] / mean_nbr) < 2.2:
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

    # Detect end-of-video shadow/black fade duration (scan final 7.5s window to catch gradual fades!)
    end_fade_sec = 0.0
    cv_tail_ratio = 1.0
    if n_frames > 15:
        tail_l = lumas[-min(int(fps * 7.5), n_frames):]
        peak_tail = max(tail_l)
        end_tail = float(np.mean(tail_l[-min(6, len(tail_l)):]))
        if peak_tail > 1.0:
            cv_tail_ratio = round(min(1.0, end_tail / peak_tail), 2)
        if peak_tail > 12.0 and end_tail < peak_tail * 0.62 and (peak_tail - end_tail) >= 8.0:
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
        "cv_tail_ratio": cv_tail_ratio,
        "mean_vignette_strength": round(max(0.0, min(1.0, 1.0 - float(np.mean(corner_ratios)))), 2) if corner_ratios else 0.5,
        "segments": segments,
    }


def _call_gemini_video_cloner(
    video_path: Path,
    cv_telemetry: Dict[str, Any],
    boom_hits: List[float],
    font_ids: List[str],
    lut_ids: List[str],
    community_fx_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Send the REAL reference MP4 + exact 30fps CV telemetry + Remotion engine contract to Gemini."""
    load_dotenv_file()
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in .env.")

    size_mb = video_path.stat().st_size / (1024 * 1024)
    tmp_proxy_dir: Optional[Path] = None
    send_path = video_path
    try:
        if size_mb > _MAX_INLINE_VIDEO_MB:
            if not shutil.which("ffmpeg"):
                raise RuntimeError(f"Reference clip is {size_mb:.1f} MB and ffmpeg is unavailable to build a proxy.")
            tmp_proxy_dir = Path(tempfile.mkdtemp(prefix="ezan_cloner_"))
            proxy_mp4 = tmp_proxy_dir / "gemini_proxy.mp4"
            proc = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(video_path),
                    "-vf", "scale=-2:360", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1", str(proxy_mp4),
                ],
                capture_output=True, text=True, timeout=180, shell=False,
            )
            if proc.returncode != 0 or not proxy_mp4.is_file():
                raise RuntimeError(f"Reference proxy encode failed: {redact_secrets((proc.stderr or '')[-240:])}")
            proxy_mb = proxy_mp4.stat().st_size / (1024 * 1024)
            if proxy_mb > _MAX_INLINE_VIDEO_MB:
                raise RuntimeError(
                    f"Reference clip proxy is {proxy_mb:.1f} MB (exceeds {_MAX_INLINE_VIDEO_MB:.1f} MB inline cap); trim clip shorter."
                )
            send_path = proxy_mp4

        video_b64 = base64.b64encode(send_path.read_bytes()).decode("ascii")
    finally:
        if tmp_proxy_dir and tmp_proxy_dir.is_dir():
            shutil.rmtree(tmp_proxy_dir, ignore_errors=True)
    fx_list = community_fx_ids or []
    prompt = (
        "You are an ELITE film editor & reverse-engineering motion director.\n"
        "WATCH the attached reference video carefully — EVERY frame, cut, pixel color, text box, "
        "font style, glow, shadow, vignette, split-screen, flash wipe, and end-of-video shadow/fade transition.\n"
        "Cross-reference what you actually SEE with the exact 30fps OpenCV telemetry & audio boom timestamps below.\n"
        "Ignore accidental typos, watermarks, or low-res compression artifacts — clone only the CLEAN intentional design!\n\n"
        f"{_ENGINE_CAPABILITY_CONTRACT}\n\n"
        "STRICT OUTPUT RULES:\n"
        "- Return ONLY valid JSON matching the schema in the example above (no markdown fences).\n"
        "- Cover the FULL timeline from 0.0s to exact duration_sec with ZERO gaps.\n"
        "- Match the ACTUAL reference style honestly: do NOT assume boxed_editorial, crimson, or phone_card unless you actually see them!\n"
        "- Set `accent_last_word=true` ONLY on scenes where the final word truly has a distinct accent color/bar.\n"
        "- Set `ghost_echo=true` ONLY on scenes that visibly have giant faint background text.\n"
        "- Pick exact `text_reveal` (`typewriter_bar`|`spring_pop`|`fade`|`instant`) and `text_position` (`upper`|`center`|`lower`).\n"
        "- Use '||' inside sample_text for exact multi-line breaks matching the reference.\n"
        "- Pick closest font_asset_id from Available Fonts, lut_asset_id from Available LUTs, and matching community_template_refs from Available FX.\n"
        "- Use real `vignette_strength` per scene (0.0 if bright/edge-to-edge, higher only when corners are visibly darkened).\n"
        '- `media_slot` MUST be one of EXACTLY: "none", "broll", "phone_showcase", "phone_endcard", or "split_3".\n\n'
        f"Available Fonts: {json.dumps(font_ids)}\n"
        f"Available LUTs: {json.dumps(lut_ids)}\n"
        f"Available Live Remotion FX IDs (ONLY pick from these): {json.dumps(fx_list)}\n"
        f"Exact Audio Boom Hits (sec): {json.dumps(boom_hits)}\n"
        f"Exact 30fps OpenCV Telemetry:\n{json.dumps(cv_telemetry, indent=2)}"
    )

    last_err = ""
    for model_name in CLONER_MODELS:
        for attempt in range(2):
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                    headers={"x-goog-api-key": api_key},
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
                if resp.status_code in (429, 503) and attempt == 0:
                    last_err = f"{model_name} HTTP {resp.status_code}"
                    time.sleep(1.5)
                    continue
                if resp.status_code != 200:
                    last_err = f"{model_name} HTTP {resp.status_code}: {redact_secrets(resp.text[:180])}"
                    break
                candidates = resp.json().get("candidates") or []
                if not candidates:
                    last_err = f"{model_name}: empty candidates (safety/filter block)"
                    break
                parts = (candidates[0].get("content") or {}).get("parts") or []
                raw_text = "".join(str(p.get("text") or "") for p in parts)
                if not raw_text.strip():
                    last_err = f"{model_name}: empty response text"
                    break
                return _parse_json_response(raw_text)
            except Exception as exc:
                last_err = f"{model_name}: {redact_secrets(str(exc))}"
                break
    raise RuntimeError(f"Gemini video style cloning failed: {last_err}")


def _sanitize_scene_enums(scenes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map descriptive LLM enum synonyms safely into strict StyleSceneSpec Literal values."""
    valid_layouts = {"full", "split_3_horizontal", "black_title", "phone_card"}
    valid_tr_in = {
        "none", "dissolve", "hard_cut", "flash_white", "flash_cream", "slide_left", "zoom_blur", "fade_from_black",
        "circle_portal", "zoom_through", "whip_pan", "camera_shake_cut",
    }
    valid_tr_out = {
        "none", "dissolve", "hard_cut", "flash_white", "flash_cream", "fade_to_black", "shadow_fade",
        "circle_portal", "zoom_through", "whip_pan",
    }
    valid_motion = {"ken_burns_in", "ken_burns_out", "pan_left", "pan_right", "static"}
    valid_ts = {
        "none", "boxed_editorial", "minimal_clean", "glitch_punch", "centered_bold",
        "kinetic_tilt", "circular_orbit", "perspective_3d", "ghost_outline", "neon_glow",
    }
    valid_tpos = {"center", "lower", "upper"}
    valid_trev = {
        "typewriter_bar", "spring_pop", "fade", "instant",
        "mask_wipe", "word_bounce", "letter_track",
    }
    valid_ramps = {"none", "fast_to_slow", "slow_to_fast", "beat_punch"}
    valid_slots = {"none", "broll", "phone_showcase", "phone_endcard", "split_3"}

    out: List[Dict[str, Any]] = []
    for s in scenes:
        item = dict(s)
        layout = str(item.get("layout") or "full").strip().lower()
        item["layout"] = layout if layout in valid_layouts else "full"
        tr_in = str(item.get("transition_in") or "hard_cut").strip().lower()
        item["transition_in"] = tr_in if tr_in in valid_tr_in else "hard_cut"
        tr_out = str(item.get("transition_out") or "none").strip().lower()
        item["transition_out"] = tr_out if tr_out in valid_tr_out else "none"
        mot = str(item.get("motion") or "ken_burns_in").strip().lower()
        item["motion"] = mot if mot in valid_motion else "ken_burns_in"
        ts = str(item.get("text_style") or "boxed_editorial").strip().lower()
        item["text_style"] = ts if ts in valid_ts else "boxed_editorial"
        tp = str(item.get("text_position") or "center").strip().lower()
        item["text_position"] = tp if tp in valid_tpos else "center"
        trv = str(item.get("text_reveal") or "typewriter_bar").strip().lower()
        item["text_reveal"] = trv if trv in valid_trev else "typewriter_bar"
        slot = str(item.get("media_slot") or "").strip().lower()
        if slot not in valid_slots:
            if item["layout"] == "black_title":
                slot = "none"
            elif item["layout"] == "split_3_horizontal" or "split" in slot:
                slot = "split_3"
            elif any(k in slot for k in ("end", "final", "outro", "poster", "card")):
                slot = "phone_endcard"
            elif item["layout"] == "phone_card" or any(k in slot for k in ("phone", "app", "ui", "feed", "screen", "mockup", "profile")):
                slot = "phone_showcase"
            elif any(k in slot for k in ("broll", "clip", "video", "shot", "sky", "campus", "scene", "bg")):
                slot = "broll"
            else:
                slot = "broll"
        item["media_slot"] = slot
        # Clamp per-scene numeric & speed-ramp fields safely too
        item["vignette_strength"] = max(0.0, min(1.0, _safe_float(item.get("vignette_strength"), 0.55)))
        item["shadow_fade_sec"] = max(0.0, min(5.0, _safe_float(item.get("shadow_fade_sec"), 0.0)))
        item["clip_start_sec"] = max(0.0, _safe_float(item.get("clip_start_sec"), 0.0))
        item["playback_rate"] = max(0.25, min(4.0, _safe_float(item.get("playback_rate"), 1.0)))
        ramp = str(item.get("speed_ramp") or "none").strip().lower()
        item["speed_ramp"] = ramp if ramp in valid_ramps else "none"
        item["focal_x"] = max(0.0, min(1.0, _safe_float(item.get("focal_x"), 0.5)))
        item["focal_y"] = max(0.0, min(1.0, _safe_float(item.get("focal_y"), 0.5)))
        item["text_behind_subject"] = bool(item.get("text_behind_subject", False))
        out.append(item)
    return out


def clone_style_from_video(
    video_path: Path,
    extracted_audio: Optional[Path],
    out_dir: Path,
    font_ids: List[str],
    lut_ids: List[str],
    style_name: str = "",
    community_fx_ids: Optional[List[str]] = None,
    overlay_ids: Optional[List[str]] = None,
    mlt_filter_ids: Optional[List[str]] = None,
    mlt_transition_ids: Optional[List[str]] = None,
) -> Tuple[StyleBlueprint, Path]:
    """Run full local 30fps CV + audio boom scan + Gemini native MP4 inspection -> StyleBlueprint JSON."""
    cv_tel = analyze_video_frames_cv(video_path)
    booms = detect_audio_booms(extracted_audio)
    fx_ids = list(community_fx_ids or [])
    raw = _call_gemini_video_cloner(video_path, cv_tel, booms, font_ids, lut_ids, community_fx_ids=fx_ids)

    raw_id = re.sub(r"[^a-z0-9_]+", "_", (style_name or raw.get("name") or video_path.stem).lower()).strip("_")[:36]
    style_id = raw_id or f"style_{uuid.uuid4().hex[:6]}"
    if raw.get("font_asset_id") not in font_ids:
        raw["font_asset_id"] = "font_anton_regular" if "font_anton_regular" in font_ids else ""
    if raw.get("lut_asset_id") not in lut_ids:
        raw["lut_asset_id"] = ""
    if overlay_ids is not None and raw.get("overlay_asset_id") not in overlay_ids:
        raw["overlay_asset_id"] = ""
    elif overlay_ids is None:
        raw["overlay_asset_id"] = str(raw.get("overlay_asset_id") or "")
    is_landscape = int(cv_tel.get("width") or 0) > int(cv_tel.get("height") or 0)
    if raw.get("recommended_template_id") not in {"trailer_hype", "viral_reel", "tech_explainer", "promo_card"}:
        raw["recommended_template_id"] = "tech_explainer" if is_landscape else "viral_reel"
    valid_fx = set(fx_ids)
    raw["community_template_refs"] = [
        str(x) for x in (raw.get("community_template_refs") or [])
        if str(x) in valid_fx
    ][:8]
    valid_mlt_f = set(mlt_filter_ids or [])
    valid_mlt_t = set(mlt_transition_ids or [])
    raw["mlt_filters"] = [str(x) for x in (raw.get("mlt_filters") or []) if str(x) in valid_mlt_f][:5] if valid_mlt_f else []
    raw["mlt_transitions"] = [str(x) for x in (raw.get("mlt_transitions") or []) if str(x) in valid_mlt_t][:5] if valid_mlt_t else []
    raw["scenes"] = _sanitize_scene_enums(_normalize_scenes(raw.get("scenes") or [], float(cv_tel["duration_sec"])))

    raw["style_id"] = style_id
    raw["name"] = style_name or str(raw.get("name") or style_id)
    raw["source_video"] = str(video_path)
    raw["extracted_audio"] = str(extracted_audio) if extracted_audio else ""
    raw["width"] = 1920 if is_landscape else 1080
    raw["height"] = 1080 if is_landscape else 1920
    raw["fps"] = float(cv_tel["fps"])
    raw["duration_sec"] = float(cv_tel["duration_sec"])
    raw["boom_hits_sec"] = booms
    raw["cv_summary"] = {
        "total_frames": cv_tel["total_frames"],
        "cut_count": cv_tel["cut_count"],
        "flash_events": cv_tel["flash_events"],
        "end_shadow_fade_sec": cv_tel["end_shadow_fade_sec"],
        "cv_tail_ratio": cv_tel.get("cv_tail_ratio", 1.0),
        "mean_vignette_strength": cv_tel["mean_vignette_strength"],
    }
    raw_end_fade = _safe_float(raw.get("end_shadow_fade_sec"), 0.0)
    cv_end_fade = _safe_float(cv_tel.get("end_shadow_fade_sec"), 0.0)
    cv_tail_ratio = _safe_float(cv_tel.get("cv_tail_ratio"), 1.0)
    raw["end_shadow_fade_sec"] = max(0.0, min(6.0, raw_end_fade))
    if raw_end_fade <= 0.0 and cv_end_fade > 0.0:
        raw["end_shadow_fade_sec"] = max(0.0, min(6.0, cv_end_fade))
    elif raw_end_fade > 0.6 and cv_end_fade == 0.0 and cv_tail_ratio >= 0.85:
        note = str(raw.get("analysis_notes") or "").strip()
        raw["analysis_notes"] = (
            f"{note} [CV check: no tail fade measured (ratio={cv_tail_ratio}); reset end_shadow_fade_sec from {raw_end_fade}s to 0.0s]"
        ).strip()
        raw["end_shadow_fade_sec"] = 0.0
        # Also clear hallucinated per-scene fade on the final scene so SceneStage doesn't render it
        if raw["scenes"]:
            last_sc = raw["scenes"][-1]
            if last_sc.get("transition_out") in ("shadow_fade", "fade_to_black"):
                last_sc["transition_out"] = "none"
            if _safe_float(last_sc.get("shadow_fade_sec"), 0.0) > 0.0:
                last_sc["shadow_fade_sec"] = 0.0

    bp = StyleBlueprint.model_validate(raw)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{bp.style_id}.json"
    out_file.write_text(bp.model_dump_json(indent=2), encoding="utf-8")
    return bp, out_file


_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}


def _build_media_thumbnail_b64(path: Path, max_side: int = 512) -> Tuple[Optional[str], int, int, str]:
    """Decode an image (or 25% frame of a video) into a compact JPEG base64 thumbnail + dimensions."""
    frame = None
    orig_w, orig_h = 0, 0
    if path.suffix.lower() in _VIDEO_EXTS:
        cap = cv2.VideoCapture(str(path))
        try:
            if not cap.isOpened():
                return None, 0, 0, "unknown"
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if total > 4:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * 0.25))
            ret, frm = cap.read()
            if ret and frm is not None:
                frame = frm
        finally:
            cap.release()
    else:
        frm = cv2.imread(str(path))
        if frm is not None:
            frame = frm

    if frame is None or frame.size == 0:
        return None, 0, 0, "unknown"
    orig_h, orig_w = int(frame.shape[0]), int(frame.shape[1])
    if orig_w > orig_h * 1.1:
        aspect = "landscape"
    elif orig_h > orig_w * 1.1:
        aspect = "portrait"
    else:
        aspect = "square"
    scale = min(1.0, float(max_side) / float(max(orig_w, orig_h)))
    if scale < 1.0:
        frame = cv2.resize(
            frame,
            (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
    if not ok:
        return None, orig_w, orig_h, aspect
    return base64.b64encode(buf.tobytes()).decode("ascii"), orig_w, orig_h, aspect


def match_media_and_copy_to_blueprint(
    bp: StyleBlueprint,
    media_paths: List[Path],
    brand_name: str = "",
    brand_handle: str = "",
    date_label: str = "",
    cta_text: str = "",
    goal: str = "",
) -> Dict[int, Dict[str, Any]]:
    """Use Gemini Vision on compact thumbnails of ANY uploaded media to match slots by visual content
    and rewrite scene copy for the new brand/goal while preserving the blueprint's exact rhythm & FX.
    """
    load_dotenv_file()
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key or not media_paths:
        return {}

    capped = list(media_paths[:12])
    parts: List[Dict[str, Any]] = []
    media_desc: List[str] = []
    for idx, mp in enumerate(capped):
        b64, w, h, aspect = _build_media_thumbnail_b64(mp)
        kind = "video" if mp.suffix.lower() in _VIDEO_EXTS else "image"
        media_desc.append(f"Media #{idx}: {mp.name} ({w}x{h} {aspect}, {kind})")
        if b64:
            parts.append({"text": f"[Media #{idx}: {mp.name} | {w}x{h} {aspect} | {kind}]"})
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})

    scenes_brief = [
        {
            "index": sc.index,
            "start_sec": sc.start_sec,
            "end_sec": sc.end_sec,
            "layout": sc.layout,
            "media_slot": sc.media_slot,
            "text_style": sc.text_style,
            "ghost_echo": sc.ghost_echo,
            "reference_top_header": sc.top_header,
            "reference_text": sc.sample_text,
        }
        for sc in bp.scenes
    ]
    prompt = (
        "You are an ELITE film director applying a cloned editing blueprint to BRAND-NEW uploaded media.\n"
        "INSPECT EVERY attached thumbnail carefully by its VISUAL CONTENT (do NOT rely on filenames!).\n\n"
        "Return ONLY strict JSON matching:\n"
        '{"scene_overrides": [{"index": int, "source_idx": int, "extra_indices": [int], '
        '"top_header": str, "caption": str, "has_baked_text": bool, "reason": str}]}\n\n'
        "CRITICAL RULES:\n"
        f"- Valid media indices: 0 to {len(capped) - 1} (or -1 for black_title scenes).\n"
        "- SLOTS (match by what you SEE in the thumbnail, NOT filenames):\n"
        "  * layout='black_title' -> source_idx=-1, extra_indices=[]\n"
        "  * layout='split_3_horizontal' or media_slot='split_3' -> pick 3 DISTINCT lifestyle/action/b-roll photos (avoid logos/text posters!) in extra_indices; set source_idx=extra_indices[0].\n"
        "  * media_slot='phone_showcase' -> prefer UI screenshots, app screens, or vertical product close-ups (avoid generic wide shots if a UI/product shot exists!).\n"
        "  * media_slot='phone_endcard' -> prefer logos, branded posters, launch cards, or strongest hero closing shot.\n"
        "  * media_slot='broll' / layout='full' -> pick clean lifestyle/action/environment shots; vary indices across cuts!\n"
        "- COPY REWRITING (strict):\n"
        "  * If brand_name or goal describes a NEW topic/brand, rewrite each non-empty reference_text AND reference_top_header to match the NEW brand/goal cleanly — keep the EXACT same punchy word count and '||' line breaks!\n"
        "  * NEVER leak old reference dates/brand names (like 'OCT 01 2026' or the reference's brand) when new brand/date/goal is supplied.\n"
        "  * If the chosen image already has prominent baked-in text/poster (has_baked_text=true) AND the scene is phone_endcard, keep caption super brief (e.g. date_label or cta_text) or '' so text doesn't clash.\n"
        "  * Avoid repeating the exact same slogan verbatim across back-to-back scenes; set caption='' on text-free b-roll cuts (text_style='none').\n\n"
        f"NEW BRAND CONTEXT:\n- brand_name: {brand_name or '(keep general)'}\n- brand_handle: {brand_handle or ''}\n"
        f"- date_label: {date_label or ''}\n- cta_text: {cta_text or ''}\n- goal: {goal or ''}\n\n"
        f"UPLOADED MEDIA:\n" + "\n".join(media_desc) + "\n\n"
        f"BLUEPRINT SCENES TO FILL:\n{json.dumps(scenes_brief, indent=2)}"
    )
    parts.append({"text": prompt})

    last_err = ""
    for model_name in CLONER_MODELS:
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {
                        "temperature": 0.15,
                        "responseMimeType": "application/json",
                    },
                },
                timeout=45,
            )
            if resp.status_code != 200:
                last_err = f"{model_name} HTTP {resp.status_code}: {redact_secrets(resp.text[:180])}"
                continue
            candidates = resp.json().get("candidates") or []
            if not candidates:
                last_err = f"{model_name}: empty candidates"
                continue
            c_parts = (candidates[0].get("content") or {}).get("parts") or []
            raw_text = "".join(str(p.get("text") or "") for p in c_parts)
            parsed = _parse_json_response(raw_text)
            overrides: Dict[int, Dict[str, Any]] = {}
            n_media = len(capped)
            for ov in (parsed.get("scene_overrides") or []):
                if not isinstance(ov, dict):
                    continue
                try:
                    sc_i = int(ov.get("index"))
                except (TypeError, ValueError):
                    continue
                raw_si = ov.get("source_idx")
                try:
                    si = int(raw_si) if raw_si is not None else -1
                except (TypeError, ValueError):
                    si = -1
                if not (0 <= si < n_media):
                    si = -1
                ex_valid: List[int] = []
                for ex in (ov.get("extra_indices") or []):
                    try:
                        ei = int(ex)
                    except (TypeError, ValueError):
                        continue
                    if 0 <= ei < n_media and ei not in ex_valid:
                        ex_valid.append(ei)
                    if len(ex_valid) >= 3:
                        break
                overrides[sc_i] = {
                    "source_idx": si,
                    "extra_indices": ex_valid,
                    "top_header": ov.get("top_header"),
                    "caption": ov.get("caption"),
                    "has_baked_text": bool(ov.get("has_baked_text", False)),
                    "reason": str(ov.get("reason") or "")[:120],
                }
            return overrides
        except Exception as exc:
            last_err = f"{model_name}: {redact_secrets(str(exc))}"
            continue
    raise RuntimeError(f"Vision media matching failed: {last_err}")
