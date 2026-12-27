"""
Secure TikTok Controller for EZAN (Official TikTok Open API v2).

Security Design (Defense-in-Depth):
  1. Uses official TikTok OAuth 2.0 (PKCE) tokens stored privately at
     `data/tiktok_tokens.json` (chmod 600, gitignored) — zero passwords stored.
  2. Read-only actions execute immediately; EVERY upload/publish action
     (upload_draft, publish_video) REFUSES to run unless `confirm=True`.
  3. Local video files are validated with `validate_file_path` plus strict
     video-extension allowlist (.mp4, .mov, .webm) and 250 MB cap.
  4. Remote video URLs must pass public HTTPS + SSRF/private-IP checks.
  5. Client secret, access tokens, and refresh tokens are masked in all outputs
     and error messages.
  6. Direct Post defaults to `SELF_ONLY` privacy unless explicitly overridden.
  7. Every mutating action (confirmed or blocked) is logged to a private local
     audit log (`data/tiktok_audit.jsonl`, chmod 600, gitignored).
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from config import BASE_DIR, DATA_DIR
from core.comms import _mask_secret_in_text
from core.instagram_suite import validate_public_https_url
from core.llm_providers import load_dotenv_file
from core.security import clamp_int, redact_secrets, validate_file_path

TIKTOK_API_BASE = "https://open.tiktokapis.com/v2"
DEFAULT_TIKTOK_TOKENS_PATH = DATA_DIR / "tiktok_tokens.json"
DEFAULT_TIKTOK_AUDIT_LOG = DATA_DIR / "tiktok_audit.jsonl"
MAX_VIDEO_BYTES = 250 * 1024 * 1024  # 250 MB safety cap
MAX_TITLE_CHARS = 2200
_ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".webm"}
_PRIVACY_LEVELS = {"PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"}
_PUBLISH_ID_RE = re.compile(r"^[A-Za-z0-9._~-]{4,120}$")

READ_ONLY_ACTIONS = {
    "whoami",
    "list_videos",
    "post_status",
}

MUTATING_ACTIONS = {
    "upload_draft",
    "publish_video",
}

ALL_ACTIONS = READ_ONLY_ACTIONS | MUTATING_ACTIONS


def validate_outgoing_video(path: str, base_dir: Path = BASE_DIR) -> Tuple[bool, Optional[Path], Optional[str]]:
    """Validate a local video file before uploading to TikTok."""
    ok, target, err = validate_file_path(path, base_dir=base_dir, mode="read")
    if not ok or target is None:
        return False, None, err or "Invalid video path."
    if target.suffix.lower() not in _ALLOWED_VIDEO_EXTS:
        return False, None, f"Unsupported video format '{target.suffix}'. Use .mp4, .mov, or .webm."
    if not target.is_file():
        return False, None, f"Video file does not exist: {target}"
    try:
        size = target.stat().st_size
    except OSError as exc:
        return False, None, f"Could not inspect video file: {exc}"
    if size <= 0:
        return False, None, "Video file is empty."
    if size > MAX_VIDEO_BYTES:
        return False, None, f"Video exceeds 250 MB safety cap ({size // (1024 * 1024)} MB)."
    return True, target, None


class TikTokSuite:
    """Secure official TikTok Open API v2 controller."""

    def __init__(
        self,
        client_key: Optional[str] = None,
        client_secret: Optional[str] = None,
        tokens_path: Optional[Path] = None,
        audit_log_path: Optional[Path] = None,
        base_dir: Path = BASE_DIR,
        timeout: float = 30.0,
    ):
        load_dotenv_file()
        self._explicit_key = client_key
        self._explicit_secret = client_secret
        self.tokens_path = Path(tokens_path) if tokens_path else DEFAULT_TIKTOK_TOKENS_PATH
        self.audit_log_path = Path(audit_log_path) if audit_log_path else DEFAULT_TIKTOK_AUDIT_LOG
        self.base_dir = Path(base_dir)
        self.timeout = timeout

    @property
    def client_key(self) -> str:
        return (
            self._explicit_key
            if self._explicit_key is not None
            else os.environ.get("EZAN_TIKTOK_CLIENT_KEY", "")
        ).strip()

    @property
    def client_secret(self) -> str:
        return (
            self._explicit_secret
            if self._explicit_secret is not None
            else os.environ.get("EZAN_TIKTOK_CLIENT_SECRET", "")
        ).strip()

    def _load_tokens(self) -> Dict[str, Any]:
        if not self.tokens_path.is_file():
            return {}
        try:
            data = json.loads(self.tokens_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_tokens(self, tokens: Dict[str, Any]) -> None:
        self.tokens_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.tokens_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.tokens_path)
        os.chmod(self.tokens_path, 0o600)

    @property
    def configured(self) -> bool:
        toks = self._load_tokens()
        return bool(self.client_key and self.client_secret and toks.get("access_token"))

    def _mask(self, text: str) -> str:
        cleaned = str(text or "")
        toks = self._load_tokens()
        for secret in (self.client_secret, toks.get("access_token", ""), toks.get("refresh_token", "")):
            if secret:
                cleaned = _mask_secret_in_text(cleaned, str(secret))
        return redact_secrets(cleaned)

    def _ensure_access_token(self) -> str:
        if not (self.client_key and self.client_secret):
            raise RuntimeError(
                "TikTok app credentials missing. Set EZAN_TIKTOK_CLIENT_KEY and EZAN_TIKTOK_CLIENT_SECRET in .env."
            )
        toks = self._load_tokens()
        access = str(toks.get("access_token") or "").strip()
        if not access:
            raise RuntimeError(
                "TikTok account not logged in yet. Run: ./venv/bin/python scripts/login_tiktok.py"
            )
        expires_at = float(toks.get("expires_at") or 0)
        refresh = str(toks.get("refresh_token") or "").strip()
        if expires_at and time.time() >= (expires_at - 120) and refresh:
            resp = requests.post(
                f"{TIKTOK_API_BASE}/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": self.client_key,
                    "client_secret": self.client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh,
                },
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                refreshed = resp.json()
                if refreshed.get("access_token"):
                    toks["access_token"] = refreshed["access_token"]
                    if refreshed.get("refresh_token"):
                        toks["refresh_token"] = refreshed["refresh_token"]
                    if refreshed.get("expires_in"):
                        toks["expires_at"] = time.time() + int(refreshed["expires_in"])
                    self._save_tokens(toks)
                    access = str(toks["access_token"])
        return access

    def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        token = self._ensure_access_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        }
        resp = requests.request(
            method,
            f"{TIKTOK_API_BASE}{path}",
            headers=headers,
            timeout=self.timeout,
            **kwargs,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"TikTok HTTP {resp.status_code}: {self._mask(resp.text[:240])}")
        data = resp.json() if resp.text else {}
        err = data.get("error") or {}
        if err.get("code") and err.get("code") != "ok":
            raise RuntimeError(f"TikTok API error ({err.get('code')}): {self._mask(err.get('message', ''))}")
        return data

    def _audit(self, action: str, target: str, status: str, detail: str = "") -> None:
        try:
            self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "action": action,
                "target": self._mask(str(target or ""))[:120],
                "status": status,
                "detail": self._mask(str(detail or ""))[:180],
            }
            existed = self.audit_log_path.exists()
            with self.audit_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            if not existed:
                os.chmod(self.audit_log_path, 0o600)
        except Exception:
            pass

    def _confirm_gate(self, action: str, target: str, preview: str, confirm: bool) -> Optional[str]:
        if confirm:
            return None
        self._audit(action, target, "blocked_unconfirmed", preview)
        return (
            f"[CONFIRMATION REQUIRED] Refusing to execute TikTok '{action}' without confirm=true.\n"
            f"Target: {target or '(n/a)'}\n"
            f"Preview: {self._mask(preview[:240])}\n"
            f"Ask Biruk for explicit approval before calling tiktok_control(action='{action}', ..., confirm=true)."
        )

    def execute(
        self,
        action: str,
        title: str = "",
        file_path: str = "",
        video_url: str = "",
        privacy_level: str = "SELF_ONLY",
        publish_id: str = "",
        disable_comment: bool = False,
        disable_duet: bool = False,
        disable_stitch: bool = False,
        limit: int = 10,
        confirm: bool = False,
    ) -> str:
        act = (action or "").strip().lower()
        if act not in ALL_ACTIONS:
            return (
                f"[ERROR] Unknown TikTok action '{action}'. "
                f"Read: {', '.join(sorted(READ_ONLY_ACTIONS))}. "
                f"Mutate (confirm=true): {', '.join(sorted(MUTATING_ACTIONS))}."
            )

        if len(str(title or "")) > MAX_TITLE_CHARS:
            return f"[ERROR] Title exceeds TikTok's {MAX_TITLE_CHARS}-character limit."

        privacy = (privacy_level or "SELF_ONLY").strip().upper()
        if privacy not in _PRIVACY_LEVELS:
            return f"[ERROR] Invalid privacy_level '{privacy_level}'. Use: {', '.join(sorted(_PRIVACY_LEVELS))}."

        # Pre-validate media source BEFORE confirmation
        validated_file: Optional[Path] = None
        if act in ("upload_draft", "publish_video"):
            if file_path:
                ok, resolved, err = validate_outgoing_video(file_path, base_dir=self.base_dir)
                if not ok or resolved is None:
                    self._audit(act, file_path, "blocked_video", err or "")
                    return f"[BLOCKED] {err}"
                validated_file = resolved
            elif video_url:
                ok, err = validate_public_https_url(video_url)
                if not ok:
                    self._audit(act, video_url, "blocked_url", err or "")
                    return f"[BLOCKED] {err}"
            else:
                return "[ERROR] Provide either 'file_path' (local video) or 'video_url' (public HTTPS)."

        # Confirmation gate for ALL upload/publish actions
        if act in MUTATING_ACTIONS:
            src_label = validated_file.name if validated_file else video_url[:80]
            preview = f"{act} '{src_label}' | privacy={privacy} | title=\"{str(title or '')[:100]}\""
            gate = self._confirm_gate(act, src_label, preview, confirm=bool(confirm))
            if gate:
                return gate

        safe_limit = clamp_int(limit, default=10, min_val=1, max_val=20)

        try:
            if act == "whoami":
                return self._whoami()
            if act == "list_videos":
                return self._list_videos(limit=safe_limit)
            if act == "post_status":
                return self._post_status(publish_id=publish_id)
            if act == "upload_draft":
                res = self._init_and_upload(
                    endpoint="/post/publish/inbox/video/init/",
                    title=title,
                    file_path=validated_file,
                    video_url=video_url,
                    privacy_level=privacy,
                    disable_comment=disable_comment,
                    disable_duet=disable_duet,
                    disable_stitch=disable_stitch,
                    is_draft=True,
                )
            elif act == "publish_video":
                res = self._init_and_upload(
                    endpoint="/post/publish/video/init/",
                    title=title,
                    file_path=validated_file,
                    video_url=video_url,
                    privacy_level=privacy,
                    disable_comment=disable_comment,
                    disable_duet=disable_duet,
                    disable_stitch=disable_stitch,
                    is_draft=False,
                )
            else:
                return f"[ERROR] Unhandled TikTok action '{act}'."

            self._audit(act, validated_file.name if validated_file else video_url[:80], "ok", res)
            return res
        except Exception as exc:
            err_msg = self._mask(str(exc))
            if act in MUTATING_ACTIONS:
                self._audit(act, file_path or video_url[:80], "error", err_msg)
            return f"[ERROR] TikTok '{act}' failed: {err_msg}"

    # ── Read-only operations ────────────────────────────────────────────────

    def _whoami(self) -> str:
        try:
            data = self._request(
                "GET",
                "/user/info/",
                params={"fields": "open_id,display_name,username,follower_count,following_count,likes_count,video_count"},
            )
            u = (data.get("data") or {}).get("user") or {}
            return (
                f"TikTok Account\n"
                f"- Display Name: {u.get('display_name', '')}\n"
                f"- Username: @{u.get('username', '')}\n"
                f"- Open ID: {u.get('open_id', '')}\n"
                f"- Followers: {u.get('follower_count', '?')} | Likes: {u.get('likes_count', '?')} | Videos: {u.get('video_count', '?')}"
            )
        except RuntimeError as exc:
            if "scope_not_authorized" not in str(exc):
                raise
            data = self._request("GET", "/user/info/", params={"fields": "open_id,display_name,avatar_url"})
            u = (data.get("data") or {}).get("user") or {}
            return (
                f"TikTok Account (basic scope)\n"
                f"- Display Name: {u.get('display_name', '')}\n"
                f"- Open ID: {u.get('open_id', '')}\n"
                f"- Note: Enable user.info.profile / user.info.stats scopes to view username & follower counts."
            )

    def _list_videos(self, limit: int) -> str:
        data = self._request(
            "POST",
            "/video/list/",
            params={"fields": "id,title,create_time,share_url,view_count,like_count,comment_count"},
            json={"max_count": limit},
        )
        videos = (data.get("data") or {}).get("videos") or []
        if not videos:
            return "No TikTok videos found."
        lines = [f"TikTok Videos ({len(videos)}):"]
        for v in videos:
            title = self._mask((v.get("title") or "").replace("\n", " ")[:90])
            lines.append(
                f"- [ID {v.get('id')}] 👁{v.get('view_count', '?')} ♥{v.get('like_count', '?')} "
                f"💬{v.get('comment_count', '?')} — \"{title}\""
            )
        return "\n".join(lines)

    def _post_status(self, publish_id: str) -> str:
        pid = str(publish_id or "").strip()
        if not _PUBLISH_ID_RE.match(pid):
            raise ValueError("Invalid TikTok publish_id.")
        data = self._request("POST", "/post/publish/status/fetch/", json={"publish_id": pid})
        st = data.get("data") or {}
        return f"TikTok Publish Status ({pid}): {st.get('status', 'UNKNOWN')} | fail_reason={st.get('fail_reason', 'none')}"

    # ── Upload / Publish operations (confirm=True verified) ─────────────────

    def _init_and_upload(
        self,
        endpoint: str,
        title: str,
        file_path: Optional[Path],
        video_url: str,
        privacy_level: str,
        disable_comment: bool,
        disable_duet: bool,
        disable_stitch: bool,
        is_draft: bool,
    ) -> str:
        body: Dict[str, Any] = {}
        if not is_draft:
            body["post_info"] = {
                "title": str(title or "").strip(),
                "privacy_level": privacy_level,
                "disable_comment": bool(disable_comment),
                "disable_duet": bool(disable_duet),
                "disable_stitch": bool(disable_stitch),
            }

        if file_path is not None:
            size = file_path.stat().st_size
            body["source_info"] = {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            }
        else:
            body["source_info"] = {
                "source": "PULL_FROM_URL",
                "video_url": video_url.strip(),
            }

        init_resp = self._request("POST", endpoint, json=body)
        d = init_resp.get("data") or {}
        publish_id = d.get("publish_id", "")
        upload_url = d.get("upload_url", "")

        if file_path is not None:
            if not upload_url:
                raise RuntimeError("TikTok did not return an upload_url for FILE_UPLOAD.")
            size = file_path.stat().st_size
            mime = "video/mp4" if file_path.suffix.lower() == ".mp4" else f"video/{file_path.suffix.lower().lstrip('.')}"
            with file_path.open("rb") as fh:
                put_resp = requests.put(
                    upload_url,
                    headers={
                        "Content-Type": mime,
                        "Content-Length": str(size),
                        "Content-Range": f"bytes 0-{size - 1}/{size}",
                    },
                    data=fh,
                    timeout=120.0,
                )
            if put_resp.status_code >= 400:
                raise RuntimeError(f"TikTok video upload HTTP {put_resp.status_code}: {self._mask(put_resp.text[:200])}")

        label = "draft (open TikTok Inbox to review & post)" if is_draft else f"Direct Post (privacy={privacy_level})"
        return f"[SUCCESS] Uploaded TikTok video as {label}. publish_id={publish_id}"
