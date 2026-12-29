"""
EZAN Motion Generator — Gemini-Only Cloud Video Generation Bridge (Gemini Omni 1.2 Flash).

Implements the two-AI pipeline:
  1. AI #1 (EZAN Director — Gemini text/vision) analyzes an EditPlan and emits
     `motion_clip_request` specs ONLY for hero scenes that benefit from real 3D/cinematic motion.
  2. AI #2 (Gemini Omni 1.2 Flash via `/v1beta/interactions`) takes the reference image + prompt
     and generates a real 3–15s MP4 clip, cached locally in `data/video_studio/generated_clips/`.
  3. Remotion drops the trimmed MP4 clip right into the timeline (`kind="video"`), preserving
     beats, LUT, typography, transitions, and original soundtrack.

Uses ONLY `GEMINI_API_KEY` (passed via `x-goog-api-key` header, never URL query string).
When the key is on Free Tier (`limit: 0`), returns a structured `quota_blocked` status so EZAN
falls back gracefully to the 2.5D cutout/anchor-orbit engine without crashing.
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

from core.llm_providers import load_dotenv_file
from core.security import redact_secrets

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_FILES_HOST = "generativelanguage.googleapis.com"
DEFAULT_VIDEO_MODEL = "gemini-omni-1.2-flash"
VIDEO_MODEL_FALLBACKS = ("gemini-omni-1.2-flash", "gemini-omni-1.1-flash", "gemini-omni-flash-preview")
DIRECTOR_MODEL_FALLBACKS = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")

VALID_RESOLUTIONS = {"360p", "720p", "1080p", "4k"}
VALID_ASPECT_RATIOS = {"9:16", "16:9", "1:1", "4:5", "5:4"}
VALID_SHOT_TYPES = {
    "3d_orbit",
    "dolly_in",
    "dolly_out",
    "headlight_ignition",
    "turntable",
    "light_sweep",
    "atmospheric_drift",
    "speed_ramp_push",
}
_IMAGE_MIMES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
_MAX_IMAGE_BYTES = 12 * 1024 * 1024
_MAX_VIDEO_DOWNLOAD_BYTES = 120 * 1024 * 1024


def _clamp_duration(sec: float) -> int:
    """Gemini Omni 1.2 Flash supports integer durations from 3s to 15s."""
    try:
        val = int(round(float(sec)))
    except Exception:
        val = 3
    return max(3, min(15, val))


def _image_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _IMAGE_MIMES:
        return _IMAGE_MIMES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed and guessed.startswith("image/"):
        return guessed
    return "image/jpeg"


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return text


def _cache_key(
    model: str,
    prompt: str,
    image_bytes: bytes,
    duration_s: int,
    resolution: str,
    aspect_ratio: str,
) -> str:
    h = hashlib.sha256()
    h.update(model.encode("utf-8"))
    h.update(b"\x00")
    h.update(prompt.strip().encode("utf-8"))
    h.update(b"\x00")
    h.update(f"{duration_s}|{resolution}|{aspect_ratio}".encode("utf-8"))
    h.update(b"\x00")
    h.update(image_bytes)
    return h.hexdigest()[:20]


def _is_allowed_google_uri(uri: str) -> bool:
    try:
        parsed = urlparse((uri or "").strip())
    except Exception:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "").lower() == GEMINI_FILES_HOST


def _extract_video_payload(data: Dict[str, Any]) -> Dict[str, str]:
    """Extract inline base64 video data or a Gemini Files URI from an Interaction response."""
    if not isinstance(data, dict):
        return {}

    # Direct top-level `output_video`
    ov = data.get("output_video")
    if isinstance(ov, dict):
        if isinstance(ov.get("data"), str) and ov["data"].strip():
            return {"b64": ov["data"].strip()}
        if isinstance(ov.get("uri"), str) and ov["uri"].strip():
            return {"uri": ov["uri"].strip()}
        file_obj = ov.get("file")
        if isinstance(file_obj, dict) and isinstance(file_obj.get("uri"), str):
            return {"uri": file_obj["uri"].strip()}

    # List-based `outputs` array
    for item in data.get("outputs") or []:
        if not isinstance(item, dict):
            continue
        itype = str(item.get("type") or "").lower()
        mime = str(item.get("mime_type") or item.get("mimeType") or "").lower()
        if itype == "video" or mime.startswith("video/"):
            if isinstance(item.get("data"), str) and item["data"].strip():
                return {"b64": item["data"].strip()}
            if isinstance(item.get("uri"), str) and item["uri"].strip():
                return {"uri": item["uri"].strip()}
            fobj = item.get("file")
            if isinstance(fobj, dict):
                if isinstance(fobj.get("uri"), str) and fobj["uri"].strip():
                    return {"uri": fobj["uri"].strip()}
                if isinstance(fobj.get("name"), str) and fobj["name"].strip().startswith("files/"):
                    return {"uri": f"https://{GEMINI_FILES_HOST}/v1beta/{fobj['name'].strip()}?alt=media"}
        if isinstance(item.get("video"), dict):
            vd = item["video"]
            if isinstance(vd.get("data"), str) and vd["data"].strip():
                return {"b64": vd["data"].strip()}
            if isinstance(vd.get("uri"), str) and vd["uri"].strip():
                return {"uri": vd["uri"].strip()}

    return {}


def _download_google_video(uri: str, api_key: str, dest: Path, timeout_sec: int = 120) -> None:
    if not _is_allowed_google_uri(uri):
        raise ValueError(f"Blocked untrusted video download URI host: {uri[:120]}")
    with requests.get(
        uri,
        headers={"x-goog-api-key": api_key},
        stream=True,
        timeout=timeout_sec,
        allow_redirects=False,
    ) as resp:
        resp.raise_for_status()
        total = 0
        tmp = dest.with_suffix(".part")
        try:
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _MAX_VIDEO_DOWNLOAD_BYTES:
                        raise ValueError("Generated video exceeded maximum allowed download size.")
                    fh.write(chunk)
            if total == 0:
                raise ValueError("Downloaded video file was empty.")
            shutil.move(str(tmp), str(dest))
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)


def trim_generated_clip(src_mp4: Path, out_mp4: Path, target_sec: float) -> Path:
    """Trim a generated clip cleanly to match a shorter timeline scene duration."""
    src_p = Path(src_mp4)
    out_p = Path(out_mp4)
    dur = max(0.3, float(target_sec))
    out_p.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(src_p),
        "-t", f"{dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-an",
        str(out_p),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, shell=False)
    if proc.returncode != 0 or not out_p.is_file() or out_p.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg trim failed: {redact_secrets((proc.stderr or proc.stdout or '')[:300])}")
    return out_p


def generate_motion_clip(
    prompt: str,
    out_dir: Path,
    image_path: Optional[Path] = None,
    duration_sec: float = 3.0,
    resolution: str = "720p",
    aspect_ratio: str = "9:16",
    model: str = "",
    background: bool = True,
    poll_interval_sec: float = 4.0,
    timeout_sec: int = 240,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Generate a real 3–15s MP4 video clip using Gemini Omni 1.2 Flash (`/v1beta/interactions`).

    Returns a structured dict:
      - ok (bool)
      - status: "completed" | "cached" | "quota_blocked" | "missing_key" | "error"
      - path (str): local MP4 path on success
      - model (str)
      - duration_sec (int)
      - resolution (str)
      - aspect_ratio (str)
      - cached (bool)
      - message (str): concise human-readable status / redacted error
    """
    load_dotenv_file()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "status": "error", "path": "", "message": "Prompt is required for motion generation."}
    if not api_key:
        return {"ok": False, "status": "missing_key", "path": "", "message": "GEMINI_API_KEY is not set in .env."}

    selected_model = (model or os.environ.get("EZAN_GEMINI_VIDEO_MODEL") or DEFAULT_VIDEO_MODEL).strip()
    dur_s = _clamp_duration(duration_sec)
    res = resolution.strip().lower() if resolution and resolution.strip().lower() in VALID_RESOLUTIONS else "720p"
    ar = aspect_ratio.strip() if aspect_ratio and aspect_ratio.strip() in VALID_ASPECT_RATIOS else "9:16"

    image_bytes = b""
    image_mime = "image/jpeg"
    if image_path is not None:
        img_p = Path(image_path)
        if not img_p.is_file():
            return {"ok": False, "status": "error", "path": "", "message": f"Reference image not found: {img_p}"}
        image_bytes = img_p.read_bytes()
        if len(image_bytes) > _MAX_IMAGE_BYTES:
            return {"ok": False, "status": "error", "path": "", "message": "Reference image exceeds 12 MB limit."}
        image_mime = _image_mime(img_p)

    out_d = Path(out_dir)
    out_d.mkdir(parents=True, exist_ok=True)
    key_hash = _cache_key(selected_model, clean_prompt, image_bytes, dur_s, res, ar)
    cached_mp4 = out_d / f"omni_{key_hash}.mp4"
    if use_cache and cached_mp4.is_file() and cached_mp4.stat().st_size > 1024:
        return {
            "ok": True,
            "status": "cached",
            "path": str(cached_mp4),
            "model": selected_model,
            "duration_sec": dur_s,
            "resolution": res,
            "aspect_ratio": ar,
            "cached": True,
            "message": f"Reused cached Gemini Omni clip ({cached_mp4.stat().st_size // 1024} KB).",
        }

    input_blocks: List[Dict[str, Any]] = []
    if image_bytes:
        input_blocks.append({
            "type": "image",
            "data": base64.b64encode(image_bytes).decode("ascii"),
            "mime_type": image_mime,
        })
    input_blocks.append({"type": "text", "text": clean_prompt})

    payload: Dict[str, Any] = {
        "model": selected_model,
        "input": input_blocks,
        "response_format": {
            "type": "video",
            "duration": f"{dur_s}s",
            "resolution": res,
            "aspect_ratio": ar,
        },
    }
    if background:
        payload["background"] = True

    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    try:
        resp = requests.post(
            GEMINI_INTERACTIONS_URL,
            headers=headers,
            json=payload,
            timeout=min(180, max(30, timeout_sec)),
        )
    except Exception as exc:
        return {
            "ok": False,
            "status": "error",
            "path": "",
            "model": selected_model,
            "message": f"Gemini Omni request failed: {redact_secrets(str(exc))}",
        }

    if resp.status_code == 429:
        detail = redact_secrets((resp.text or "")[:350])
        is_free_tier = "free tier" in detail.lower() or "limit: 0" in detail.lower()
        return {
            "ok": False,
            "status": "quota_blocked",
            "path": "",
            "model": selected_model,
            "duration_sec": dur_s,
            "resolution": res,
            "aspect_ratio": ar,
            "cached": False,
            "message": (
                f"Gemini Omni '{selected_model}' is unavailable on the Free Tier (limit: 0). "
                "Upgrade your Gemini API billing tier at https://aistudio.google.com/rate-limit to enable live video generation."
                if is_free_tier
                else f"Gemini Omni rate limited (HTTP 429): {detail}"
            ),
        }

    if resp.status_code >= 400:
        return {
            "ok": False,
            "status": "error",
            "path": "",
            "model": selected_model,
            "message": f"Gemini Omni HTTP {resp.status_code}: {redact_secrets((resp.text or '')[:350])}",
        }

    try:
        data = resp.json()
    except Exception as exc:
        return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": f"Invalid JSON response: {exc}"}

    # Async background polling when API returns `in_progress`
    deadline = time.monotonic() + max(15, timeout_sec)
    while str(data.get("status") or "").lower() in {"in_progress", "queued", "running", "pending"}:
        if time.monotonic() >= deadline:
            return {
                "ok": False,
                "status": "error",
                "path": "",
                "model": selected_model,
                "message": f"Timed out waiting for Gemini Omni clip after {timeout_sec}s.",
            }
        inter_id = str(data.get("id") or data.get("name") or "").strip()
        if not inter_id:
            return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": "Interaction is in_progress but returned no id/name to poll."}
        poll_path = inter_id if inter_id.startswith("interactions/") else f"interactions/{inter_id}"
        poll_url = f"https://{GEMINI_FILES_HOST}/v1beta/{poll_path.lstrip('/')}"
        time.sleep(max(0.05, float(poll_interval_sec)))
        try:
            pr = requests.get(poll_url, headers={"x-goog-api-key": api_key}, timeout=30)
            if pr.status_code >= 400:
                return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": f"Polling failed HTTP {pr.status_code}: {redact_secrets((pr.text or '')[:260])}"}
            data = pr.json()
        except Exception as exc:
            return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": f"Polling error: {redact_secrets(str(exc))}"}

    final_status = str(data.get("status") or "completed").lower()
    if final_status in {"failed", "error", "cancelled", "canceled"}:
        return {
            "ok": False,
            "status": "error",
            "path": "",
            "model": selected_model,
            "message": f"Gemini Omni interaction ended with status '{final_status}': {redact_secrets(json.dumps(data.get('error') or '')[:260])}",
        }

    vid_payload = _extract_video_payload(data)
    if vid_payload.get("b64"):
        try:
            raw_bytes = base64.b64decode(vid_payload["b64"], validate=False)
            if len(raw_bytes) < 512:
                return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": "Decoded base64 video payload is too small."}
            cached_mp4.write_bytes(raw_bytes)
        except Exception as exc:
            return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": f"Failed to decode video base64: {exc}"}
    elif vid_payload.get("uri"):
        try:
            _download_google_video(vid_payload["uri"], api_key=api_key, dest=cached_mp4, timeout_sec=min(180, max(30, timeout_sec)))
        except Exception as exc:
            return {"ok": False, "status": "error", "path": "", "model": selected_model, "message": f"Failed to download generated video: {redact_secrets(str(exc))}"}
    else:
        return {
            "ok": False,
            "status": "error",
            "path": "",
            "model": selected_model,
            "message": f"Gemini Omni response contained no video payload (keys: {sorted(data.keys())}).",
        }

    return {
        "ok": True,
        "status": "completed",
        "path": str(cached_mp4),
        "model": selected_model,
        "duration_sec": dur_s,
        "resolution": res,
        "aspect_ratio": ar,
        "cached": False,
        "message": f"Generated {dur_s}s {res} clip via {selected_model} ({cached_mp4.stat().st_size // 1024} KB).",
    }


def plan_hero_motion_requests(
    scenes: List[Dict[str, Any]],
    goal: str = "",
    max_clips: int = 2,
    resolution: str = "720p",
    aspect_ratio: str = "9:16",
) -> List[Dict[str, Any]]:
    """Ask Gemini Director which 1–N image scenes truly benefit from AI-generated 3D motion clips.

    Returns a validated list of dicts:
      {scene_index, shot_type, prompt, duration_sec, resolution, aspect_ratio, reason}
    """
    load_dotenv_file()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not scenes:
        return []

    candidates = []
    for idx, sc in enumerate(scenes):
        if str(sc.get("kind") or "") != "image":
            continue
        src = str(sc.get("source") or "")
        if not src or not Path(src).is_file():
            continue
        st = float(sc.get("start_sec") or 0.0)
        en = float(sc.get("end_sec") or (st + 3.0))
        candidates.append({
            "scene_index": idx,
            "label": str(sc.get("label") or ""),
            "caption": str(sc.get("caption") or ""),
            "duration_sec": round(max(1.0, en - st), 2),
            "filename": Path(src).name,
        })
    if not candidates:
        return []

    cap = max(1, min(4, int(max_clips)))
    res = resolution.strip().lower() if resolution and resolution.strip().lower() in VALID_RESOLUTIONS else "720p"
    ar = aspect_ratio.strip() if aspect_ratio and aspect_ratio.strip() in VALID_ASPECT_RATIOS else "9:16"
    prompt = (
        "You are an expert commercial video director deciding which still-image scenes truly deserve "
        "an AI-generated 3D-style video clip (via Gemini Omni) instead of standard Ken Burns zoom.\n"
        f"Select AT MOST {cap} hero scenes (return [] if none genuinely need generated motion).\n"
        "Preserve brand logos, license plates, and subject identity — ask for smooth, controlled cinema camera moves "
        "(subtle 3D arc, dolly push-in, rim light sweep, headlight ignition, atmospheric mist) rather than chaotic 360 spins.\n"
        f"Edit goal: {goal or 'High-impact cinematic showcase'}\n"
        f"Image scenes: {json.dumps(candidates)}\n"
        f"Allowed shot_type values: {sorted(VALID_SHOT_TYPES)}\n"
        "Respond ONLY with a JSON array of objects:\n"
        '[{"scene_index": 0, "shot_type": "3d_orbit", "prompt": "...", "duration_sec": 3, "reason": "..."}]'
    )

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.25, "responseMimeType": "application/json"},
    }
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    valid_indices = {c["scene_index"] for c in candidates}

    for m_name in DIRECTOR_MODEL_FALLBACKS:
        url = f"https://{GEMINI_FILES_HOST}/v1beta/models/{m_name}:generateContent"
        try:
            r = requests.post(url, headers=headers, json=body, timeout=30)
            if r.status_code != 200:
                continue
            cand_list = (r.json().get("candidates") or [])
            if not cand_list:
                continue
            txt = "".join(p.get("text", "") for p in (cand_list[0].get("content", {}).get("parts") or []))
            parsed = json.loads(_strip_json_fences(txt))
            if not isinstance(parsed, list):
                continue
            out: List[Dict[str, Any]] = []
            seen = set()
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                try:
                    sidx = int(item.get("scene_index"))
                except Exception:
                    continue
                if sidx not in valid_indices or sidx in seen:
                    continue
                shot_prompt = str(item.get("prompt") or "").strip()
                if not shot_prompt:
                    continue
                seen.add(sidx)
                stype = str(item.get("shot_type") or "3d_orbit").strip().lower()
                if stype not in VALID_SHOT_TYPES:
                    stype = "3d_orbit"
                out.append({
                    "scene_index": sidx,
                    "shot_type": stype,
                    "prompt": shot_prompt[:600],
                    "duration_sec": _clamp_duration(item.get("duration_sec", 3)),
                    "resolution": res,
                    "aspect_ratio": ar,
                    "reason": str(item.get("reason") or "")[:240],
                })
                if len(out) >= cap:
                    break
            return out
        except Exception:
            continue
    return []
