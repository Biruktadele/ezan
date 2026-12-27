"""
AI Video Studio Orchestrator for EZAN (Option C: FFmpeg + Gemini Planner + Kdenlive + Remotion).

Pipeline:
  1. Local Proxy & Transcript (`prepare_proxy`):
       FFmpeg generates a lightweight 360p proxy + `faster-whisper` (CPU int8)
       produces a timestamped transcript JSON (fast, private, free).
  2. Gemini AI Video Planner (`plan_edit`):
       Sends proxy metadata + transcript + `assets/manifest.json` + available
       templates to Gemini (`gemini-3-flash-preview`, fallback `gemini-3.5-flash-lite`)
       and validates the returned JSON Edit Plan strictly with Pydantic.
  3. Asset & Template Library (`list_assets`, `add_asset`, `list_templates`):
       Structured manifest with type/mood/duration/license tags so the AI picks
       only real, registered assets.
  4. Live Preview #1 — Kdenlive MLT XML (`build_kdenlive`, `open_kdenlive`):
       Compiles any validated Edit Plan into a real multi-track `.kdenlive` XML
       project and launches Kdenlive live so Biruk watches & tweaks every track.
  5. Live Preview #2 — Remotion Studio (`sync_remotion_plan`, `open_remotion_studio`):
       Writes the active Edit Plan to `video_studio/remotion/src/active_plan.json`
       so Remotion Studio hot-reloads animated Reels/TikTok/Promo templates LIVE!

Security:
  - Strictly `shell=False` for every subprocess call.
  - Validates all local media/asset paths via `validate_file_path` (blocks .env/.session/keys).
  - Never overwrites source footage.
  - Secrets masked in all outputs and errors.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import requests
from pydantic import BaseModel, Field

from config import BASE_DIR, DATA_DIR
from core.llm_providers import load_dotenv_file
from core.security import clamp_int, redact_secrets, validate_file_path

STUDIO_DATA_DIR = DATA_DIR / "video_studio"
ASSETS_DIR = STUDIO_DATA_DIR / "assets"
ASSET_FILES_DIR = ASSETS_DIR / "files"
MANIFEST_PATH = ASSETS_DIR / "manifest.json"
PROXIES_DIR = STUDIO_DATA_DIR / "proxies"
PLANS_DIR = STUDIO_DATA_DIR / "plans"
KDENLIVE_DIR = STUDIO_DATA_DIR / "kdenlive"
RENDERS_DIR = STUDIO_DATA_DIR / "renders"
REMOTION_DIR = BASE_DIR / "video_studio" / "remotion"
REMOTION_ACTIVE_PLAN = REMOTION_DIR / "src" / "active_plan.json"

PLANNER_MODELS = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
_ALLOWED_MEDIA_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".mp3", ".wav", ".m4a", ".png", ".jpg", ".jpeg", ".cube"}
_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")

TEMPLATES: Dict[str, Dict[str, Any]] = {
    "viral_reel": {
        "id": "viral_reel",
        "name": "Viral Reel / TikTok",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "best_for": "Short vertical reels, TikToks, hooks, bold animated captions, fast cuts.",
        "composition_id": "ViralReel",
    },
    "tech_explainer": {
        "id": "tech_explainer",
        "name": "Tech Explainer",
        "aspect": "16:9",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "best_for": "YouTube tutorials, demos, software walkthroughs, lower-thirds & clean captions.",
        "composition_id": "TechExplainer",
    },
    "promo_card": {
        "id": "promo_card",
        "name": "Branded Promo Card",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "best_for": "Product launches (e.g. ASTU Connect / EZAN), kinetic headlines, badge & CTA.",
        "composition_id": "PromoCard",
    },
    "trailer_hype": {
        "id": "trailer_hype",
        "name": "Trailer Hype (Boxed Editorial)",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "best_for": "High-contrast teaser trailers: white+crimson boxed reveals, 3-panel split-screen, teal phone showcase, cream flash wipe, ghosted date end card.",
        "composition_id": "TrailerHype",
    },
}


class EditClip(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    label: str = "clip"
    zoom: float = Field(default=1.0, ge=1.0, le=1.5)


class CaptionItem(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    text: str


class SfxCue(BaseModel):
    at_sec: float = Field(ge=0.0)
    asset_id: str
    note: str = ""


class StoryboardScene(BaseModel):
    kind: Literal["video", "image", "text_card"] = "text_card"
    source: str = ""
    extra_sources: List[str] = Field(default_factory=list)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    motion: Literal["ken_burns_in", "ken_burns_out", "pan_left", "pan_right", "static"] = "ken_burns_in"
    layout: Literal["full", "split_3_horizontal", "black_title", "phone_card"] = "full"
    transition: Literal["none", "dissolve", "hard_cut", "flash_white", "flash_cream", "slide_left", "zoom_blur", "fade_from_black"] = "dissolve"
    transition_out: Literal["none", "dissolve", "hard_cut", "flash_white", "flash_cream", "fade_to_black", "shadow_fade"] = "none"
    text_style: Literal["auto", "none", "boxed_editorial", "minimal_clean", "glitch_punch", "centered_bold"] = "auto"
    accent_last_word: bool = True
    top_header: str = ""
    vignette_strength: float = Field(default=0.55, ge=0.0, le=1.0)
    shadow_fade_sec: float = Field(default=0.0, ge=0.0, le=5.0)
    bg_color: str = ""
    glow_color: str = ""
    ghost_echo: bool = False
    label: str = ""
    caption: str = ""


COMMUNITY_TEMPLATES_DIR = STUDIO_DATA_DIR / "community_templates"
_SKIP_TEMPLATE_STEMS = {"root", "index", "render", "fx", "utils", "types", "constants", "theme", "config", "helper", "helpers"}
_MLT_CACHE: Dict[str, List[str]] = {}
_CURATED_MLT_FILTERS = (
    "vignette", "lift_gamma_gain", "brightness", "gamma", "saturation", "invert",
    "box_blur", "charcoal", "mirror", "crop", "greyscale", "chroma", "chroma_hold",
    "gradientmap", "hslprimaries", "hslrange", "obscure", "pillar_echo", "dynamictext",
    "dynamic_loudness", "volume", "avfilter.unsharp", "avfilter.eq",
    "avfilter.vignette", "avfilter.gblur", "avfilter.colortemperature", "avfilter.chromashift",
    "avfilter.curves", "avfilter.colorbalance", "avfilter.noise", "avfilter.lut3d",
    "frei0r.vignette", "frei0r.glow", "frei0r.coloradj_RGB", "frei0r.rgbparade",
    "frei0r.pixeliz0r", "frei0r.cartoon", "frei0r.glitch0r", "frei0r.rgbnoise",
    "frei0r.lenscorrection", "frei0r.sharpness", "frei0r.softglow", "frei0r.saturat0r",
)


def _categorize_template(stem: str) -> str:
    s = stem.lower()
    if any(k in s for k in ("transition", "wipe", "dissolve", "fade", "push", "zoom-through", "flip", "burn", "ink-spread", "mosaic")):
        return "transition"
    if any(k in s for k in ("logo", "brand", "reveal")):
        return "logo"
    if any(k in s for k in ("chart", "graph", "gauge", "candlestick", "counter", "countdown", "stat", "bar", "area", "line", "racing")):
        return "chart"
    if any(k in s for k in ("lower-third", "end-card", "title", "card", "badge", "quote", "caption")):
        return "lower_third"
    if any(k in s for k in ("gallery", "carousel", "grid", "masonry", "picture-in-picture", "parallax", "pan", "split")):
        return "gallery"
    if any(k in s for k in ("glitch", "neon", "shake", "particle", "starfield", "wave", "smoke", "spark", "blur", "gradient", "loop")):
        return "overlay_fx"
    if any(k in s for k in ("text", "word", "headline", "typewriter", "scramble", "bubble", "kinetic", "bounce", "highlight", "brush", "eye")):
        return "text"
    return "layout"


def discover_community_templates(community_dir: Path = COMMUNITY_TEMPLATES_DIR) -> List[Dict[str, str]]:
    """Scan all cloned community Remotion .tsx templates & effects (no hardcoded cap)."""
    if not community_dir.is_dir():
        return []
    found: List[Dict[str, str]] = []
    seen_ids: set[str] = set()
    for path in sorted(community_dir.rglob("*.tsx")):
        stem = path.stem.strip()
        if stem.lower() in _SKIP_TEMPLATE_STEMS or stem.lower().endswith(".test"):
            continue
        parts = path.relative_to(community_dir).parts
        source = parts[0] if parts else "community"
        slug = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", stem).lower()
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-")
        if not slug:
            continue
        tid = slug if slug not in seen_ids else f"{slug}-{_safe_id(source, 'c')}"
        if tid in seen_ids:
            continue
        seen_ids.add(tid)
        found.append({
            "id": tid,
            "name": stem,
            "source": source,
            "category": _categorize_template(slug),
            "path": str(path),
        })
    return found


def _query_melt_list(kind: str) -> List[str]:
    if kind in _MLT_CACHE:
        return _MLT_CACHE[kind]
    if not shutil.which("melt"):
        _MLT_CACHE[kind] = []
        return []
    try:
        proc = subprocess.run(
            ["melt", "-query", kind],
            capture_output=True, text=True, timeout=8, shell=False,
        )
        items: List[str] = []
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                m = re.match(r"^\s*-\s+([A-Za-z0-9_.:-]+)\s*$", line)
                if m:
                    items.append(m.group(1))
        # Deduplicate while preserving order
        deduped = list(dict.fromkeys(items))
        _MLT_CACHE[kind] = deduped
        return deduped
    except Exception:
        _MLT_CACHE[kind] = []
        return []


def discover_mlt_effects() -> Dict[str, List[str]]:
    """Return all installed Kdenlive/MLT filters and transitions."""
    return {
        "filters": _query_melt_list("filters"),
        "transitions": _query_melt_list("transitions"),
    }


def _compact_community_catalog(templates: List[Dict[str, str]]) -> Dict[str, List[str]]:
    grouped: Dict[str, List[str]] = {}
    for t in templates:
        grouped.setdefault(t["category"], []).append(t["id"])
    return grouped


def _curated_installed_mlt(filters: List[str]) -> List[str]:
    fset = set(filters)
    picked = [f for f in dict.fromkeys(_CURATED_MLT_FILTERS) if f in fset]
    return picked if picked else filters[:40]


class EditPlan(BaseModel):
    plan_id: str
    title: str
    template_id: Literal["viral_reel", "tech_explainer", "promo_card", "trailer_hype"] = "viral_reel"
    source_video: str = ""
    input_images: List[str] = Field(default_factory=list)
    proxy_video: str = ""
    headline: str = ""
    subheadline: str = ""
    cta_text: str = ""
    accent_color: str = "#00E5FF"
    duration_sec: float = Field(default=15.0, gt=0.0, le=3600.0)
    clips: List[EditClip] = Field(default_factory=list)
    scenes: List[StoryboardScene] = Field(default_factory=list)
    captions: List[CaptionItem] = Field(default_factory=list)
    sfx_cues: List[SfxCue] = Field(default_factory=list)
    music_asset_id: str = ""
    font_asset_id: str = ""
    lut_asset_id: str = ""
    overlay_asset_id: str = ""
    community_template_refs: List[str] = Field(default_factory=list)
    mlt_filters: List[str] = Field(default_factory=list)
    mlt_transitions: List[str] = Field(default_factory=list)
    text_style: Literal["minimal_clean", "boxed_editorial", "glitch_punch", "centered_bold"] = "minimal_clean"
    brand_name: str = ""
    brand_handle: str = ""
    date_label: str = ""
    has_voiceover: bool = False
    external_audio_path: str = ""
    mute_internal_audio: bool = False
    bar_bg_hex: str = "#FFFFFF"
    bar_text_hex: str = "#060606"
    glow_hex: str = "#0E3E4A"
    global_vignette: float = Field(default=0.55, ge=0.0, le=1.0)
    end_shadow_fade_sec: float = Field(default=0.0, ge=0.0, le=6.0)
    effect_notes: str = ""
    parent_plan_id: str = ""
    revision_notes: str = ""
    rendered_video: str = ""
    rationale: str = ""


def _safe_id(raw: str, fallback: str = "item") -> str:
    cleaned = _SAFE_ID_RE.sub("_", str(raw or "").strip()).strip("_")
    return cleaned[:48] or fallback


def _fmt_tc(seconds: float) -> str:
    s = max(0.0, float(seconds))
    hrs = int(s // 3600)
    mins = int((s % 3600) // 60)
    secs = s % 60
    return f"{hrs:02d}:{mins:02d}:{secs:06.3f}"


def probe_duration_sec(video_path: Path) -> float:
    """Return video duration in seconds via ffprobe (fallback 15.0)."""
    if not shutil.which("ffprobe"):
        return 15.0
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True, text=True, timeout=15, shell=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return max(0.5, round(float(proc.stdout.strip()), 2))
    except Exception:
        pass
    return 15.0


def build_kdenlive_xml(plan: EditPlan, out_path: Path, asset_map: Optional[Dict[str, Dict[str, Any]]] = None) -> Path:
    """Compile a validated EditPlan into a valid multi-track MLT/.kdenlive XML project.

    All <producer> elements are strictly declared BEFORE any <playlist> that
    references them, and a valid <playlist id='main_bin'> is included so
    Kdenlive opens cleanly with video, image, overlay, caption, music & SFX tracks.
    """
    assets = asset_map or {}
    tpl = TEMPLATES[plan.template_id]
    fps = int(tpl["fps"])
    total_frames = max(fps, int(round(plan.duration_sec * fps)))
    last_frame = total_frames - 1

    mlt = ET.Element("mlt", {
        "LC_NUMERIC": "C",
        "version": "7.22.0",
        "title": plan.title,
        "producer": "main_bin",
    })
    ET.SubElement(mlt, "profile", {
        "description": f"EZAN {tpl['name']} ({tpl['aspect']})",
        "width": str(tpl["width"]),
        "height": str(tpl["height"]),
        "progressive": "1",
        "sample_aspect_num": "1",
        "sample_aspect_den": "1",
        "display_aspect_num": str(tpl["width"]),
        "display_aspect_den": str(tpl["height"]),
        "frame_rate_num": str(fps),
        "frame_rate_den": "1",
        "colorspace": "709",
    })

    # 1. Declare ALL producers first (MLT strict declaration order!)
    bin_refs: List[str] = []

    bg = ET.SubElement(mlt, "producer", {"id": "bg_slate", "in": "0", "out": str(last_frame)})
    ET.SubElement(bg, "property", {"name": "resource"}).text = "#06101c"
    ET.SubElement(bg, "property", {"name": "mlt_service"}).text = "color"

    src_id = "producer_src"
    if plan.source_video and not plan.scenes:
        p = ET.SubElement(mlt, "producer", {"id": src_id, "in": "0", "out": str(last_frame)})
        ET.SubElement(p, "property", {"name": "resource"}).text = plan.source_video
        ET.SubElement(p, "property", {"name": "kdenlive:clipname"}).text = Path(plan.source_video).name
        bin_refs.append(src_id)

    video_entries: List[Tuple[str, int, int, str]] = []
    if plan.scenes:
        for idx, sc in enumerate(plan.scenes):
            in_f = max(0, int(round(sc.start_sec * fps)))
            out_f = max(in_f + 1, int(round(sc.end_sec * fps)) - 1)
            seg_len = out_f - in_f
            if sc.kind == "video" and sc.source:
                vp_id = f"scene_vid_{idx}"
                vp = ET.SubElement(mlt, "producer", {"id": vp_id, "in": "0", "out": str(max(last_frame, out_f))})
                ET.SubElement(vp, "property", {"name": "resource"}).text = sc.source
                ET.SubElement(vp, "property", {"name": "kdenlive:clipname"}).text = Path(sc.source).name
                bin_refs.append(vp_id)
                video_entries.append((vp_id, in_f, out_f, f"{sc.label} [{sc.motion}]".strip()))
            elif sc.kind == "image" and sc.source:
                ip_id = f"scene_img_{idx}"
                ip = ET.SubElement(mlt, "producer", {"id": ip_id, "in": "0", "out": str(seg_len)})
                ET.SubElement(ip, "property", {"name": "resource"}).text = sc.source
                ET.SubElement(ip, "property", {"name": "mlt_service"}).text = "qimage"
                ET.SubElement(ip, "property", {"name": "length"}).text = str(seg_len + 1)
                ET.SubElement(ip, "property", {"name": "kdenlive:clipname"}).text = Path(sc.source).name
                bin_refs.append(ip_id)
                video_entries.append((ip_id, 0, seg_len, f"{sc.label} [{sc.motion}]".strip()))
            else:
                video_entries.append(("bg_slate", 0, seg_len, f"{sc.label} [{sc.motion}]".strip()))
    elif plan.source_video and plan.clips:
        for clip in plan.clips:
            in_f = max(0, int(round(clip.start_sec * fps)))
            out_f = max(in_f + 1, int(round(clip.end_sec * fps)) - 1)
            video_entries.append((src_id, in_f, out_f, clip.label))
    elif plan.source_video:
        video_entries.append((src_id, 0, last_frame, ""))
    else:
        video_entries.append(("bg_slate", 0, last_frame, ""))

    # Overlay producer
    overlay_prod_id = ""
    ov_asset = assets.get(plan.overlay_asset_id) if plan.overlay_asset_id else None
    if ov_asset and Path(ov_asset["path"]).is_file():
        overlay_prod_id = "producer_overlay"
        op = ET.SubElement(mlt, "producer", {"id": overlay_prod_id, "in": "0", "out": str(last_frame)})
        ET.SubElement(op, "property", {"name": "resource"}).text = ov_asset["path"]
        ET.SubElement(op, "property", {"name": "mlt_service"}).text = "qimage"
        ET.SubElement(op, "property", {"name": "length"}).text = str(total_frames)
        ET.SubElement(op, "property", {"name": "kdenlive:clipname"}).text = ov_asset["name"]
        bin_refs.append(overlay_prod_id)

    # Caption producers
    cap_entries: List[Tuple[str, int, int]] = []
    for idx, cap in enumerate(plan.captions):
        c_prod_id = f"cap_{idx}"
        in_f = max(0, int(round(cap.start_sec * fps)))
        out_f = max(in_f + 1, int(round(cap.end_sec * fps)) - 1)
        seg_len = out_f - in_f
        cp = ET.SubElement(mlt, "producer", {"id": c_prod_id, "in": "0", "out": str(seg_len)})
        ET.SubElement(cp, "property", {"name": "mlt_service"}).text = "qtext"
        ET.SubElement(cp, "property", {"name": "text"}).text = cap.text
        ET.SubElement(cp, "property", {"name": "fgcolour"}).text = "#ffffffff"
        ET.SubElement(cp, "property", {"name": "bgcolour"}).text = "#00000099"
        cap_entries.append((c_prod_id, in_f, out_f))

    # Music producer
    music_prod_id = ""
    mus_asset = assets.get(plan.music_asset_id) if plan.music_asset_id else None
    if mus_asset and Path(mus_asset["path"]).is_file():
        music_prod_id = "producer_music"
        mp = ET.SubElement(mlt, "producer", {"id": music_prod_id, "in": "0", "out": str(last_frame)})
        ET.SubElement(mp, "property", {"name": "resource"}).text = mus_asset["path"]
        ET.SubElement(mp, "property", {"name": "kdenlive:clipname"}).text = mus_asset["name"]
        bin_refs.append(music_prod_id)

    # SFX producers
    sfx_entries: List[Tuple[str, int, int]] = []
    for idx, cue in enumerate(plan.sfx_cues):
        sfx_asset = assets.get(cue.asset_id)
        if not sfx_asset or not Path(sfx_asset["path"]).is_file():
            continue
        sp_id = f"producer_sfx_{idx}"
        dur_f = max(10, int(round(float(sfx_asset.get("duration_sec") or 0.6) * fps)))
        sp = ET.SubElement(mlt, "producer", {"id": sp_id, "in": "0", "out": str(dur_f - 1)})
        ET.SubElement(sp, "property", {"name": "resource"}).text = sfx_asset["path"]
        ET.SubElement(sp, "property", {"name": "kdenlive:clipname"}).text = sfx_asset["name"]
        bin_refs.append(sp_id)
        sfx_entries.append((sp_id, max(0, int(round(cue.at_sec * fps))), dur_f))

    # 2. main_bin playlist (required by Kdenlive <mlt producer="main_bin">)
    main_bin = ET.SubElement(mlt, "playlist", {"id": "main_bin"})
    ET.SubElement(main_bin, "property", {"name": "kdenlive:docproperties.ezan_plan_id"}).text = plan.plan_id
    ET.SubElement(main_bin, "property", {"name": "kdenlive:docproperties.ezan_template"}).text = plan.template_id
    if plan.community_template_refs:
        ET.SubElement(main_bin, "property", {"name": "kdenlive:docproperties.ezan_community_fx"}).text = ", ".join(plan.community_template_refs)
    if plan.mlt_transitions:
        ET.SubElement(main_bin, "property", {"name": "kdenlive:docproperties.ezan_transitions"}).text = ", ".join(plan.mlt_transitions)
    ET.SubElement(main_bin, "property", {"name": "xml_retain"}).text = "1"
    for ref in bin_refs:
        ET.SubElement(main_bin, "entry", {"producer": ref})

    # 3. Video / Overlay / Captions / Music / SFX playlists
    playlist_v = ET.SubElement(mlt, "playlist", {"id": "playlist_video_1"})
    for pid, in_f, out_f, comment in video_entries:
        entry = ET.SubElement(playlist_v, "entry", {"producer": pid, "in": str(in_f), "out": str(out_f)})
        if comment:
            ET.SubElement(entry, "property", {"name": "kdenlive:comment"}).text = comment
    # Apply only real, installed MLT filters requested by the AI planner
    if plan.mlt_filters:
        installed_filters = set(discover_mlt_effects()["filters"])
        for f_idx, f_name in enumerate(plan.mlt_filters[:5]):
            if installed_filters and f_name not in installed_filters:
                continue
            flt = ET.SubElement(playlist_v, "filter", {"id": f"ezan_filter_{f_idx}"})
            ET.SubElement(flt, "property", {"name": "mlt_service"}).text = f_name

    tracks: List[str] = ["playlist_video_1"]

    if overlay_prod_id:
        playlist_ov = ET.SubElement(mlt, "playlist", {"id": "playlist_overlay"})
        ET.SubElement(playlist_ov, "entry", {"producer": overlay_prod_id, "in": "0", "out": str(last_frame)})
        tracks.append("playlist_overlay")

    if cap_entries:
        playlist_cap = ET.SubElement(mlt, "playlist", {"id": "playlist_captions"})
        cursor = 0
        for c_id, in_f, out_f in sorted(cap_entries, key=lambda x: x[1]):
            if in_f > cursor:
                ET.SubElement(playlist_cap, "blank", {"length": str(in_f - cursor)})
            seg_len = out_f - in_f
            ET.SubElement(playlist_cap, "entry", {"producer": c_id, "in": "0", "out": str(seg_len)})
            cursor = out_f + 1
        tracks.append("playlist_captions")

    if music_prod_id:
        playlist_mus = ET.SubElement(mlt, "playlist", {"id": "playlist_music"})
        ET.SubElement(playlist_mus, "entry", {"producer": music_prod_id, "in": "0", "out": str(last_frame)})
        tracks.append("playlist_music")

    if sfx_entries:
        playlist_sfx = ET.SubElement(mlt, "playlist", {"id": "playlist_sfx"})
        cursor = 0
        for s_id, at_f, dur_f in sorted(sfx_entries, key=lambda x: x[1]):
            if at_f > cursor:
                ET.SubElement(playlist_sfx, "blank", {"length": str(at_f - cursor)})
            ET.SubElement(playlist_sfx, "entry", {"producer": s_id, "in": "0", "out": str(dur_f - 1)})
            cursor = at_f + dur_f
        tracks.append("playlist_sfx")

    # 4. Main tractor assembling all tracks
    tractor = ET.SubElement(mlt, "tractor", {"id": "maintractor", "in": "0", "out": str(last_frame)})
    for tr_id in tracks:
        ET.SubElement(tractor, "track", {"producer": tr_id})
    ET.SubElement(tractor, "property", {"name": "kdenlive:docproperties.ezan_plan_id"}).text = plan.plan_id
    ET.SubElement(tractor, "property", {"name": "kdenlive:docproperties.ezan_template"}).text = plan.template_id

    out_path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(mlt, space="  ")
    tree = ET.ElementTree(mlt)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    return out_path


class VideoStudio:
    """Unified Hybrid AI Video Studio (FFmpeg + Gemini Planner + Kdenlive + Remotion)."""

    def __init__(
        self,
        base_dir: Path = BASE_DIR,
        data_dir: Path = STUDIO_DATA_DIR,
        remotion_dir: Path = REMOTION_DIR,
    ):
        load_dotenv_file()
        self.base_dir = Path(base_dir)
        self.data_dir = Path(data_dir)
        self.assets_dir = self.data_dir / "assets"
        self.asset_files_dir = self.assets_dir / "files"
        self.manifest_path = self.assets_dir / "manifest.json"
        self.proxies_dir = self.data_dir / "proxies"
        self.plans_dir = self.data_dir / "plans"
        self.kdenlive_dir = self.data_dir / "kdenlive"
        self.renders_dir = self.data_dir / "renders"
        self.remotion_dir = Path(remotion_dir)
        self.remotion_active_plan = self.remotion_dir / "src" / "active_plan.json"

    def _validate_media(self, raw_path: str) -> Tuple[bool, Optional[Path], Optional[str]]:
        ok, target, err = validate_file_path(raw_path, base_dir=self.base_dir, mode="read")
        if not ok or target is None:
            return False, None, err or "Invalid path."
        if target.suffix.lower() not in _ALLOWED_MEDIA_EXTS:
            return False, None, f"Unsupported media/asset extension: '{target.suffix}'."
        if not target.is_file():
            return False, None, f"File does not exist: {target}"
        return True, target, None

    # ── Asset & Template Manifest ───────────────────────────────────────────

    def _load_manifest(self) -> List[Dict[str, Any]]:
        if not self.manifest_path.is_file():
            return []
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_manifest(self, items: List[Dict[str, Any]]) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def execute(
        self,
        action: str,
        input_path: str = "",
        extra_paths: Optional[List[str]] = None,
        goal: str = "",
        template_id: str = "",
        plan_id: str = "",
        asset_type: str = "",
        mood: str = "",
        tags: str = "",
        license_info: str = "owned",
        title: str = "",
        headline: str = "",
        subheadline: str = "",
        cta_text: str = "",
        accent_color: str = "#00E5FF",
        feedback: str = "",
        quality: str = "preview",
        audio_path: str = "",
    ) -> str:
        act = (action or "").strip().lower()
        try:
            if act == "status":
                return self._status()
            if act == "list_templates":
                return self._list_templates()
            if act == "list_effects":
                return self._list_effects(mood=mood)
            if act == "list_assets":
                return self._list_assets(asset_type=asset_type, mood=mood)
            if act == "add_asset":
                return self._add_asset(input_path=input_path, asset_type=asset_type, mood=mood, tags=tags, license_info=license_info)
            if act == "extract_audio":
                return self._extract_audio(input_path=input_path, mood=mood, tags=tags)
            if act == "merge_audio":
                return self._merge_audio_action(video_path=input_path, audio_path=audio_path, plan_id=plan_id)
            if act == "clone_style":
                return self._clone_style(input_path=input_path, style_name=title or tags)
            if act == "list_styles":
                return self._list_styles()
            if act == "plan_from_style":
                return self._plan_from_style(
                    style_id=template_id or plan_id,
                    input_path=input_path,
                    extra_paths=extra_paths or [],
                    brand_name=title,
                    brand_handle=subheadline,
                    date_label=headline,
                    cta_text=cta_text,
                    goal=goal,
                )
            if act == "prepare_proxy":
                return self._prepare_proxy(input_path=input_path)
            if act == "plan_edit":
                return self._plan_edit(
                    input_path=input_path, extra_paths=extra_paths or [],
                    goal=goal, template_id=template_id,
                    title=title, headline=headline, subheadline=subheadline,
                    cta_text=cta_text, accent_color=accent_color,
                )
            if act == "revise_plan":
                return self._revise_plan(plan_id=plan_id, feedback=feedback or goal)
            if act == "render_preview":
                return self._render_preview(plan_id=plan_id, quality=quality, audio_path=audio_path)
            if act == "build_kdenlive":
                return self._build_kdenlive(plan_id=plan_id)
            if act == "open_kdenlive":
                return self._open_kdenlive(plan_id=plan_id)
            if act == "sync_remotion":
                return self._sync_remotion(plan_id=plan_id)
            if act == "open_remotion_studio":
                return self._open_remotion_studio()
            if act == "list_plans":
                return self._list_plans()
            return (
                f"[ERROR] Unknown video_studio action '{action}'. Use: status, list_templates, "
                "list_effects, list_assets, add_asset, extract_audio, merge_audio, clone_style, "
                "list_styles, plan_from_style, prepare_proxy, plan_edit, revise_plan, render_preview, "
                "list_plans, build_kdenlive, open_kdenlive, sync_remotion, open_remotion_studio."
            )
        except Exception as exc:
            return f"[ERROR] video_studio '{act}' failed: {redact_secrets(str(exc))}"

    def get_library_summary(self) -> Dict[str, Any]:
        community = discover_community_templates(self.data_dir / "community_templates")
        mlt = discover_mlt_effects()
        assets = self._load_manifest()
        return {
            "builtInTemplates": list(TEMPLATES.values()),
            "communityCount": len(community),
            "communityByCategory": _compact_community_catalog(community),
            "mltFilterCount": len(mlt["filters"]),
            "mltTransitionCount": len(mlt["transitions"]),
            "mltCuratedFilters": _curated_installed_mlt(mlt["filters"]),
            "mltTransitions": mlt["transitions"],
            "assetCount": len(assets),
            "assetsByType": {
                t: len([a for a in assets if str(a.get("type", "")).lower() == t])
                for t in sorted({str(a.get("type", "")).lower() for a in assets if a.get("type")})
            },
        }

    def get_plan_payload(self, plan_id: str = "") -> Dict[str, Any]:
        plan = self._load_plan(plan_id)
        data = plan.model_dump()
        rendered = Path(plan.rendered_video) if plan.rendered_video else (self.renders_dir / f"{plan.plan_id}.mp4")
        has_render = rendered.is_file() and rendered.stat().st_size > 1000
        data["hasRender"] = has_render
        data["videoUrl"] = f"/api/studio/video/{plan.plan_id}" if has_render else ""
        data["templateMeta"] = TEMPLATES.get(plan.template_id, {})
        return data

    def _status(self) -> str:
        kden = shutil.which("kdenlive")
        rem_ready = (self.remotion_dir / "node_modules").is_dir()
        lib = self.get_library_summary()
        plans = list(self.plans_dir.glob("*.json")) if self.plans_dir.is_dir() else []
        renders = list(self.renders_dir.glob("*.mp4")) if self.renders_dir.is_dir() else []
        return (
            "EZAN AI Video Studio Status\n"
            f"- FFmpeg: {'OK' if shutil.which('ffmpeg') else 'MISSING'}\n"
            f"- Kdenlive: {kden if kden else 'NOT INSTALLED (run: sudo pacman -S kdenlive)'}\n"
            f"- Remotion Studio: {'READY' if rem_ready else 'Scaffolded (run npm install in video_studio/remotion)'}\n"
            f"- Built-in Templates: {len(TEMPLATES)} ({', '.join(TEMPLATES)})\n"
            f"- Community Remotion Templates/FX: {lib['communityCount']}\n"
            f"- Installed MLT/Kdenlive Effects: {lib['mltFilterCount']} filters, {lib['mltTransitionCount']} transitions\n"
            f"- Registered Assets: {lib['assetCount']}\n"
            f"- Saved Edit Plans: {len(plans)} | Rendered MP4s: {len(renders)}\n"
            f"- Gemini Key Configured: {bool((os.environ.get('GEMINI_API_KEY') or '').strip())}"
        )

    def _list_templates(self) -> str:
        community = discover_community_templates(self.data_dir / "community_templates")
        grouped = _compact_community_catalog(community)
        lines = [f"Built-in Video Studio Base Templates ({len(TEMPLATES)}) — or pass template_id='auto':"]
        for t in TEMPLATES.values():
            lines.append(f"- [{t['id']}] {t['name']} ({t['aspect']}, {t['width']}x{t['height']}@{t['fps']}fps) — {t['best_for']}")
        if community:
            lines.append(f"\nCommunity Remotion Templates & FX Library ({len(community)} total):")
            for cat, ids in sorted(grouped.items()):
                lines.append(f"- {cat} ({len(ids)}): {', '.join(ids)}")
        return "\n".join(lines)

    def _list_effects(self, mood: str = "") -> str:
        community = discover_community_templates(self.data_dir / "community_templates")
        mlt = discover_mlt_effects()
        q = (mood or "").strip().lower()
        if q:
            community = [c for c in community if q in c["id"] or q in c["category"] or q in c["name"].lower()]
            filters = [f for f in mlt["filters"] if q in f.lower()]
            transitions = [t for t in mlt["transitions"] if q in t.lower()]
        else:
            filters = _curated_installed_mlt(mlt["filters"])
            transitions = mlt["transitions"]
        lines = [
            f"EZAN Full Effects Catalog{f' (filter={q})' if q else ''}:",
            f"- Community Remotion FX ({len(community)}): {', '.join(c['id'] for c in community[:80])}"
            + (f" ... (+{len(community)-80} more)" if len(community) > 80 else ""),
            f"- MLT/Kdenlive Filters ({len(mlt['filters'])} installed; showing {len(filters)}): {', '.join(filters[:60])}",
            f"- MLT/Kdenlive Transitions ({len(transitions)}): {', '.join(transitions[:60])}",
        ]
        return "\n".join(lines)

    def _list_assets(self, asset_type: str = "", mood: str = "") -> str:
        items = self._load_manifest()
        if asset_type:
            t = asset_type.strip().lower()
            items = [i for i in items if str(i.get("type", "")).lower() == t]
        if mood:
            m = mood.strip().lower()
            items = [i for i in items if m in str(i.get("mood", "")).lower()]
        if not items:
            return "No matching assets in manifest yet. Add assets with video_studio(action='add_asset', ...)."
        lines = [f"Registered Assets ({len(items)}):"]
        for it in items:
            lines.append(f"- [{it['id']} | {it['type']} | mood={it.get('mood','any')}] {it['name']} ({it.get('license','owned')})")
        return "\n".join(lines)

    def _add_asset(self, input_path: str, asset_type: str, mood: str, tags: str, license_info: str) -> str:
        ok, src, err = self._validate_media(input_path)
        if not ok or src is None:
            return f"[BLOCKED] {err}"
        atype = _safe_id(asset_type or "sfx", "sfx").lower()
        dest_dir = self.asset_files_dir / atype
        dest_dir.mkdir(parents=True, exist_ok=True)
        asset_id = f"{atype}_{_safe_id(src.stem)}_{uuid.uuid4().hex[:4]}"
        dest = dest_dir / f"{asset_id}{src.suffix.lower()}"
        shutil.copy2(src, dest)
        entry = {
            "id": asset_id,
            "name": src.name,
            "type": atype,
            "mood": (mood or "neutral").strip().lower(),
            "tags": [t.strip().lower() for t in (tags or "").split(",") if t.strip()],
            "license": (license_info or "owned").strip(),
            "duration_sec": probe_duration_sec(dest) if atype in ("music", "sfx", "overlay") else 0.0,
            "path": str(dest),
        }
        items = self._load_manifest()
        items.append(entry)
        self._save_manifest(items)
        return f"[SUCCESS] Registered asset '{asset_id}' ({atype}) -> {dest}"

    def _prepare_proxy(self, input_path: str) -> str:
        ok, src, err = self._validate_media(input_path)
        if not ok or src is None:
            return f"[BLOCKED] {err}"
        if not shutil.which("ffmpeg"):
            return "[ERROR] ffmpeg not found."
        self.proxies_dir.mkdir(parents=True, exist_ok=True)
        stem = _safe_id(src.stem, "clip")
        proxy_out = self.proxies_dir / f"{stem}_360p.mp4"
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(src),
                "-vf", "scale=-2:360",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
                "-c:a", "aac", "-b:a", "64k", "-ac", "1",
                str(proxy_out),
            ],
            capture_output=True, text=True, timeout=180, shell=False,
        )
        if proc.returncode != 0:
            return f"[ERROR] Proxy encoding failed: {proc.stderr[-300:]}"

        transcript: List[Dict[str, Any]] = []
        tr_path = self.proxies_dir / f"{stem}_transcript.json"
        try:
            from faster_whisper import WhisperModel
            wm = WhisperModel("base.en", device="cpu", compute_type="int8")
            segs, _ = wm.transcribe(str(proxy_out))
            for seg in segs:
                transcript.append({
                    "start_sec": round(float(seg.start), 2),
                    "end_sec": round(float(seg.end), 2),
                    "text": seg.text.strip(),
                })
        except Exception:
            pass
        tr_path.write_text(json.dumps(transcript, indent=2), encoding="utf-8")
        dur = probe_duration_sec(src)
        return (
            f"[SUCCESS] Prepared lightweight proxy ({dur}s):\n"
            f"- Proxy: {proxy_out} ({proxy_out.stat().st_size // 1024} KB)\n"
            f"- Transcript segments: {len(transcript)} ({tr_path})"
        )

    def _call_gemini_planner(self, prompt_text: str) -> Dict[str, Any]:
        api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY not set in .env.")
        last_err = ""
        for model_name in PLANNER_MODELS:
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                    params={"key": api_key},
                    json={
                        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
                        "generationConfig": {
                            "temperature": 0.2,
                            "responseMimeType": "application/json",
                        },
                    },
                    timeout=35,
                )
                if resp.status_code != 200:
                    last_err = f"{model_name} HTTP {resp.status_code}"
                    continue
                raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(raw)
            except Exception as exc:
                last_err = f"{model_name}: {redact_secrets(str(exc))}"
        raise RuntimeError(f"Gemini video planner failed: {last_err}")

    def _full_catalog_prompt_block(self) -> Tuple[str, Dict[str, Any]]:
        """Build a compact prompt block exposing ALL recognized templates, FX & MLT effects."""
        community = discover_community_templates(self.data_dir / "community_templates")
        grouped_comm = _compact_community_catalog(community)
        mlt = discover_mlt_effects()
        curated_mlt = _curated_installed_mlt(mlt["filters"])
        valid_ctx = {
            "community_ids": {c["id"] for c in community},
            "mlt_filters": set(mlt["filters"]),
            "mlt_transitions": set(mlt["transitions"]),
            "community_count": len(community),
            "mlt_filter_count": len(mlt["filters"]),
            "mlt_transition_count": len(mlt["transitions"]),
        }
        block = (
            f"Built-in base compositions (choose best one!): {json.dumps([{'id': k, 'aspect': v['aspect'], 'best_for': v['best_for']} for k, v in TEMPLATES.items()])}\n"
            f"FULL Community Remotion Templates & FX Library ({len(community)} available — pick any matching IDs for community_template_refs): {json.dumps(grouped_comm)}\n"
            f"Installed MLT/Kdenlive Filters ({len(mlt['filters'])} total; curated pro picks for mlt_filters): {json.dumps(curated_mlt)}\n"
            f"Installed MLT/Kdenlive Transitions ({len(mlt['transitions'])} total — pick any for mlt_transitions): {json.dumps(mlt['transitions'][:60])}\n"
        )
        return block, valid_ctx

    def _validate_and_save_plan(
        self,
        raw_plan: Dict[str, Any],
        plan_id: str,
        src_path: str,
        images: List[Path],
        videos: List[Path],
        fallback_tpl: str,
        dur: float,
        assets: List[Dict[str, Any]],
        valid_ctx: Dict[str, Any],
        title: str = "",
        headline: str = "",
        subheadline: str = "",
        parent_plan_id: str = "",
        revision_notes: str = "",
    ) -> Tuple[EditPlan, Path]:
        raw_plan["plan_id"] = plan_id
        raw_plan["source_video"] = src_path
        raw_plan["input_images"] = [str(p) for p in images]
        raw_plan["parent_plan_id"] = parent_plan_id
        raw_plan["revision_notes"] = revision_notes
        if title:
            raw_plan["title"] = title
        if headline:
            raw_plan["headline"] = headline
        if subheadline:
            raw_plan["subheadline"] = subheadline
        if raw_plan.get("template_id") not in TEMPLATES:
            raw_plan["template_id"] = fallback_tpl if fallback_tpl in TEMPLATES else "viral_reel"
        if not raw_plan.get("duration_sec") or float(raw_plan["duration_sec"]) <= 0:
            raw_plan["duration_sec"] = dur

        # Keep only registered asset IDs (prevent hallucinated IDs!)
        valid_ids = {a["id"] for a in assets}
        raw_plan["sfx_cues"] = [c for c in (raw_plan.get("sfx_cues") or []) if c.get("asset_id") in valid_ids]
        for key in ("music_asset_id", "font_asset_id", "lut_asset_id", "overlay_asset_id"):
            if raw_plan.get(key) not in valid_ids:
                raw_plan[key] = ""

        # Keep only real discovered community template IDs & MLT filters/transitions
        raw_plan["community_template_refs"] = [
            str(x) for x in (raw_plan.get("community_template_refs") or [])
            if str(x) in valid_ctx["community_ids"]
        ][:8]
        raw_plan["mlt_filters"] = [
            str(x) for x in (raw_plan.get("mlt_filters") or [])
            if str(x) in valid_ctx["mlt_filters"]
        ][:5]
        raw_plan["mlt_transitions"] = [
            str(x) for x in (raw_plan.get("mlt_transitions") or [])
            if str(x) in valid_ctx["mlt_transitions"]
        ][:5]
        raw_plan["effect_notes"] = str(raw_plan.get("effect_notes") or "")

        # Keep only real validated media sources inside scenes[] (never hallucinated paths!)
        allowed_set = {str(p) for p in videos} | {str(p) for p in images}
        valid_layouts = {"full", "split_3_horizontal", "black_title", "phone_card"}
        valid_transitions = {"dissolve", "hard_cut", "flash_white", "flash_cream", "slide_left", "zoom_blur"}
        valid_scene_text_styles = {"auto", "none", "boxed_editorial", "minimal_clean", "glitch_punch", "centered_bold"}
        valid_plan_text_styles = {"minimal_clean", "boxed_editorial", "glitch_punch", "centered_bold"}

        if raw_plan.get("text_style") not in valid_plan_text_styles:
            raw_plan["text_style"] = "boxed_editorial" if raw_plan.get("template_id") == "trailer_hype" else "minimal_clean"
        raw_plan["brand_name"] = str(raw_plan.get("brand_name") or "").strip()[:60]
        raw_plan["brand_handle"] = str(raw_plan.get("brand_handle") or "").strip()[:60]
        raw_plan["date_label"] = str(raw_plan.get("date_label") or "").strip()[:40]
        raw_plan["has_voiceover"] = bool(raw_plan.get("has_voiceover", bool(videos)))

        clean_scenes: List[Dict[str, Any]] = []
        for sc in (raw_plan.get("scenes") or []):
            kind = str(sc.get("kind") or "text_card").lower()
            src = str(sc.get("source") or "").strip()
            layout = str(sc.get("layout") or "full").lower()
            if layout not in valid_layouts:
                layout = "full"
            if kind in ("video", "image") and src not in allowed_set:
                kind = "text_card"
                src = ""
            # Never silently throw away a valid media source if Gemini labelled an end-card 'text_card'!
            if kind == "text_card" and src in allowed_set and layout != "black_title":
                kind = "video" if Path(src).suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi"} else "image"
            if layout == "black_title":
                kind = "text_card"
                src = ""
            raw_extras = sc.get("extra_sources") or []
            extras = [str(e).strip() for e in raw_extras if str(e).strip() in allowed_set][:3]
            if layout == "split_3_horizontal" and len(extras) < 3 and len(images) >= 3:
                extras = [str(p) for p in images[:3]]
            tr = str(sc.get("transition") or "dissolve").lower()
            ts = str(sc.get("text_style") or "auto").lower()
            clean_scenes.append({
                "kind": kind if kind in ("video", "image", "text_card") else "text_card",
                "source": src,
                "extra_sources": extras,
                "start_sec": max(0.0, float(sc.get("start_sec", 0.0) or 0.0)),
                "end_sec": max(0.5, float(sc.get("end_sec", dur) or dur)),
                "motion": sc.get("motion") if sc.get("motion") in ("ken_burns_in", "ken_burns_out", "pan_left", "pan_right", "static") else "ken_burns_in",
                "layout": layout,
                "transition": tr if tr in valid_transitions else "dissolve",
                "text_style": ts if ts in valid_scene_text_styles else "auto",
                "accent_last_word": bool(sc.get("accent_last_word", True)),
                "label": str(sc.get("label") or ""),
                "caption": str(sc.get("caption") or ""),
            })

        # Fallback: auto-build balanced scenes from whatever images/videos were provided!
        if not clean_scenes and (images or videos):
            all_items = [("video", str(v)) for v in videos] + [("image", str(im)) for im in images]
            motions = ["ken_burns_in", "ken_burns_out", "pan_left", "pan_right"]
            seg = round(float(raw_plan["duration_sec"]) / len(all_items), 2)
            for idx, (k, s) in enumerate(all_items):
                clean_scenes.append({
                    "kind": k,
                    "source": s,
                    "start_sec": round(idx * seg, 2),
                    "end_sec": round((idx + 1) * seg, 2),
                    "motion": motions[idx % len(motions)],
                    "label": Path(s).stem,
                    "caption": "",
                })
        raw_plan["scenes"] = clean_scenes

        plan = EditPlan.model_validate(raw_plan)
        self.plans_dir.mkdir(parents=True, exist_ok=True)
        plan_file = self.plans_dir / f"{plan.plan_id}.json"
        plan_file.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

        if self.remotion_active_plan.parent.is_dir():
            self._write_remotion_bundle(plan)
        return plan, plan_file

    def _format_plan_summary(self, plan: EditPlan, plan_file: Path, header: str) -> str:
        fx_line = ", ".join(plan.community_template_refs) if plan.community_template_refs else "none"
        mlt_line = ", ".join(plan.mlt_filters) if plan.mlt_filters else "none"
        tr_line = ", ".join(plan.mlt_transitions) if plan.mlt_transitions else "none"
        return (
            f"{header}\n"
            f"- Title: {plan.title}\n"
            f"- Base Template: {plan.template_id} ({TEMPLATES[plan.template_id]['aspect']})\n"
            f"- Headline: {plan.headline or '(minimal / visual-first)'}\n"
            f"- Scenes: {len(plan.scenes)} | Clips: {len(plan.clips)} | Captions: {len(plan.captions)} | SFX: {len(plan.sfx_cues)}\n"
            f"- Assets: music={plan.music_asset_id or 'none'}, font={plan.font_asset_id or 'default'}, lut={plan.lut_asset_id or 'none'}, overlay={plan.overlay_asset_id or 'none'}\n"
            f"- Community FX: {fx_line}\n"
            f"- MLT Filters: {mlt_line} | Transitions: {tr_line}\n"
            f"- Rationale: {plan.rationale}\n"
            f"- Saved: {plan_file}\n"
            f"- Next: render_preview, open_remotion_studio, open_kdenlive, or revise_plan with your feedback."
        )

    def _plan_edit(
        self,
        input_path: str,
        extra_paths: List[str],
        goal: str,
        template_id: str,
        title: str,
        headline: str,
        subheadline: str,
        cta_text: str,
        accent_color: str,
    ) -> str:
        video_exts = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
        image_exts = {".png", ".jpg", ".jpeg"}

        raw_inputs: List[str] = []
        if input_path and str(input_path).strip():
            raw_inputs.append(str(input_path).strip())
        for ep in (extra_paths or []):
            if ep and str(ep).strip():
                raw_inputs.append(str(ep).strip())

        videos: List[Path] = []
        images: List[Path] = []
        for rp in raw_inputs:
            ok, resolved, err = self._validate_media(rp)
            if not ok or resolved is None:
                return f"[BLOCKED] {err}"
            ext = resolved.suffix.lower()
            if ext in video_exts:
                videos.append(resolved)
            elif ext in image_exts:
                images.append(resolved)

        src_path = str(videos[0]) if videos else ""
        dur = probe_duration_sec(videos[0]) if videos else max(10.0, round(len(images) * 3.5, 1))
        transcript_text = "[]"
        if videos:
            tr_file = self.proxies_dir / f"{_safe_id(videos[0].stem, 'clip')}_transcript.json"
            if tr_file.is_file():
                transcript_text = tr_file.read_text(encoding="utf-8")[:6000]

        raw_tpl = (template_id or "").strip().lower()
        auto_mode = raw_tpl in ("", "auto")
        chosen_tpl = raw_tpl if raw_tpl in TEMPLATES else "promo_card" if (images and not videos) else "viral_reel"
        assets = self._load_manifest()
        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        catalog_block, valid_ctx = self._full_catalog_prompt_block()

        if videos and images:
            resource_mode = "mixed_video_and_images"
        elif videos:
            resource_mode = "video_only"
        elif images:
            resource_mode = "images_only"
        else:
            resource_mode = "idea_only_motion_graphics"

        tpl_instruction = (
            "AUTO-CHOOSE the BEST base composition ('viral_reel', 'tech_explainer', or 'promo_card') based on the user goal and media!"
            if auto_mode
            else f"Preferred base template: {chosen_tpl} (override only if goal explicitly needs another aspect ratio)."
        )

        prompt = (
            "You are EZAN's SENIOR cinema-grade video director & motion editor (think Apple Keynote / MKBHD / DaVinci Resolve pro).\n"
            "You have full awareness of ALL built-in compositions, ALL community Remotion templates/effects, ALL installed MLT/Kdenlive filters & transitions, and ALL registered audio/LUT/overlay/font assets.\n"
            "Do NOT restrict yourself — choose the BEST combination that fits THIS exact video and goal.\n\n"
            "PRO EDITORIAL RULES (follow strictly):\n"
            "1. HOOK (0-2.5s): Open on the strongest visual immediately; never leave dead air or redundant intro text.\n"
            "2. PACING: Change scene/framing every 2-4s (9:16) or 4-7s (16:9). Alternate Ken Burns directions (ken_burns_in -> pan_left -> ken_burns_out -> pan_right).\n"
            "3. SHOW, DON'T REPEAT: Never repeat the same phrase across headline, subheadline, AND caption. Keep text brief (3-7 words) or empty (\"\").\n"
            "4. SOUND DESIGN: Use at most 1-3 sparse, beat-locked SFX cues on key cuts. Pick music matching mood, or leave music_asset_id=\"\" if user wants silent/clean.\n"
            "5. STRICT MINIMAL TYPOGRAPHY RULE (CRITICAL):\n"
            "   - DEFAULT font_asset_id TO \"\" (clean modern sans-serif). Do NOT force a fancy display font!\n"
            "   - Pick a fancy font_asset_id ONLY when the user explicitly asks for a stylized look OR the genre strongly demands it "
            "(gaming/pixel -> PressStart2P, cyberpunk/sci-fi -> Orbitron/Syne, bold sports/launch poster -> BebasNeue/Anton, luxury/editorial -> PlayfairDisplay/Cinzel, comic/street -> Bangers/PermanentMarker).\n"
            "   - If the images/video already speak for themselves or already contain embedded text/logos, keep headline/subheadline/cta_text/captions sparse or \"\" so visuals breathe.\n"
            "6. SMART EFFECTS SELECTION: Select 1-5 matching IDs from the FULL Community Remotion FX library (community_template_refs), 0-3 subtle installed MLT filters (mlt_filters), and 1-2 MLT transitions (mlt_transitions). Explain briefly in effect_notes where each belongs. Do NOT invent IDs outside the provided lists.\n"
            "7. OVERLAY/LUT RESTRAINT: Pick at most one subtle LUT and one overlay ONLY if it enhances the mood; otherwise leave \"\".\n\n"
            "Return ONLY a JSON object matching this schema:\n"
            '{"title": str, "template_id": "viral_reel"|"tech_explainer"|"promo_card"|"trailer_hype", '
            '"text_style": "minimal_clean"|"boxed_editorial"|"glitch_punch"|"centered_bold", '
            '"brand_name": str, "brand_handle": str, "date_label": str, "has_voiceover": bool, '
            '"headline": str, "subheadline": str, "cta_text": str, "accent_color": "#hex", '
            '"duration_sec": float, "clips": [{"start_sec": float, "end_sec": float, "label": str, "zoom": 1.0-1.15}], '
            '"scenes": [{"kind": "video"|"image"|"text_card", "source": str, "extra_sources": [str], '
            '"start_sec": float, "end_sec": float, '
            '"motion": "ken_burns_in"|"ken_burns_out"|"pan_left"|"pan_right"|"static", '
            '"layout": "full"|"split_3_horizontal"|"black_title"|"phone_card", '
            '"transition": "dissolve"|"hard_cut"|"flash_white"|"flash_cream"|"slide_left"|"zoom_blur", '
            '"text_style": "auto"|"none"|"boxed_editorial"|"minimal_clean"|"glitch_punch"|"centered_bold", '
            '"accent_last_word": bool, "label": str, "caption": str}], '
            '"captions": [{"start_sec": float, "end_sec": float, "text": str}], '
            '"sfx_cues": [{"at_sec": float, "asset_id": str, "note": str}], '
            '"music_asset_id": str, "font_asset_id": str, "lut_asset_id": str, "overlay_asset_id": str, '
            '"community_template_refs": [str], "mlt_filters": [str], "mlt_transitions": [str], "effect_notes": str, "rationale": str}\n\n'
            "RENDERABLE DIRECTIVES GUIDE:\n"
            "- For hype/launch/countdown teasers -> choose template_id='trailer_hype', text_style='boxed_editorial', accent_color='#A61B1B' (crimson), font_asset_id='font_anton_regular', use black_title hooks, split_3_horizontal (pass 3 images in extra_sources!), flash_cream/flash_white transitions, phone_card end-card, and set has_voiceover=false so music plays full-energy.\n"
            "- For clean modern reels/explainers -> choose 'viral_reel' or 'tech_explainer', text_style='minimal_clean', font_asset_id='' (clean sans).\n"
            "- Put '||' inside a scene caption to force clean multi-line breaks (e.g. 'THE COUNTDOWN||HAS STARTED').\n"
            "- Always fill brand_name, brand_handle, date_label if mentioned in the user goal.\n"
            "- Keep captions concise and non-repetitive (never put the same line in both headline & every scene).\n\n"
            f"Resource mode: {resource_mode}\n"
            f"User goal: {goal or 'Create a clean, cinema-grade edit choosing the best template and effects automatically with minimal tasteful typography'}\n"
            f"{tpl_instruction}\n"
            f"Target duration (sec): {dur}\n"
            f"Videos provided: {json.dumps([str(p) for p in videos])}\n"
            f"Images provided: {json.dumps([str(p) for p in images])}\n"
            f"{catalog_block}"
            f"Registered assets: {json.dumps([{'id': a['id'], 'type': a['type'], 'mood': a.get('mood')} for a in assets])}\n"
            f"Transcript JSON: {transcript_text}\n"
            f"Overrides -> title={title or 'auto'}, headline={headline or 'auto'}, subheadline={subheadline or 'auto'}, cta={cta_text}, accent={accent_color}"
        )

        raw_plan = self._call_gemini_planner(prompt)
        plan, plan_file = self._validate_and_save_plan(
            raw_plan=raw_plan, plan_id=plan_id, src_path=src_path,
            images=images, videos=videos, fallback_tpl=chosen_tpl, dur=dur,
            assets=assets, valid_ctx=valid_ctx, title=title, headline=headline, subheadline=subheadline,
        )
        return self._format_plan_summary(
            plan, plan_file,
            f"[SUCCESS] Created Edit Plan '{plan.plan_id}' ({plan.template_id}, {plan.duration_sec}s, mode={resource_mode}, tpl_choice={'auto' if auto_mode else 'manual'})",
        )

    def _revise_plan(self, plan_id: str, feedback: str) -> str:
        fb = (feedback or "").strip()
        if not fb:
            return "[ERROR] Please provide feedback describing what to update in the video."
        prev = self._load_plan(plan_id)
        assets = self._load_manifest()
        catalog_block, valid_ctx = self._full_catalog_prompt_block()
        videos = [Path(prev.source_video)] if prev.source_video and Path(prev.source_video).is_file() else []
        images = [Path(p) for p in prev.input_images if p and Path(p).is_file()]
        new_id = f"plan_{uuid.uuid4().hex[:8]}"

        prompt = (
            "You are EZAN's SENIOR video editor revising an EXISTING EditPlan based on the user's feedback.\n"
            "Keep everything the user did NOT ask to change, and apply their requested updates cleanly and decisively.\n"
            "Preserve exact media file paths (source_video/input_images/scene sources).\n"
            "Respect the minimal typography rule (keep font_asset_id=\"\" unless user asks for a stylized display font or genre requires it).\n"
            "Return ONLY the FULL updated JSON object matching the exact EditPlan schema (including community_template_refs, mlt_filters, mlt_transitions, effect_notes, rationale).\n\n"
            f"USER REVISION REQUEST: {fb}\n\n"
            f"EXISTING PLAN JSON:\n{prev.model_dump_json(indent=2)}\n\n"
            f"{catalog_block}"
            f"Registered assets: {json.dumps([{'id': a['id'], 'type': a['type'], 'mood': a.get('mood')} for a in assets])}\n"
        )
        raw_plan = self._call_gemini_planner(prompt)
        plan, plan_file = self._validate_and_save_plan(
            raw_plan=raw_plan, plan_id=new_id, src_path=prev.source_video,
            images=images, videos=videos, fallback_tpl=prev.template_id, dur=prev.duration_sec,
            assets=assets, valid_ctx=valid_ctx, parent_plan_id=prev.plan_id, revision_notes=fb,
        )
        # Also refresh Kdenlive project XML automatically
        try:
            build_kdenlive_xml(plan, self.kdenlive_dir / f"{plan.plan_id}.kdenlive", asset_map=self._asset_map())
        except Exception:
            pass
        return self._format_plan_summary(
            plan, plan_file,
            f"[SUCCESS] Revised Edit Plan '{plan.plan_id}' (from '{prev.plan_id}', {plan.template_id}, {plan.duration_sec}s)",
        )

    def _extract_audio(self, input_path: str, mood: str = "reference", tags: str = "") -> str:
        """Step 1: Extract the exact original soundtrack from a reference video as 44.1kHz stereo WAV."""
        ok, src, err = self._validate_media(input_path)
        if not ok or src is None:
            return f"[BLOCKED] {err}"
        if not shutil.which("ffmpeg"):
            return "[ERROR] ffmpeg not found."
        dest_dir = self.asset_files_dir / "music"
        dest_dir.mkdir(parents=True, exist_ok=True)
        stem = _safe_id(src.stem, "ref_audio")
        asset_id = f"music_ref_{stem}_{uuid.uuid4().hex[:4]}"
        out_wav = dest_dir / f"{asset_id}.wav"
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error", "-i", str(src),
                "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2",
                str(out_wav),
            ],
            capture_output=True, text=True, timeout=120, shell=False,
        )
        if proc.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size < 1000:
            return f"[ERROR] Audio extraction failed: {(proc.stderr or '')[-300:]}"
        dur = probe_duration_sec(out_wav)
        items = self._load_manifest()
        items.append({
            "id": asset_id,
            "name": out_wav.name,
            "type": "music",
            "mood": (mood or "reference").strip().lower(),
            "tags": ["reference", "original_soundtrack"] + [t.strip().lower() for t in (tags or "").split(",") if t.strip()],
            "license": "user_supplied_reference",
            "duration_sec": dur,
            "path": str(out_wav),
        })
        self._save_manifest(items)
        return f"[SUCCESS] Extracted original soundtrack ({dur}s, {out_wav.stat().st_size // 1024} KB) as '{asset_id}' -> {out_wav}"

    def _list_styles(self) -> str:
        sdir = self.data_dir / "style_templates"
        if not sdir.is_dir():
            return "No cloned style blueprints yet. Run clone_style on a reference video."
        files = sorted(sdir.glob("*.json"))
        if not files:
            return "No cloned style blueprints yet."
        lines = [f"Cloned Style Blueprints ({len(files)}):"]
        for f in files:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                lines.append(
                    f"- [{d.get('style_id', f.stem)}] {d.get('name', f.stem)} "
                    f"({d.get('duration_sec')}s, {len(d.get('scenes', []))} scenes, end_fade={d.get('end_shadow_fade_sec', 0)}s)"
                )
            except Exception:
                lines.append(f"- [{f.stem}]")
        return "\n".join(lines)

    def _clone_style(self, input_path: str, style_name: str = "") -> str:
        """Full AI clone: extract original audio + 30fps OpenCV frame scan + native Gemini MP4 understanding."""
        ok, src, err = self._validate_media(input_path)
        if not ok or src is None:
            return f"[BLOCKED] {err}"
        ext_out = self._extract_audio(input_path=str(src), mood="reference", tags="cloned_style")
        if "[SUCCESS]" not in ext_out:
            return ext_out
        m = re.search(r"->\s*(.+\.wav)", ext_out)
        if not m:
            return f"[ERROR] Could not locate extracted soundtrack path from: {ext_out}"
        wav_path = Path(m.group(1).strip())
        assets = self._load_manifest()
        font_ids = [a["id"] for a in assets if str(a.get("type", "")).lower() == "font"]
        lut_ids = [a["id"] for a in assets if str(a.get("type", "")).lower() == "lut"]
        from core.style_cloner import clone_style_from_video
        bp, bp_file = clone_style_from_video(
            video_path=src,
            extracted_audio=wav_path,
            out_dir=self.data_dir / "style_templates",
            font_ids=font_ids,
            lut_ids=lut_ids,
            style_name=style_name,
        )
        return (
            f"[SUCCESS] Cloned frame-accurate StyleBlueprint '{bp.style_id}' ({bp.duration_sec}s @ {bp.fps}fps)\n"
            f"- OpenCV scanned: {bp.cv_summary.get('total_frames')} frames, {bp.cv_summary.get('cut_count')} cuts, "
            f"mean_vignette={bp.cv_summary.get('mean_vignette_strength')}, end_shadow_fade={bp.end_shadow_fade_sec}s\n"
            f"- Palette: bg={bp.background_hex}, bar={bp.bar_bg_hex}, accent={bp.accent_hex}, glow={bp.glow_hex}\n"
            f"- Font: {bp.font_asset_id or 'default'} | LUT: {bp.lut_asset_id or 'none'} | Audio booms: {len(bp.boom_hits_sec)}\n"
            f"- Extracted Audio: {wav_path}\n"
            f"- Scenes planned by AI: {len(bp.scenes)}\n"
            f"- Notes: {bp.analysis_notes}\n"
            f"- Saved: {bp_file}"
        )

    def _plan_from_style(
        self,
        style_id: str,
        input_path: str,
        extra_paths: List[str],
        brand_name: str = "",
        brand_handle: str = "",
        date_label: str = "",
        cta_text: str = "",
        goal: str = "",
    ) -> str:
        """Apply a cloned StyleBlueprint frame-for-frame onto your new media + original soundtrack."""
        from core.style_cloner import StyleBlueprint
        sdir = self.data_dir / "style_templates"
        sid = _safe_id(style_id, "")
        bp_file = sdir / f"{sid}.json" if sid else None
        if not bp_file or not bp_file.is_file():
            files = sorted(sdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if sdir.is_dir() else []
            if not files:
                return "[ERROR] No StyleBlueprint found. Run clone_style first."
            bp_file = files[0]
        bp = StyleBlueprint.model_validate_json(bp_file.read_text(encoding="utf-8"))

        raw_inputs = ([input_path] if input_path else []) + list(extra_paths or [])
        media_paths: List[Path] = []
        for rp in raw_inputs:
            if not str(rp or "").strip():
                continue
            ok, resolved, err = self._validate_media(rp)
            if not ok or resolved is None:
                return f"[BLOCKED] {err}"
            media_paths.append(resolved)

        # Smart slot mapping: prefer filenames containing phone/feed/end/profile/broll, otherwise cycle cleanly
        def _pick_by_hint(hints: Tuple[str, ...], fallback_idx: int) -> str:
            for p in media_paths:
                nm = p.stem.lower()
                if any(h in nm for h in hints):
                    return str(p)
            return str(media_paths[fallback_idx % len(media_paths)]) if media_paths else ""

        brolls = [str(p) for p in media_paths if "broll" in p.stem.lower() or "split" in p.stem.lower()]
        if len(brolls) < 3:
            brolls = [str(p) for p in media_paths[:3]]

        scenes: List[Dict[str, Any]] = []
        broll_i = 0
        for idx, sc in enumerate(bp.scenes):
            src = ""
            extras: List[str] = []
            kind = "text_card"
            if sc.layout == "split_3_horizontal" or sc.media_slot == "split_3":
                extras = brolls[:3]
                src = extras[0] if extras else ""
                kind = "image" if src else "text_card"
            elif sc.media_slot == "phone_showcase":
                src = _pick_by_hint(("feed", "showcase", "profile", "phone"), idx)
                kind = "image" if src else "text_card"
            elif sc.media_slot == "phone_endcard":
                src = _pick_by_hint(("end", "poster", "card", "logo"), idx)
                kind = "image" if src else "text_card"
            elif sc.media_slot == "broll" or (sc.layout == "full" and media_paths):
                if brolls:
                    src = brolls[broll_i % len(brolls)]
                    broll_i += 1
                else:
                    src = str(media_paths[idx % len(media_paths)])
                kind = "video" if Path(src).suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi"} else "image"

            if sc.layout == "black_title":
                src = ""
                kind = "text_card"

            scenes.append({
                "kind": kind,
                "source": src,
                "extra_sources": extras,
                "start_sec": sc.start_sec,
                "end_sec": sc.end_sec,
                "motion": sc.motion,
                "layout": sc.layout,
                "transition": sc.transition_in,
                "transition_out": sc.transition_out,
                "text_style": sc.text_style,
                "accent_last_word": sc.accent_last_word,
                "top_header": sc.top_header or (date_label if sc.ghost_echo else ""),
                "vignette_strength": sc.vignette_strength,
                "shadow_fade_sec": sc.shadow_fade_sec,
                "bg_color": sc.bg_color or bp.background_hex,
                "glow_color": sc.glow_color or (bp.glow_hex if sc.layout == "phone_card" else ""),
                "ghost_echo": sc.ghost_echo,
                "label": f"Scene {idx + 1}",
                "caption": sc.sample_text,
            })

        plan_id = f"plan_{uuid.uuid4().hex[:8]}"
        plan = EditPlan.model_validate({
            "plan_id": plan_id,
            "title": f"{brand_name or bp.name} (AI Cloned)",
            "template_id": "trailer_hype",
            "source_video": "",
            "input_images": [str(p) for p in media_paths],
            "headline": "",
            "cta_text": cta_text or "STAY TUNED",
            "accent_color": bp.accent_hex,
            "bar_bg_hex": bp.bar_bg_hex,
            "bar_text_hex": bp.bar_text_hex,
            "glow_hex": bp.glow_hex,
            "global_vignette": bp.global_vignette,
            "end_shadow_fade_sec": bp.end_shadow_fade_sec,
            "duration_sec": bp.duration_sec,
            "scenes": scenes,
            "text_style": "boxed_editorial",
            "brand_name": brand_name,
            "brand_handle": brand_handle,
            "date_label": date_label,
            "has_voiceover": False,
            "external_audio_path": bp.extracted_audio,
            "mute_internal_audio": bool(bp.extracted_audio),
            "font_asset_id": bp.font_asset_id,
            "lut_asset_id": bp.lut_asset_id,
            "rationale": f"AI-cloned frame-for-frame from '{bp.name}' ({len(bp.scenes)} scenes, {bp.duration_sec}s @ {bp.fps}fps, end_shadow_fade={bp.end_shadow_fade_sec}s). {goal}".strip(),
        })
        self.plans_dir.mkdir(parents=True, exist_ok=True)
        plan_file = self.plans_dir / f"{plan.plan_id}.json"
        plan_file.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        if self.remotion_active_plan.parent.is_dir():
            self._write_remotion_bundle(plan)
        return self._format_plan_summary(
            plan, plan_file,
            f"[SUCCESS] Applied AI StyleBlueprint '{bp.style_id}' -> Edit Plan '{plan.plan_id}' ({plan.duration_sec}s, {len(plan.scenes)} exact scenes, end_shadow_fade={plan.end_shadow_fade_sec}s)",
        )

    def _merge_audio_file(self, video_path: Path, audio_path: Path, out_path: Path) -> Tuple[bool, str]:
        """Step 3: Mux a silent rendered video with an extracted original soundtrack without re-encoding video."""
        if not shutil.which("ffmpeg"):
            return False, "ffmpeg not found."
        proc = subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-i", str(video_path),
                "-i", str(audio_path),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest", "-movflags", "+faststart",
                str(out_path),
            ],
            capture_output=True, text=True, timeout=120, shell=False,
        )
        if proc.returncode != 0 or not out_path.is_file():
            return False, (proc.stderr or proc.stdout or "")[-300:]
        return True, ""

    def _merge_audio_action(self, video_path: str = "", audio_path: str = "", plan_id: str = "") -> str:
        ok_a, a_src, err_a = self._validate_media(audio_path)
        if not ok_a or a_src is None:
            return f"[BLOCKED] Audio path invalid: {err_a}"
        if video_path:
            ok_v, v_src, err_v = self._validate_media(video_path)
            if not ok_v or v_src is None:
                return f"[BLOCKED] Video path invalid: {err_v}"
            out_mp4 = v_src.with_name(f"{v_src.stem}_merged.mp4")
        else:
            plan = self._load_plan(plan_id)
            v_src = Path(plan.rendered_video) if plan.rendered_video else (self.renders_dir / f"{plan.plan_id}.mp4")
            if not v_src.is_file():
                return f"[ERROR] No rendered video found for '{plan.plan_id}'. Run render_preview first."
            out_mp4 = self.renders_dir / f"{plan.plan_id}_original_audio.mp4"
        ok, err = self._merge_audio_file(v_src, a_src, out_mp4)
        if not ok:
            return f"[ERROR] FFmpeg audio merge failed: {redact_secrets(err)}"
        return f"[SUCCESS] Merged video + original audio ({probe_duration_sec(out_mp4)}s, {out_mp4.stat().st_size // 1024} KB): {out_mp4}"

    def _render_preview(self, plan_id: str = "", quality: str = "preview", audio_path: str = "") -> str:
        plan = self._load_plan(plan_id)
        if not (self.remotion_dir / "node_modules").is_dir():
            return f"[ERROR] Remotion dependencies not installed in {self.remotion_dir}."
        ext_audio_str = (audio_path or plan.external_audio_path or "").strip()
        ext_audio_file: Optional[Path] = None
        if ext_audio_str:
            ok_a, a_src, err_a = self._validate_media(ext_audio_str)
            if not ok_a or a_src is None:
                return f"[BLOCKED] Audio path invalid: {err_a}"
            ext_audio_file = a_src
            plan.external_audio_path = str(a_src)
            plan.mute_internal_audio = True
            # Match plan duration cleanly to extracted audio length for cut-to-beat sync
            aud_dur = probe_duration_sec(a_src)
            if aud_dur > 1.0:
                plan.duration_sec = aud_dur

        self._write_remotion_bundle(plan)
        self.renders_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = self.renders_dir / f"{plan.plan_id}.mp4"
        tmp_silent = self.renders_dir / f"{plan.plan_id}_silent_tmp.mp4"
        render_target = tmp_silent if ext_audio_file else out_mp4
        comp_id = TEMPLATES[plan.template_id]["composition_id"]
        is_final = (quality or "preview").strip().lower() == "final"
        cmd = [
            "npx", "remotion", "render", "src/index.ts", comp_id, str(render_target),
            "--codec=h264",
            f"--crf={'18' if is_final else '24'}",
            f"--scale={'1' if is_final else '0.5'}",
            "--overwrite",
            "--log=error",
        ]
        if ext_audio_file:
            cmd.append("--muted")
        proc = subprocess.run(
            cmd,
            cwd=str(self.remotion_dir),
            capture_output=True, text=True, timeout=240, shell=False,
        )
        if proc.returncode != 0 or not render_target.is_file():
            err_tail = (proc.stderr or proc.stdout or "")[-400:]
            return f"[ERROR] Remotion render failed: {redact_secrets(err_tail)}"

        if ext_audio_file:
            ok_m, err_m = self._merge_audio_file(render_target, ext_audio_file, out_mp4)
            try:
                render_target.unlink(missing_ok=True)
            except Exception:
                pass
            if not ok_m:
                return f"[ERROR] Audio merge failed: {redact_secrets(err_m)}"

        # Persist rendered_video path into plan JSON
        plan.rendered_video = str(out_mp4)
        (self.plans_dir / f"{plan.plan_id}.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        kb = out_mp4.stat().st_size // 1024
        mode_note = f", original audio merged from {ext_audio_file.name}" if ext_audio_file else ""
        return (
            f"[SUCCESS] Rendered {'HD final' if is_final else 'preview'} video for '{plan.plan_id}' ({comp_id}, {kb} KB{mode_note}): {out_mp4}"
        )

    def _load_plan(self, plan_id: str) -> EditPlan:
        pid = _safe_id(plan_id, "")
        if not pid:
            plans = sorted(self.plans_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if self.plans_dir.is_dir() else []
            if not plans:
                raise FileNotFoundError("No edit plans found. Run plan_edit first.")
            target = plans[0]
        else:
            target = self.plans_dir / f"{pid}.json"
        if not target.is_file():
            raise FileNotFoundError(f"Edit plan '{plan_id}' not found.")
        return EditPlan.model_validate_json(target.read_text(encoding="utf-8"))

    def _list_plans(self) -> str:
        if not self.plans_dir.is_dir():
            return "No saved edit plans yet."
        plans = sorted(self.plans_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not plans:
            return "No saved edit plans yet."
        lines = [f"Saved Edit Plans ({len(plans)}):"]
        for p in plans[:15]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                lines.append(f"- [{data.get('plan_id')}] ({data.get('template_id')}, {data.get('duration_sec')}s) {data.get('title')}")
            except Exception:
                lines.append(f"- [{p.stem}]")
        return "\n".join(lines)

    def _asset_map(self) -> Dict[str, Dict[str, Any]]:
        return {str(a["id"]): a for a in self._load_manifest() if isinstance(a, dict) and a.get("id")}

    def _write_remotion_bundle(self, plan: EditPlan) -> Path:
        """Copy active plan's real media/music/SFX/overlay/font into Remotion public/active_media/."""
        payload = plan.model_dump()
        media_dir = self.remotion_dir / "public" / "active_media"
        if media_dir.is_dir():
            shutil.rmtree(media_dir, ignore_errors=True)
        media_dir.mkdir(parents=True, exist_ok=True)
        assets = self._asset_map()

        def _stage(src_str: str, dest_name: str) -> str:
            p = Path(str(src_str or ""))
            if not p.is_file():
                return ""
            dst = media_dir / dest_name
            shutil.copy2(p, dst)
            return f"active_media/{dest_name}"

        # Stage scene images/videos (including extra_sources for split-screen & any media attached to text_card)
        for idx, sc in enumerate(payload.get("scenes") or []):
            src_str = sc.get("source", "")
            if src_str and Path(src_str).is_file() and sc.get("layout") != "black_title":
                ext = Path(src_str).suffix.lower()
                sc["publicUrl"] = _stage(src_str, f"scene_{idx}{ext}")
                if sc.get("kind") == "text_card":
                    sc["kind"] = "video" if ext in {".mp4", ".mov", ".mkv", ".webm", ".avi"} else "image"
            extra_urls: List[str] = []
            for eidx, ex in enumerate(sc.get("extra_sources") or []):
                if ex and Path(ex).is_file():
                    ext = Path(ex).suffix.lower()
                    rel = _stage(ex, f"scene_{idx}_extra_{eidx}{ext}")
                    if rel:
                        extra_urls.append(rel)
            sc["extraPublicUrls"] = extra_urls

        # Stage overlay, font, music, and SFX cues
        media_meta: Dict[str, Any] = {"overlayUrl": "", "fontUrl": "", "musicUrl": "", "sfx": []}
        if plan.overlay_asset_id in assets:
            ap = assets[plan.overlay_asset_id]["path"]
            media_meta["overlayUrl"] = _stage(ap, f"overlay{Path(ap).suffix.lower()}")
        if plan.font_asset_id in assets:
            ap = assets[plan.font_asset_id]["path"]
            media_meta["fontUrl"] = _stage(ap, f"font{Path(ap).suffix.lower()}")
        if plan.music_asset_id in assets:
            ap = assets[plan.music_asset_id]["path"]
            media_meta["musicUrl"] = _stage(ap, f"music{Path(ap).suffix.lower()}")
        for idx, cue in enumerate(payload.get("sfx_cues") or []):
            a = assets.get(cue.get("asset_id"))
            if a:
                rel = _stage(a["path"], f"sfx_{idx}{Path(a['path']).suffix.lower()}")
                if rel:
                    media_meta["sfx"].append({"at_sec": cue["at_sec"], "url": rel})

        payload["media"] = media_meta
        self.remotion_active_plan.parent.mkdir(parents=True, exist_ok=True)
        self.remotion_active_plan.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return self.remotion_active_plan

    def _build_kdenlive(self, plan_id: str = "") -> str:
        plan = self._load_plan(plan_id)
        out = self.kdenlive_dir / f"{plan.plan_id}.kdenlive"
        build_kdenlive_xml(plan, out, asset_map=self._asset_map())
        return f"[SUCCESS] Built live Kdenlive MLT project: {out} (template={plan.template_id}, {len(plan.scenes) or len(plan.clips)} scene(s), {len(plan.captions)} caption(s))."

    def _open_kdenlive(self, plan_id: str = "") -> str:
        kden = shutil.which("kdenlive")
        if not kden:
            return "[ERROR] Kdenlive is not installed yet. Run: sudo pacman -S kdenlive"
        plan = self._load_plan(plan_id)
        out = self.kdenlive_dir / f"{plan.plan_id}.kdenlive"
        build_kdenlive_xml(plan, out, asset_map=self._asset_map())
        subprocess.Popen([kden, str(out)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, shell=False)
        return f"[SUCCESS] Launched Kdenlive live with project: {out}"

    def _sync_remotion(self, plan_id: str = "") -> str:
        plan = self._load_plan(plan_id)
        self._write_remotion_bundle(plan)
        return f"[SUCCESS] Synced plan '{plan.plan_id}' + media assets to Remotion Studio ({self.remotion_active_plan}) — live preview will hot-reload!"

    def _open_remotion_studio(self) -> str:
        if not (self.remotion_dir / "node_modules").is_dir():
            return f"[ERROR] Remotion dependencies not installed. Run: cd {self.remotion_dir} && npm install"
        subprocess.Popen(
            ["npm", "run", "dev"],
            cwd=str(self.remotion_dir),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return "[SUCCESS] Started Remotion Studio live preview (http://localhost:3000)!"
