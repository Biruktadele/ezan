"""
FastAPI + WebSocket Backend Server for the J.A.R.V.I.S. Mark-VII Electron HUD.
Exposes AssistantBrain (Ollama + Tools + RAG + Session Checkpoints) and JarvisEyes (YOLOv8).
"""

import asyncio
import base64
import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import requests
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from config import (
    AUTO_RESTORE_SESSION,
    DATA_DIR,
    LLM_NUM_CTX,
    OLLAMA_HOST,
    OLLAMA_KEEP_ALIVE,
    VISION_CONF_THRESHOLD,
    WEBCAM_DEVICE_INDEX,
)
from core.brain import AssistantBrain
from core.daemon import JarvisMonitorDaemon
from core.memory import JarvisMemory
from core.security import ALLOWED_LOCAL_ORIGINS, is_allowed_origin
from core.session_memory import SessionMemoryManager

app = FastAPI(title="EZAN Backend API", version="2.0.0")
logger = logging.getLogger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_LOCAL_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

# Shared runtime singletons
_lock = threading.Lock()
_session_memory = SessionMemoryManager()
_rag_memory = JarvisMemory()
_brain = AssistantBrain(
    enable_tools=True,
    session_memory=_session_memory,
    persist_session=True,
    auto_restore=AUTO_RESTORE_SESSION,
)
_monitor = JarvisMonitorDaemon()
_monitor.start_background(interval_sec=45.0)
_eyes = None
_ollama_health_cache = {"ok": False, "ts": 0.0}


def _warmup_active_model():
    """Pre-load the active LLM into RTX 4070 VRAM in the background to remove cold-start latency."""
    try:
        import ollama
        ollama.chat(
            model=_brain.model,
            messages=[],
            keep_alive=OLLAMA_KEEP_ALIVE,
            options={"num_ctx": LLM_NUM_CTX},
        )
    except Exception:
        pass


threading.Thread(target=_warmup_active_model, daemon=True, name="ezan-warmup").start()


def get_eyes():
    global _eyes
    if _eyes is None:
        from core.eyes import JarvisEyes
        _eyes = JarvisEyes()
    return _eyes


def check_ollama_online(ttl_sec: float = 5.0) -> bool:
    now = time.monotonic()
    if now - _ollama_health_cache["ts"] < ttl_sec:
        return _ollama_health_cache["ok"]
    ok = False
    try:
        r = requests.get(f"{OLLAMA_HOST}/api/tags", timeout=0.8)
        ok = r.status_code == 200
    except Exception:
        ok = False
    _ollama_health_cache["ok"] = ok
    _ollama_health_cache["ts"] = now
    return ok


class ChatRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=20000)


class SessionRestoreRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=128)


class ModelConfigRequest(BaseModel):
    mode: Optional[str] = Field(default=None, max_length=32)
    localModel: Optional[str] = Field(default=None, max_length=128)
    cloudProvider: Optional[str] = Field(default=None, max_length=32)
    cloudModel: Optional[str] = Field(default=None, max_length=128)


@app.get("/health")
def health():
    return {
        "ok": True,
        "model": _brain.model,
        "llmMode": _brain.router.mode,
        "activeProvider": _brain.last_provider,
        "sessionId": _brain.session_id,
        "sessionTitle": _brain.session_title,
        "ollamaConnected": check_ollama_online(),
        "dbReady": True,
        "chromaReady": _rag_memory is not None,
    }


@app.get("/api/model")
def get_model_config():
    return {"ok": True, **_brain.get_model_status(list_local_models=True)}


@app.post("/api/model")
def update_model_config(body: ModelConfigRequest):
    with _lock:
        try:
            if body.localModel:
                _brain.set_local_model(body.localModel)
            status = _brain.router.configure(
                mode=body.mode,
                local_model=body.localModel,
                cloud_provider=body.cloudProvider,
                cloud_model=body.cloudModel,
            )
            status["lastProvider"] = _brain.last_provider
            status["lastModel"] = _brain.last_model
            status["lastRouteReason"] = _brain.last_route_reason
            return {"ok": True, **status}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}


@app.get("/api/messages")
def get_messages():
    with _lock:
        return {
            "ok": True,
            "sessionId": _brain.session_id,
            "sessionTitle": _brain.session_title,
            "messages": _brain.get_display_messages(),
        }


@app.get("/api/sessions")
def list_sessions():
    sessions = _session_memory.list_sessions(limit=20)
    return {
        "ok": True,
        "activeSessionId": _brain.session_id,
        "sessions": sessions,
    }


@app.post("/api/sessions/new")
def new_session():
    with _lock:
        sid = _brain.new_session()
        return {"ok": True, "sessionId": sid, "sessionTitle": _brain.session_title}


@app.post("/api/sessions/restore")
def restore_session(body: SessionRestoreRequest):
    with _lock:
        ok = _brain.restore_session(body.session_id)
        return {
            "ok": ok,
            "sessionId": _brain.session_id,
            "sessionTitle": _brain.session_title,
            "messages": _brain.get_display_messages() if ok else [],
        }


@app.get("/api/memories")
def list_memories():
    episodes = _session_memory.list_episodes(limit=20)
    return {"ok": True, "episodes": episodes}


class ReminderCreateRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    in_minutes: Optional[float] = Field(default=None, ge=0.0, le=525600.0)
    at_time: Optional[str] = Field(default=None, max_length=64)


_UPLOAD_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
_UPLOAD_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_UPLOAD_ALLOWED_EXTS = _UPLOAD_VIDEO_EXTS | _UPLOAD_IMAGE_EXTS
_UPLOAD_DIR = DATA_DIR / "video_studio" / "uploads"
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_UPLOAD_B64_CHARS = 140 * 1024 * 1024  # ~100 MB raw


class MediaUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=180)
    contentBase64: str = Field(..., min_length=1, max_length=_MAX_UPLOAD_B64_CHARS)


class StudioPlanRequest(BaseModel):
    paths: List[str] = Field(default_factory=list)
    templateId: str = Field(default="auto", max_length=40)
    goal: str = Field(default="", max_length=500)
    autoRender: bool = Field(default=True)


class StudioReviseRequest(BaseModel):
    planId: str = Field(default="", max_length=64)
    feedback: str = Field(..., min_length=1, max_length=600)
    autoRender: bool = Field(default=True)


class StudioRenderRequest(BaseModel):
    planId: str = Field(default="", max_length=64)
    quality: str = Field(default="preview", max_length=16)


class StudioOpenRequest(BaseModel):
    target: str = Field(..., max_length=24)
    planId: str = Field(default="", max_length=64)


class StudioCloneRequest(BaseModel):
    inputPath: str = Field(..., min_length=1, max_length=512)
    styleName: str = Field(default="", max_length=80)


class StudioApplyStyleRequest(BaseModel):
    styleId: str = Field(default="", max_length=64)
    paths: List[str] = Field(default_factory=list)
    brandName: str = Field(default="", max_length=60)
    brandHandle: str = Field(default="", max_length=60)
    dateLabel: str = Field(default="", max_length=40)
    ctaText: str = Field(default="", max_length=60)
    goal: str = Field(default="", max_length=500)
    autoRender: bool = Field(default=False)


@app.post("/api/media/upload")
def upload_media(body: MediaUploadRequest):
    safe_base = _SAFE_NAME_RE.sub("_", Path(body.filename).name).strip("._")
    ext = Path(safe_base).suffix.lower()
    if ext not in _UPLOAD_ALLOWED_EXTS:
        return {"ok": False, "error": f"Unsupported media type '{ext}'."}
    try:
        raw = base64.b64decode(body.contentBase64, validate=True)
    except Exception:
        return {"ok": False, "error": "Invalid base64 payload."}
    if not raw or len(raw) > 100 * 1024 * 1024:
        return {"ok": False, "error": "File is empty or exceeds 100 MB limit."}
    _UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stem = Path(safe_base).stem[:48] or "media"
    dest = (_UPLOAD_DIR / f"{stem}_{uuid.uuid4().hex[:6]}{ext}").resolve()
    if _UPLOAD_DIR.resolve() not in dest.parents:
        return {"ok": False, "error": "Blocked unsafe destination path."}
    dest.write_bytes(raw)
    os.chmod(dest, 0o600)
    kind = "video" if ext in _UPLOAD_VIDEO_EXTS else "image"
    recs = ["viral_reel", "tech_explainer", "promo_card"] if kind == "video" else ["promo_card", "viral_reel", "tech_explainer"]
    return {
        "ok": True,
        "path": str(dest),
        "name": Path(body.filename).name,
        "kind": kind,
        "sizeBytes": len(raw),
        "recommendedTemplates": recs,
    }


@app.get("/api/studio/library")
def studio_library():
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    return {"ok": True, **vs.get_library_summary()}


@app.get("/api/studio/latest")
def studio_latest():
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    try:
        return {"ok": True, "plan": vs.get_plan_payload("")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/studio/plan/{plan_id}")
def studio_get_plan(plan_id: str):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    try:
        return {"ok": True, "plan": vs.get_plan_payload(plan_id)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/api/studio/video/{plan_id}")
def studio_stream_video(plan_id: str):
    from core.video_studio import VideoStudio, _safe_id
    pid = _safe_id(plan_id, "")
    if not pid:
        raise HTTPException(status_code=400, detail="Invalid plan ID.")
    vs = VideoStudio()
    renders_root = vs.renders_dir.resolve()
    target = (renders_root / f"{pid}.mp4").resolve()
    if renders_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Rendered video not found.")
    return FileResponse(str(target), media_type="video/mp4", filename=f"{pid}.mp4")


@app.post("/api/studio/plan")
def studio_plan(body: StudioPlanRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    primary = body.paths[0] if body.paths else ""
    extras = body.paths[1:] if len(body.paths) > 1 else []
    tpl_arg = (body.templateId or "auto").strip().lower()
    out = vs.execute(
        "plan_edit",
        input_path=primary,
        extra_paths=extras,
        template_id=tpl_arg,
        goal=body.goal,
    )
    if "[SUCCESS]" not in out:
        return {"ok": False, "error": out}
    m = re.search(r"'(plan_[a-f0-9]+)'", out)
    plan_id = m.group(1) if m else ""
    render_msg = ""
    if plan_id:
        vs.execute("build_kdenlive", plan_id=plan_id)
        if body.autoRender:
            render_msg = vs.execute("render_preview", plan_id=plan_id, quality="preview")
    plan_payload = vs.get_plan_payload(plan_id) if plan_id else None
    return {"ok": True, "planId": plan_id, "summary": out, "renderMessage": render_msg, "plan": plan_payload}


@app.post("/api/studio/revise")
def studio_revise(body: StudioReviseRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    out = vs.execute("revise_plan", plan_id=body.planId, feedback=body.feedback)
    if "[SUCCESS]" not in out:
        return {"ok": False, "error": out}
    m = re.search(r"'(plan_[a-f0-9]+)'", out)
    plan_id = m.group(1) if m else body.planId
    render_msg = ""
    if plan_id and body.autoRender:
        render_msg = vs.execute("render_preview", plan_id=plan_id, quality="preview")
    plan_payload = vs.get_plan_payload(plan_id) if plan_id else None
    return {"ok": True, "planId": plan_id, "summary": out, "renderMessage": render_msg, "plan": plan_payload}


@app.post("/api/studio/render")
def studio_render(body: StudioRenderRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    q = "final" if (body.quality or "").strip().lower() == "final" else "preview"
    out = vs.execute("render_preview", plan_id=body.planId, quality=q)
    if "[SUCCESS]" not in out:
        return {"ok": False, "error": out}
    plan_payload = vs.get_plan_payload(body.planId)
    return {"ok": True, "message": out, "plan": plan_payload}


@app.post("/api/studio/open")
def studio_open(body: StudioOpenRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    tgt = body.target.strip().lower()
    if tgt == "kdenlive":
        out = vs.execute("open_kdenlive", plan_id=body.planId)
    elif tgt == "remotion":
        out = vs.execute("open_remotion_studio")
    else:
        return {"ok": False, "message": f"Unknown editor target '{tgt}'."}
    return {"ok": "[SUCCESS]" in out, "message": out}


@app.get("/api/studio/styles")
def studio_list_styles():
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    sdir = vs.data_dir / "style_templates"
    items = []
    if sdir.is_dir():
        for f in sorted(sdir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                items.append({
                    "styleId": d.get("style_id", f.stem),
                    "name": d.get("name", f.stem),
                    "recommendedTemplateId": d.get("recommended_template_id", "trailer_hype"),
                    "durationSec": d.get("duration_sec", 0),
                    "fps": d.get("fps", 30),
                    "sceneCount": len(d.get("scenes") or []),
                    "hasAudio": bool(d.get("extracted_audio")),
                })
            except Exception as exc:
                logger.warning("Skipping unreadable style blueprint %s: %s", f.name, exc)
                continue
    return {"ok": True, "styles": items}


@app.post("/api/studio/clone")
def studio_clone_style(body: StudioCloneRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    out = vs.execute("clone_style", input_path=body.inputPath, title=body.styleName)
    return {"ok": "[SUCCESS]" in out, "message": out}


@app.post("/api/studio/plan_from_style")
def studio_plan_from_style(body: StudioApplyStyleRequest):
    from core.video_studio import VideoStudio
    vs = VideoStudio()
    primary = body.paths[0] if body.paths else ""
    extras = body.paths[1:] if len(body.paths) > 1 else []
    out = vs.execute(
        "plan_from_style",
        template_id=body.styleId,
        input_path=primary,
        extra_paths=extras,
        title=body.brandName,
        subheadline=body.brandHandle,
        headline=body.dateLabel,
        cta_text=body.ctaText,
        goal=body.goal,
    )
    if "[SUCCESS]" not in out:
        return {"ok": False, "error": out}
    m = re.search(r"'(plan_[a-f0-9]+)'", out)
    plan_id = m.group(1) if m else ""
    render_msg = ""
    if plan_id and body.autoRender:
        render_msg = vs.execute("render_preview", plan_id=plan_id, quality="preview")
    plan_payload = vs.get_plan_payload(plan_id) if plan_id else None
    return {"ok": True, "planId": plan_id, "summary": out, "renderMessage": render_msg, "plan": plan_payload}


@app.get("/api/alerts")
def get_alerts():
    alerts = _monitor.check_once(notify=False)
    return {"ok": True, "alerts": alerts}


@app.get("/api/reminders")
def get_reminders():
    return {"ok": True, "reminders": _monitor.reminders.list_reminders()}


@app.post("/api/reminders")
def create_reminder(body: ReminderCreateRequest):
    try:
        entry = _monitor.reminders.add_reminder(
            message=body.message,
            in_minutes=body.in_minutes,
            at_time=body.at_time,
        )
        return {"ok": True, "reminder": entry}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/chat/stream")
async def chat_stream(body: ChatRequest, request: Request):
    user_prompt = (body.prompt or "").strip()
    if not user_prompt:
        return {"ok": False, "error": "Empty prompt"}

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    cancel_event = threading.Event()

    def run_inference():
        def emit(payload: Dict[str, Any]):
            if not cancel_event.is_set():
                loop.call_soon_threadsafe(queue.put_nowait, payload)

        emit({"type": "status", "status": "PROCESSING_REQUEST", "model": _brain.model})

        if not _lock.acquire(timeout=2.0):
            emit({
                "type": "error",
                "code": "BACKEND_BUSY",
                "message": "EZAN backend is still finishing the previous inference (running on CPU/VRAM). Please wait a moment and retry.",
            })
            loop.call_soon_threadsafe(queue.put_nowait, None)
            return

        try:
            if cancel_event.is_set():
                return
            # Skip RAG & episodic memory injection on pure greetings/acks so unrelated
            # past sessions (e.g. "open obsidian") never confuse the model on "hello".
            from core.brain import is_simple_greeting_or_ack
            rag_chunks = []
            episodes = []
            if not is_simple_greeting_or_ack(user_prompt):
                try:
                    rag_chunks = _rag_memory.query(user_prompt)
                except Exception:
                    pass

                try:
                    episodes = _session_memory.recall_episodes(user_prompt)
                except Exception:
                    pass

            if cancel_event.is_set():
                return

            augmented = _brain.build_prompt_with_context(
                user_query=user_prompt,
                context_chunks=rag_chunks,
                episodic_memories=episodes,
            )

            def on_tool(fn_name: str, fn_args: Dict[str, Any]):
                emit({"type": "tool_start", "tool": fn_name, "args": fn_args})

            decision = _brain.router.route(
                user_prompt,
                is_greeting=is_simple_greeting_or_ack(user_prompt),
            )
            emit({
                "type": "status",
                "status": "GENERATING",
                "model": decision.model,
                "provider": decision.provider,
                "routeReason": decision.reason,
            })
            stream_gen = _brain.stream_response(
                augmented,
                on_tool_call=on_tool,
                user_display_text=user_prompt,
            )
            try:
                for token in stream_gen:
                    if cancel_event.is_set():
                        break
                    emit({
                        "type": "chunk",
                        "content": token,
                        "model": _brain.last_model,
                        "provider": _brain.last_provider,
                    })
            finally:
                if cancel_event.is_set():
                    try:
                        stream_gen.close()
                    except Exception:
                        pass

            if cancel_event.is_set():
                return

            emit({
                "type": "done",
                "model": _brain.last_model,
                "provider": _brain.last_provider,
                "routeReason": _brain.last_route_reason,
                "sessionId": _brain.session_id,
                "sessionTitle": _brain.session_title,
            })
        except Exception as exc:
            emit({
                "type": "error",
                "code": "BRAIN_ERROR",
                "message": str(exc),
            })
        finally:
            _lock.release()
            loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=run_inference, daemon=True).start()

    async def event_generator():
        try:
            while True:
                if await request.is_disconnected():
                    cancel_event.set()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.4)
                except asyncio.TimeoutError:
                    continue
                if item is None:
                    break
                yield (json.dumps(item) + "\n").encode("utf-8")
        finally:
            cancel_event.set()

    return StreamingResponse(event_generator(), media_type="application/x-ndjson")


@app.get("/api/vision/snapshot")
def vision_snapshot():
    eyes = get_eyes()
    ok, frame, msg = eyes.capture_camera_frame(WEBCAM_DEVICE_INDEX)
    if not ok or frame is None:
        return {"ok": False, "error": msg}

    results = eyes.model(frame, conf=VISION_CONF_THRESHOLD, verbose=False)
    detections = []
    annotated = frame
    if results:
        annotated = results[0].plot()
        for box in results[0].boxes:
            cls_id = int(box.cls[0])
            label = eyes.model.names.get(cls_id, str(cls_id))
            conf = float(box.conf[0])
            detections.append({"label": label, "confidence": round(conf, 2)})

    ok_enc, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 78])
    if not ok_enc:
        return {"ok": False, "error": "Failed to encode frame"}

    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return {"ok": True, "imageBase64": b64, "detections": detections, "message": msg}


@app.websocket("/ws/vision")
async def vision_ws(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if not is_allowed_origin(origin):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    eyes = get_eyes()
    cap = cv2.VideoCapture(WEBCAM_DEVICE_INDEX)
    if not cap.isOpened():
        await websocket.send_json({"ok": False, "error": f"Could not access /dev/video{WEBCAM_DEVICE_INDEX}"})
        await websocket.close()
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 360)

    def _capture_and_infer():
        ret, frame = cap.read()
        if not ret or frame is None:
            return None, None, []
        # Share raw frame with JarvisEyes.capture_camera_frame() (see_camera / snapshot)
        try:
            shm_tmp = "/dev/shm/jarvis_live_camera.tmp.jpg"
            shm_dst = "/dev/shm/jarvis_live_camera.jpg"
            if cv2.imwrite(shm_tmp, frame):
                os.replace(shm_tmp, shm_dst)
        except Exception:
            pass
        results = eyes.model(frame, conf=VISION_CONF_THRESHOLD, verbose=False)
        detections = []
        annotated = frame
        if results:
            annotated = results[0].plot()
            for box in results[0].boxes:
                cls_id = int(box.cls[0])
                label = eyes.model.names.get(cls_id, str(cls_id))
                conf = float(box.conf[0])
                detections.append({"label": label, "confidence": round(conf, 2)})
        ok_enc, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 72])
        b64 = base64.b64encode(buf.tobytes()).decode("ascii") if ok_enc else None
        return True, b64, detections

    try:
        while True:
            ok_read, b64, detections = await asyncio.to_thread(_capture_and_infer)
            if not ok_read:
                await websocket.send_json({"ok": False, "error": "Camera frame read failed"})
                break
            if b64:
                await websocket.send_json({
                    "ok": True,
                    "imageBase64": b64,
                    "detections": detections,
                })
            await asyncio.sleep(0.12)
    except WebSocketDisconnect:
        pass
    finally:
        cap.release()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
