"""
Pro AI Media FX Engine for EZAN Video Studio.

Provides local, GPU-accelerated (RTX 4070 / CUDA with CPU fallback) computer-vision
building blocks using packages already installed in EZAN's venv (ultralytics YOLOv8,
OpenCV 5.0, NumPy, SciPy):
  - `detect_objects()`          : YOLOv8 object detection + bounding boxes + focal point
  - `detect_focal_point()`      : Smart framing center (cx, cy) normalized to [0..1]
  - `cutout_subject()`          : Foreground subject isolation -> transparent RGBA PNG
                                  (uses YOLO seed bbox + OpenCV GrabCut + soft edge feather;
                                  falls back to saliency/center-rect GrabCut when no YOLO class hits)
  - `remove_object_inpaint()`   : Content-aware fill / magic eraser via dilated mask + TELEA inpaint
  - `track_subject_path()`      : Frame-synced object motion tracking -> smooth `track_points`
                                  array (`[{"t": sec, "x": 0..1, "y": 0..1, "w": 0..1, "h": 0..1}]`)
                                  for Remotion motion-tracked kinetic typography.
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import requests

from config import BASE_DIR
from core.llm_providers import load_dotenv_file
from core.security import redact_secrets

_SPATIAL_MODELS = ("gemini-3.5-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite")

_YOLO_MODEL_CACHE: Dict[str, Any] = {}


def _get_yolo_model(weights: str = "yolov8n.pt") -> Optional[Any]:
    """Lazy-load YOLOv8 weights from repo root once (returns None cleanly if unavailable)."""
    if weights in _YOLO_MODEL_CACHE:
        return _YOLO_MODEL_CACHE[weights]
    try:
        from ultralytics import YOLO
        w_path = Path(weights)
        if not w_path.is_file():
            candidate = BASE_DIR / weights
            if candidate.is_file():
                w_path = candidate
            else:
                _YOLO_MODEL_CACHE[weights] = None
                return None
        model = YOLO(str(w_path))
        _YOLO_MODEL_CACHE[weights] = model
        return model
    except Exception:
        _YOLO_MODEL_CACHE[weights] = None
        return None


def detect_objects(
    image_path: Path,
    conf: float = 0.25,
    label_hint: str = "",
) -> List[Dict[str, Any]]:
    """Run YOLOv8 detection on an image and return boxes sorted by score/area."""
    if not image_path.is_file():
        return []
    img = cv2.imread(str(image_path))
    if img is None or img.size == 0:
        return []
    h, w = img.shape[:2]
    model = _get_yolo_model("yolov8n.pt")
    if model is None:
        return []
    try:
        results = model.predict(source=img, conf=conf, verbose=False)
    except Exception:
        return []

    hint = (label_hint or "").strip().lower()
    found: List[Dict[str, Any]] = []
    for res in results:
        names = res.names or {}
        boxes = getattr(res, "boxes", None)
        if boxes is None:
            continue
        for b in boxes:
            xyxy = b.xyxy[0].tolist()
            x1, y1, x2, y2 = [max(0.0, float(v)) for v in xyxy]
            x2, y2 = min(float(w), x2), min(float(h), y2)
            bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
            cls_id = int(b.cls[0].item())
            score = float(b.conf[0].item())
            label = str(names.get(cls_id, cls_id))
            if hint and hint not in label.lower():
                continue
            found.append({
                "label": label,
                "confidence": round(score, 3),
                "bbox_px": [int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))],
                "cx": round(((x1 + x2) / 2.0) / max(1.0, w), 4),
                "cy": round(((y1 + y2) / 2.0) / max(1.0, h), 4),
                "nw": round(bw / max(1.0, w), 4),
                "nh": round(bh / max(1.0, h), 4),
                "area_ratio": round((bw * bh) / max(1.0, w * h), 4),
            })
    found.sort(key=lambda d: (d["confidence"] * 0.65 + min(1.0, d["area_ratio"] * 2.0) * 0.35), reverse=True)
    return found


def detect_focal_point(image_path: Path, label_hint: str = "") -> Tuple[float, float]:
    """Return normalized (fx, fy) focal center for smart object-position cropping."""
    dets = detect_objects(image_path, conf=0.22, label_hint=label_hint)
    if dets:
        return dets[0]["cx"], dets[0]["cy"]
    # Fallback: simple gradient-energy centroid so off-center hero subjects stay framed
    img = cv2.imread(str(image_path))
    if img is None or img.size == 0:
        return 0.5, 0.5
    small = cv2.resize(img, (160, 160), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    mag = np.where(mag > np.percentile(mag, 75), mag, 0.0)
    total = float(np.sum(mag))
    if total <= 1e-3:
        return 0.5, 0.5
    yy, xx = np.mgrid[0:160, 0:160]
    fx = float(np.sum(xx * mag) / total) / 160.0
    fy = float(np.sum(yy * mag) / total) / 160.0
    return round(max(0.15, min(0.85, fx)), 3), round(max(0.15, min(0.85, fy)), 3)


def _feather_alpha(mask_u8: np.ndarray, blur_px: int = 5) -> np.ndarray:
    """Clean specks, fill interior holes (logos/eyes stay solid!), and soften edges."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    cleaned = cv2.morphologyEx(mask_u8, cv2.MORPH_OPEN, kernel, iterations=1)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, kernel, iterations=2)
    # Fill interior holes inside significant foreground blobs so dark emblems/logos stay 100% opaque
    h, w = cleaned.shape[:2]
    min_area = max(120.0, float(h * w) * 0.004)
    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(cleaned)
    for cnt in contours:
        if cv2.contourArea(cnt) >= min_area:
            cv2.drawContours(filled, [cnt], -1, 255, thickness=-1)
    if int(np.count_nonzero(filled)) > 0:
        cleaned = filled
    k = max(3, blur_px if blur_px % 2 == 1 else blur_px + 1)
    return cv2.GaussianBlur(cleaned, (k, k), 0)


def cutout_subject(
    image_path: Path,
    out_png: Path,
    label_hint: str = "",
    bbox_px: Optional[Tuple[int, int, int, int]] = None,
    grabcut_iters: int = 5,
    feather_px: int = 7,
) -> Dict[str, Any]:
    """Isolate the foreground subject into a transparent RGBA PNG (YOLO-seeded GrabCut + soft feather)."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise ValueError(f"Could not decode image: {image_path}")

    h, w = img.shape[:2]
    # Work on a reasonable working scale for fast high-quality GrabCut (upscale mask back to native res)
    max_side = 768
    scale = min(1.0, float(max_side) / float(max(w, h)))
    work = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1.0 else img.copy()
    wh, ww = work.shape[:2]

    chosen_label = "auto_center"
    rect: Tuple[int, int, int, int]
    if bbox_px is not None:
        x1, y1, x2, y2 = bbox_px
        rx1 = max(1, int(round(x1 * scale)))
        ry1 = max(1, int(round(y1 * scale)))
        rx2 = min(ww - 2, int(round(x2 * scale)))
        ry2 = min(wh - 2, int(round(y2 * scale)))
        rect = (rx1, ry1, max(10, rx2 - rx1), max(10, ry2 - ry1))
        chosen_label = "user_bbox"
    else:
        dets = detect_objects(image_path, conf=0.20, label_hint=label_hint)
        if dets:
            x1, y1, x2, y2 = dets[0]["bbox_px"]
            pad_x = int(round((x2 - x1) * 0.06))
            pad_y = int(round((y2 - y1) * 0.06))
            rx1 = max(1, int(round((x1 - pad_x) * scale)))
            ry1 = max(1, int(round((y1 - pad_y) * scale)))
            rx2 = min(ww - 2, int(round((x2 + pad_x) * scale)))
            ry2 = min(wh - 2, int(round((y2 + pad_y) * scale)))
            rect = (rx1, ry1, max(10, rx2 - rx1), max(10, ry2 - ry1))
            chosen_label = dets[0]["label"]
        else:
            # Smart generous center box preserving subject margins
            mx, my = max(2, int(ww * 0.08)), max(2, int(wh * 0.08))
            rect = (mx, my, max(10, ww - 2 * mx), max(10, wh - 2 * my))

    mask = np.zeros((wh, ww), np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(work, mask, rect, bgd_model, fgd_model, max(2, grabcut_iters), cv2.GC_INIT_WITH_RECT)
        fg_mask = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except Exception:
        # Ultra-safe fallback to soft elliptical mask on rect
        fg_mask = np.zeros((wh, ww), np.uint8)
        rx, ry, rw, rh = rect
        cv2.ellipse(fg_mask, (rx + rw // 2, ry + rh // 2), (max(1, rw // 2), max(1, rh // 2)), 0, 0, 360, 255, -1)

    fg_ratio = float(np.mean(fg_mask > 127))
    if fg_ratio < 0.02:
        # Retry with slightly larger rect if GrabCut starved
        rx, ry, rw, rh = rect
        pad_mask = np.zeros((wh, ww), np.uint8)
        cv2.ellipse(pad_mask, (rx + rw // 2, ry + rh // 2), (max(1, rw // 2), max(1, rh // 2)), 0, 0, 360, 255, -1)
        fg_mask = pad_mask
        fg_ratio = float(np.mean(fg_mask > 127))

    if scale < 1.0:
        fg_mask = cv2.resize(fg_mask, (w, h), interpolation=cv2.INTER_LINEAR)
    alpha = _feather_alpha(fg_mask, blur_px=feather_px)

    bgra = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    bgra[:, :, 3] = alpha
    out_png.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_png), bgra)
    return {
        "out_png": str(out_png),
        "width": w,
        "height": h,
        "label": chosen_label,
        "foreground_ratio": round(fg_ratio, 3),
    }


def remove_object_inpaint(
    image_path: Path,
    out_path: Path,
    label_hint: str = "",
    bbox_px: Optional[Tuple[int, int, int, int]] = None,
    dilate_px: int = 15,
    inpaint_radius: int = 7,
) -> Dict[str, Any]:
    """Remove an object cleanly via content-aware fill (OpenCV TELEA inpainting)."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise ValueError(f"Could not decode image: {image_path}")
    h, w = img.shape[:2]
    removed_label = "none"
    target_box: Optional[Tuple[int, int, int, int]] = None

    if bbox_px is not None:
        target_box = bbox_px
        removed_label = "user_bbox"
    else:
        dets = detect_objects(image_path, conf=0.22, label_hint=label_hint)
        if dets:
            x1, y1, x2, y2 = dets[0]["bbox_px"]
            target_box = (x1, y1, x2, y2)
            removed_label = dets[0]["label"]

    if target_box is None:
        raise ValueError(f"No matching object found to remove (label_hint={label_hint!r}).")

    x1, y1, x2, y2 = target_box
    x1, y1 = max(0, int(x1)), max(0, int(y1))
    x2, y2 = min(w, int(x2)), min(h, int(y2))
    mask = np.zeros((h, w), np.uint8)
    mask[y1:y2, x1:x2] = 255
    k = max(3, dilate_px if dilate_px % 2 == 1 else dilate_px + 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    mask = cv2.dilate(mask, kernel, iterations=1)

    result = cv2.inpaint(img, mask, inpaintRadius=max(2, inpaint_radius), flags=cv2.INPAINT_TELEA)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), result)
    return {
        "out_path": str(out_path),
        "removed_label": removed_label,
        "bbox_px": [x1, y1, x2, y2],
    }


def track_subject_path(
    video_path: Path,
    label_hint: str = "",
    max_samples: int = 48,
    conf: float = 0.25,
) -> List[Dict[str, float]]:
    """Track the primary subject across a video clip and emit smoothed normalized track_points."""
    if not video_path.is_file():
        return []
    model = _get_yolo_model("yolov8n.pt")
    if model is None:
        return []
    cap = cv2.VideoCapture(str(video_path))
    raw_pts: List[Dict[str, float]] = []
    try:
        if not cap.isOpened():
            return []
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = float(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1.0)
        h = float(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1.0)
        if total <= 0:
            return []
        step = max(1, total // max(2, max_samples))
        hint = (label_hint or "").strip().lower()
        for f_idx in range(0, total, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, f_idx)
            ret, frame = cap.read()
            if not ret or frame is None:
                continue
            results = model.predict(source=frame, conf=conf, verbose=False)
            best = None
            best_score = -1.0
            for res in results:
                names = res.names or {}
                boxes = getattr(res, "boxes", None)
                if boxes is None:
                    continue
                for b in boxes:
                    cls_id = int(b.cls[0].item())
                    label = str(names.get(cls_id, cls_id))
                    if hint and hint not in label.lower():
                        continue
                    score = float(b.conf[0].item())
                    if score > best_score:
                        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
                        best = {
                            "t": round(f_idx / max(1.0, fps), 2),
                            "x": round(max(0.05, min(0.95, ((x1 + x2) / 2.0) / w)), 4),
                            "y": round(max(0.05, min(0.95, ((y1 + y2) / 2.0) / h)), 4),
                            "w": round(max(0.01, min(1.0, (x2 - x1) / w)), 4),
                            "h": round(max(0.01, min(1.0, (y2 - y1) / h)), 4),
                        }
                        best_score = score
            if best is not None:
                raw_pts.append(best)
    finally:
        cap.release()

    if len(raw_pts) < 3:
        return raw_pts
    # Smooth jitter with simple bidirectional EMA
    smoothed = [dict(p) for p in raw_pts]
    alpha = 0.42
    for i in range(1, len(smoothed)):
        smoothed[i]["x"] = round(alpha * smoothed[i]["x"] + (1 - alpha) * smoothed[i - 1]["x"], 4)
        smoothed[i]["y"] = round(alpha * smoothed[i]["y"] + (1 - alpha) * smoothed[i - 1]["y"], 4)
    return smoothed


def _clamp_num(val: Any, default: float, lo: float, hi: float) -> float:
    try:
        v = float(val)
    except (TypeError, ValueError):
        v = default
    return round(max(lo, min(hi, v)), 2)


def cutout_with_cloud_box(
    image_path: Path,
    out_png: Path,
    box_2d: List[float],
    grabcut_iters: int = 5,
    feather_px: int = 7,
    refine_bokeh: bool = False,
) -> Dict[str, Any]:
    """Run hole-free GrabCut cutout seeded by Cloud Gemini's exact [ymin, xmin, ymax, xmax] (0-1000) box."""
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise ValueError(f"Could not decode image: {image_path}")
    h, w = img.shape[:2]
    if len(box_2d) == 4:
        ymin, xmin, ymax, xmax = [max(0.0, min(1000.0, float(v))) for v in box_2d]
        px_box = (
            int(round(xmin * w / 1000.0)),
            int(round(ymin * h / 1000.0)),
            int(round(xmax * w / 1000.0)),
            int(round(ymax * h / 1000.0)),
        )
    else:
        px_box = None
    info = cutout_subject(image_path, out_png, bbox_px=px_box, grabcut_iters=grabcut_iters, feather_px=feather_px)
    if refine_bokeh and float(info.get("foreground_ratio", 0.0)) > 0.35:
        rgba = cv2.imread(str(out_png), cv2.IMREAD_UNCHANGED)
        if rgba is not None and rgba.shape[2] == 4:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
            gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            sharp = cv2.GaussianBlur(np.sqrt(gx * gx + gy * gy), (15, 15), 0)
            mask = np.where(rgba[:, :, 3] > 127, cv2.GC_PR_FGD, cv2.GC_BGD).astype(np.uint8)
            smooth_upper = np.zeros((h, w), dtype=bool)
            smooth_upper[:int(h * 0.60), :int(w * 0.45)] = sharp[:int(h * 0.60), :int(w * 0.45)] < 18.0
            if int(np.count_nonzero(smooth_upper)) > int(h * w * 0.04):
                mask[smooth_upper] = cv2.GC_BGD
                scale = min(1.0, 768.0 / float(max(w, h)))
                sw, sh = max(1, int(w * scale)), max(1, int(h * scale))
                work = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
                wmask = cv2.resize(mask, (sw, sh), interpolation=cv2.INTER_NEAREST)
                bgd = np.zeros((1, 65), np.float64)
                fgd = np.zeros((1, 65), np.float64)
                try:
                    cv2.grabCut(work, wmask, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
                    fg = np.where((wmask == cv2.GC_FGD) | (wmask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
                    fg = cv2.resize(fg, (w, h), interpolation=cv2.INTER_LINEAR)
                    alpha = _feather_alpha(fg, blur_px=max(3, feather_px - 2))
                    bgra = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
                    bgra[:, :, 3] = alpha
                    cv2.imwrite(str(out_png), bgra)
                    info["foreground_ratio"] = round(float(np.mean(alpha > 127)), 3)
                    info["bokeh_refined"] = True
                except Exception:
                    pass
    return info


_DEFAULT_CAR_COMPONENTS = (
    "full_car",
    "left_headlight",
    "right_headlight",
    "front_wheel",
    "rear_wheel",
    "logo",
    "grille",
    "spoiler",
    "side_mirror",
    "left_taillight",
    "right_taillight",
)


def detect_components(
    image_path: Path,
    targets: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Use Cloud Gemini Vision to detect individual car/object components with exact
    [ymin, xmin, ymax, xmax] (0-1000) bounding boxes, anchor pivot points (x_pct, y_pct),
    and local 3D surface tilt angles (tilt_x_deg, tilt_y_deg).
    """
    load_dotenv_file()
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    img_p = Path(image_path)
    if not api_key or not img_p.is_file():
        return {"image": img_p.name, "components": []}
    img = cv2.imread(str(img_p))
    if img is None or img.size == 0:
        return {"image": img_p.name, "components": []}
    h, w = img.shape[:2]
    scale = min(1.0, 640.0 / float(max(w, h)))
    work = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1.0 else img
    ok, buf = cv2.imencode(".jpg", work, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
    if not ok:
        return {"image": img_p.name, "components": []}

    wanted = [str(t).strip().lower() for t in (targets or list(_DEFAULT_CAR_COMPONENTS)) if str(t).strip()]
    parts = [
        {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.tobytes()).decode("ascii")}},
        {"text": (
            f"Analyze [{img_p.name}] ({w}x{h}) as an automotive VFX compositor & motion-tracking artist.\n"
            f"Detect ALL clearly visible components from this list: {', '.join(wanted)}.\n"
            "For EACH visible component return:\n"
            "- `label`: exact component name (e.g. \"left_headlight\", \"right_headlight\", \"front_wheel\", \"logo\", \"full_car\", \"spoiler\", \"left_taillight\")\n"
            "- `box_2d`: TIGHT bounding box [ymin, xmin, ymax, xmax] in 0-1000 coordinates\n"
            "- `anchor_x_pct`: exact center pivot X (0-100) — e.g. center of headlight lens/DRL, hub of wheel, center of pony logo\n"
            "- `anchor_y_pct`: exact center pivot Y (0-100)\n"
            "- `tilt_x_deg` (-45..45), `tilt_y_deg` (-45..45): local 3D surface angle of that component facing the camera\n"
            "- `confidence` (0..1)\n"
            "Return ONLY strict JSON: {\"image\": str, \"components\": [{\"label\": str, \"box_2d\": [ymin,xmin,ymax,xmax], "
            "\"anchor_x_pct\": float, \"anchor_y_pct\": float, \"tilt_x_deg\": float, \"tilt_y_deg\": float, \"confidence\": float}]}"
        )},
    ]

    last_err = ""
    for model_name in _SPATIAL_MODELS:
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                },
                timeout=45,
            )
            if resp.status_code != 200:
                last_err = f"{model_name} HTTP {resp.status_code}: {redact_secrets(resp.text[:180])}"
                continue
            cands = resp.json().get("candidates") or []
            if not cands:
                continue
            raw_txt = "".join(str(p.get("text") or "") for p in (cands[0].get("content") or {}).get("parts") or []).strip()
            if raw_txt.startswith("```"):
                raw_txt = re.sub(r"^```(?:json)?\s*", "", raw_txt, flags=re.IGNORECASE)
                raw_txt = re.sub(r"\s*```$", "", raw_txt)
            data = json.loads(raw_txt)
            comps: List[Dict[str, Any]] = []
            for item in (data.get("components") or []):
                if not isinstance(item, dict):
                    continue
                label = str(item.get("label") or "").strip().lower()
                raw_box = item.get("box_2d") or []
                if not label or len(raw_box) != 4:
                    continue
                clean_box = [_clamp_num(v, 0.0, 0.0, 1000.0) for v in raw_box[:4]]
                ymin, xmin, ymax, xmax = clean_box
                if ymax <= ymin or xmax <= xmin:
                    continue
                cx_fallback = (xmin + xmax) / 20.0
                cy_fallback = (ymin + ymax) / 20.0
                comps.append({
                    "label": label[:48],
                    "box_2d": clean_box,
                    "anchor_x_pct": _clamp_num(item.get("anchor_x_pct"), cx_fallback, 1.0, 99.0),
                    "anchor_y_pct": _clamp_num(item.get("anchor_y_pct"), cy_fallback, 1.0, 99.0),
                    "tilt_x_deg": _clamp_num(item.get("tilt_x_deg"), 0.0, -45.0, 45.0),
                    "tilt_y_deg": _clamp_num(item.get("tilt_y_deg"), 0.0, -45.0, 45.0),
                    "confidence": _clamp_num(item.get("confidence"), 0.8, 0.0, 1.0),
                })
            return {"image": img_p.name, "width": w, "height": h, "components": comps}
        except Exception as exc:
            last_err = f"{model_name}: {redact_secrets(str(exc))}"
            continue
    raise RuntimeError(f"Cloud Gemini component detection failed: {last_err}")


def extract_component_layer(
    image_path: Path,
    out_png: Path,
    box_2d: List[float],
    label: str = "component",
    full_canvas: bool = True,
    grabcut_iters: int = 5,
    feather_px: int = 5,
    fg_mask_png: Optional[Path] = None,
) -> Dict[str, Any]:
    """Extract an individual component (headlight, wheel, logo, mirror, spoiler) into an
    independent transparent RGBA PNG preserving original proportions and details.
    When `full_canvas=True`, outputs at native image dimensions so it registers 1:1 in Remotion!
    """
    img_p = Path(image_path)
    img = cv2.imread(str(img_p), cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise ValueError(f"Could not decode image: {img_p}")
    h, w = img.shape[:2]
    if len(box_2d) != 4:
        raise ValueError("box_2d must have 4 coordinates [ymin, xmin, ymax, xmax] in 0-1000")
    ymin, xmin, ymax, xmax = [max(0.0, min(1000.0, float(v))) for v in box_2d]
    x1 = max(0, int(round(xmin * w / 1000.0)))
    y1 = max(0, int(round(ymin * h / 1000.0)))
    x2 = min(w, int(round(xmax * w / 1000.0)))
    y2 = min(h, int(round(ymax * h / 1000.0)))
    bw, bh = max(2, x2 - x1), max(2, y2 - y1)

    # Small components (headlights/wheels/logos) get tight GrabCut on padded local crop for sharp detail!
    pad_x = max(6, int(round(bw * 0.14)))
    pad_y = max(6, int(round(bh * 0.14)))
    cx1, cy1 = max(0, x1 - pad_x), max(0, y1 - pad_y)
    cx2, cy2 = min(w, x2 + pad_x), min(h, y2 + pad_y)
    crop = img[cy1:cy2, cx1:cx2]
    ch, cw = crop.shape[:2]

    rx = max(1, x1 - cx1)
    ry = max(1, y1 - cy1)
    rw = max(4, min(cw - rx - 1, bw))
    rh = max(4, min(ch - ry - 1, bh))
    rect = (rx, ry, rw, rh)

    local_mask = np.zeros((ch, cw), np.uint8)
    try:
        bgd = np.zeros((1, 65), np.float64)
        fgd = np.zeros((1, 65), np.float64)
        cv2.grabCut(crop, local_mask, rect, bgd, fgd, max(2, grabcut_iters), cv2.GC_INIT_WITH_RECT)
        fg = np.where((local_mask == cv2.GC_FGD) | (local_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except Exception:
        fg = np.zeros((ch, cw), np.uint8)

    # Guard against tiny bright headlight lenses/emblems starving under GrabCut
    box_area = max(1, rw * rh)
    if float(np.count_nonzero(fg)) / float(box_area) < 0.25:
        fg = np.zeros((ch, cw), np.uint8)
        if "wheel" in label.lower():
            cv2.ellipse(fg, (rx + rw // 2, ry + rh // 2), (max(1, rw // 2), max(1, rh // 2)), 0, 0, 360, 255, -1)
        else:
            cv2.rectangle(fg, (rx, ry), (rx + rw, ry + rh), 255, -1)

    alpha_crop = _feather_alpha(fg, blur_px=feather_px)
    if full_canvas:
        full_alpha = np.zeros((h, w), np.uint8)
        full_alpha[cy1:cy2, cx1:cx2] = alpha_crop
    else:
        full_alpha = alpha_crop

    # Optional parent subject cutout mask intersection removes background sky/trees inside component box!
    if fg_mask_png is not None and Path(fg_mask_png).is_file():
        pm = cv2.imread(str(fg_mask_png), cv2.IMREAD_UNCHANGED)
        if pm is not None and pm.ndim == 3 and pm.shape[2] == 4:
            p_alpha = pm[:, :, 3]
            if full_canvas and p_alpha.shape[:2] == (h, w):
                full_alpha = cv2.bitwise_and(full_alpha, p_alpha)
            elif not full_canvas and p_alpha.shape[:2] == (h, w):
                full_alpha = cv2.bitwise_and(full_alpha, p_alpha[cy1:cy2, cx1:cx2])

    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if full_canvas:
        bgra = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
        bgra[:, :, 3] = full_alpha
        cv2.imwrite(str(out_png), bgra)
    else:
        bgra = cv2.cvtColor(crop, cv2.COLOR_BGR2BGRA)
        bgra[:, :, 3] = full_alpha
        cv2.imwrite(str(out_png), bgra)

    return {
        "label": label,
        "out_png": str(out_png),
        "width": w if full_canvas else cw,
        "height": h if full_canvas else ch,
        "bbox_px": [x1, y1, x2, y2],
        "anchor_x_pct": round(((x1 + x2) / 2.0) * 100.0 / max(1.0, w), 2),
        "anchor_y_pct": round(((y1 + y2) / 2.0) * 100.0 / max(1.0, h), 2),
        "nw": round(bw / max(1.0, w), 4),
        "nh": round(bh / max(1.0, h), 4),
        "full_canvas": full_canvas,
    }


def track_anchor_point(
    video_path: Path,
    anchor_x_pct: float,
    anchor_y_pct: float,
    max_samples: int = 60,
) -> List[Dict[str, float]]:
    """Track a specific anchor point (e.g., headlight, wheel hub, logo) across video frames
    using Lucas-Kanade pyramidal optical flow so orbiting typography never drifts.
    """
    vp = Path(video_path)
    if not vp.is_file():
        return []
    cap = cv2.VideoCapture(str(vp))
    pts_out: List[Dict[str, float]] = []
    try:
        if not cap.isOpened():
            return []
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        w = float(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1.0)
        h = float(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1.0)
        ret, prev_frame = cap.read()
        if not ret or prev_frame is None:
            return []
        prev_gray = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
        px = max(2.0, min(w - 3.0, (float(anchor_x_pct) / 100.0) * w))
        py = max(2.0, min(h - 3.0, (float(anchor_y_pct) / 100.0) * h))
        p0 = np.array([[[px, py]]], dtype=np.float32)
        pts_out.append({"t": 0.0, "x": round(px / w, 4), "y": round(py / h, 4)})
        lk_params = dict(
            winSize=(25, 25),
            maxLevel=3,
            criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 15, 0.03),
        )
        stride = max(1, total // max(2, max_samples)) if total > 0 else 1
        f_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret or frame is None:
                break
            f_idx += 1
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            p1, st, _err = cv2.calcOpticalFlowPyrLK(prev_gray, gray, p0, None, **lk_params)
            if p1 is not None and st is not None and int(st[0, 0]) == 1:
                nx = max(2.0, min(w - 3.0, float(p1[0, 0, 0])))
                ny = max(2.0, min(h - 3.0, float(p1[0, 0, 1])))
                p0 = np.array([[[nx, ny]]], dtype=np.float32)
                if f_idx % stride == 0 or f_idx == total - 1:
                    pts_out.append({
                        "t": round(f_idx / max(1.0, fps), 2),
                        "x": round(nx / w, 4),
                        "y": round(ny / h, 4),
                    })
            prev_gray = gray
    finally:
        cap.release()
    return pts_out


def analyze_spatial_surfaces(image_paths: List[Path]) -> Dict[str, Dict[str, Any]]:
    """Ask Cloud Gemini Vision to detect hero subject box, 3D surface plane angles,
    empty negative-space text anchor, and circular orbit/portal center for each image.
    """
    load_dotenv_file()
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key or not image_paths:
        return {}

    parts: List[Dict[str, Any]] = []
    valid_paths = [Path(p) for p in image_paths if Path(p).is_file()][:10]
    if not valid_paths:
        return {}

    for mp in valid_paths:
        img = cv2.imread(str(mp))
        if img is None or img.size == 0:
            continue
        h, w = img.shape[:2]
        scale = min(1.0, 512.0 / float(max(w, h)))
        if scale < 1.0:
            img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            continue
        parts.append({"text": f"[{mp.name}]"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.tobytes()).decode("ascii")}})

    if not parts:
        return {}

    parts.append({"text": (
        "You are an elite After Effects spatial compositing & motion-tracking director.\n"
        "For EACH image above, analyze:\n"
        "1. `subject_box_2d`: EXACT hero subject bounding box [ymin, xmin, ymax, xmax] in 0-1000 coordinates "
        "(INCLUDE attached splashes, falling beans, steam, or car spoilers as part of the hero!).\n"
        "2. `surface_type`: best surface plane for typography: \"dark_studio\" | \"back_wall\" | \"tabletop\" | \"open_sky\" | \"diagonal_plane\".\n"
        "3. `text_x_pct` / `text_y_pct` (15-85): EXACT empty negative-space anchor so typography sits cleanly WITHOUT covering the main focal point.\n"
        "4. `rotate_x_deg` (-28..28), `rotate_y_deg` (-28..28), `rotate_z_deg` (-14..14): subtle realistic 3D perspective angles aligned with the real surface plane.\n"
        "5. `orbit_x_pct` / `orbit_y_pct` (15-85) & `orbit_radius_pct` (14-38): EXACT center & radius of the best circular focal feature "
        "(e.g., floating coffee bean, cup rim, car wheel, headlight) for circular text orbit & portal wipe!\n"
        "6. `recommend_behind_subject`: true ONLY when depth layering behind the hero looks cleaner than sitting in negative space.\n\n"
        "Return ONLY strict JSON: {\"analyses\": [{\"image\": str, \"subject_label\": str, \"subject_box_2d\": [ymin,xmin,ymax,xmax], "
        "\"surface_type\": str, \"text_x_pct\": float, \"text_y_pct\": float, "
        "\"rotate_x_deg\": float, \"rotate_y_deg\": float, \"rotate_z_deg\": float, "
        "\"orbit_x_pct\": float, \"orbit_y_pct\": float, \"orbit_radius_pct\": float, "
        "\"recommend_behind_subject\": bool, \"reason\": str}]}"
    )})

    valid_surfaces = {"dark_studio", "back_wall", "tabletop", "open_sky", "diagonal_plane"}
    last_err = ""
    for model_name in _SPATIAL_MODELS:
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                headers={"x-goog-api-key": api_key},
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                },
                timeout=45,
            )
            if resp.status_code != 200:
                last_err = f"{model_name} HTTP {resp.status_code}: {redact_secrets(resp.text[:180])}"
                continue
            cands = resp.json().get("candidates") or []
            if not cands:
                continue
            c_parts = (cands[0].get("content") or {}).get("parts") or []
            raw_txt = "".join(str(p.get("text") or "") for p in c_parts).strip()
            if raw_txt.startswith("```"):
                raw_txt = re.sub(r"^```(?:json)?\s*", "", raw_txt, flags=re.IGNORECASE)
                raw_txt = re.sub(r"\s*```$", "", raw_txt)
            data = json.loads(raw_txt)
            out: Dict[str, Dict[str, Any]] = {}
            for item in (data.get("analyses") or []):
                if not isinstance(item, dict):
                    continue
                img_name = str(item.get("image") or "").strip()
                if not img_name:
                    continue
                raw_box = item.get("subject_box_2d") or []
                clean_box = [_clamp_num(v, 0.0, 0.0, 1000.0) for v in raw_box[:4]] if len(raw_box) == 4 else []
                stype = str(item.get("surface_type") or "dark_studio").strip().lower()
                out[img_name] = {
                    "subject_label": str(item.get("subject_label") or "")[:80],
                    "subject_box_2d": clean_box,
                    "surface_type": stype if stype in valid_surfaces else "dark_studio",
                    "text_x_pct": _clamp_num(item.get("text_x_pct"), 50.0, 15.0, 85.0),
                    "text_y_pct": _clamp_num(item.get("text_y_pct"), 50.0, 15.0, 85.0),
                    "rotate_x_deg": _clamp_num(item.get("rotate_x_deg"), 0.0, -28.0, 28.0),
                    "rotate_y_deg": _clamp_num(item.get("rotate_y_deg"), 0.0, -28.0, 28.0),
                    "rotate_z_deg": _clamp_num(item.get("rotate_z_deg"), 0.0, -14.0, 14.0),
                    "orbit_x_pct": _clamp_num(item.get("orbit_x_pct"), 50.0, 15.0, 85.0),
                    "orbit_y_pct": _clamp_num(item.get("orbit_y_pct"), 50.0, 15.0, 85.0),
                    "orbit_radius_pct": _clamp_num(item.get("orbit_radius_pct"), 26.0, 14.0, 38.0),
                    "recommend_behind_subject": bool(item.get("recommend_behind_subject", False)),
                    "reason": str(item.get("reason") or "")[:140],
                }
            return out
        except Exception as exc:
            last_err = f"{model_name}: {redact_secrets(str(exc))}"
            continue
    raise RuntimeError(f"Cloud Gemini spatial analysis failed: {last_err}")
