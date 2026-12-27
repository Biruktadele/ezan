"""
Communications Module for EZAN — Email (IMAP/SMTP) & Draft-First DM Queue.

Design & Safety:
  - Uses Python stdlib (`imaplib`, `smtplib`, `email`) — zero extra dependencies.
  - Credentials come solely from environment variables or gitignored `.env`:
      EZAN_EMAIL_ADDRESS, EZAN_EMAIL_APP_PASSWORD
      EZAN_IMAP_HOST (default imap.gmail.com), EZAN_IMAP_PORT (default 993)
      EZAN_SMTP_HOST (default smtp.gmail.com), EZAN_SMTP_PORT (default 465)
  - Draft-first safety:
      `draft_message` ALWAYS saves to `data/comms_drafts.json` and NEVER sends.
      `send_draft` REFUSES to send unless `confirm=True`.
  - Strict CRLF header-injection blocking, email format checks, and secret redaction.
"""

from __future__ import annotations

import email
import email.header
import email.policy
import html
import imaplib
import json
import os
import re
import smtplib
import time
import uuid
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from config import DATA_DIR
from core.llm_providers import load_dotenv_file
from core.security import clamp_int, redact_secrets

DEFAULT_DRAFTS_PATH = DATA_DIR / "comms_drafts.json"
DEFAULT_TELEGRAM_SESSION = DATA_DIR / "telegram_user.session"
_EMAIL_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
_HTML_TAG_RE = re.compile(r"<(script|style)[^>]*>[\s\S]*?</\1>|<[^>]+>", re.IGNORECASE)
_URGENT_RE = re.compile(r"\b(?:urgent|asap|action\s+required|deadline|overdue|security\s+alert|verify|payment\s+failed|interview)\b", re.IGNORECASE)
_ACTION_RE = re.compile(r"\b(?:please|could\s+you|confirm|reply|schedule|meeting|invite|review|follow\s+up|invoice|request)\b", re.IGNORECASE)
_PROMO_RE = re.compile(r"\b(?:unsubscribe|newsletter|sale|discount|% off|deal|promo|marketing|digest)\b", re.IGNORECASE)


def _has_crlf(value: str) -> bool:
    return "\r" in (value or "") or "\n" in (value or "")


def validate_email_address(address: str) -> Tuple[bool, Optional[str]]:
    clean = (address or "").strip()
    if not clean or _has_crlf(clean) or not _EMAIL_RE.match(clean):
        return False, f"Invalid email address: '{address}'"
    return True, None


def _decode_header_str(raw: Optional[str]) -> str:
    if not raw:
        return ""
    try:
        parts = email.header.decode_header(raw)
        out: List[str] = []
        for chunk, enc in parts:
            if isinstance(chunk, bytes):
                out.append(chunk.decode(enc or "utf-8", errors="replace"))
            else:
                out.append(str(chunk))
        return "".join(out).strip()
    except Exception:
        return str(raw).strip()


def _html_to_text(raw_html: str) -> str:
    text = _HTML_TAG_RE.sub(" ", raw_html or "")
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_body_text(msg: email.message.Message, max_chars: int = 4000) -> str:
    plain_parts: List[str] = []
    html_parts: List[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            cdisp = str(part.get("Content-Disposition") or "").lower()
            if "attachment" in cdisp:
                continue
            ctype = (part.get_content_type() or "").lower()
            if ctype not in ("text/plain", "text/html"):
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ctype == "text/plain":
                plain_parts.append(decoded)
            else:
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    text = "\n".join(plain_parts).strip() if plain_parts else _html_to_text("\n".join(html_parts))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n... [truncated]"
    return redact_secrets(text)


def classify_priority(subject: str, sender: str, snippet: str = "") -> str:
    blob = f"{subject} {sender} {snippet}"
    if _URGENT_RE.search(blob):
        return "urgent"
    if _PROMO_RE.search(blob):
        return "promo"
    if _ACTION_RE.search(blob):
        return "action"
    return "fyi"


class CommsDraftStore:
    """Persistent local JSON queue for email & DM drafts (draft-first safety)."""

    def __init__(self, path: Path = DEFAULT_DRAFTS_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, drafts: List[Dict[str, Any]]) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(drafts, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def create_draft(
        self,
        channel: str,
        recipient: str,
        body: str,
        subject: str = "",
        cc: str = "",
        platform: str = "",
        reply_to_uid: str = "",
    ) -> Dict[str, Any]:
        ch = (channel or "email").strip().lower()
        if ch not in ("email", "dm"):
            raise ValueError(f"Unsupported channel '{channel}'. Use 'email' or 'dm'.")
        clean_recipient = (recipient or "").strip()
        clean_subject = (subject or "").strip()
        clean_cc = (cc or "").strip()
        clean_body = (body or "").strip()
        if not clean_recipient:
            raise ValueError("Recipient is required.")
        if not clean_body:
            raise ValueError("Message body cannot be empty.")

        if ch == "email":
            ok, err = validate_email_address(clean_recipient)
            if not ok:
                raise ValueError(err)
            if _has_crlf(clean_subject):
                raise ValueError("Subject cannot contain newlines.")
            if clean_cc:
                for addr in [a.strip() for a in clean_cc.split(",") if a.strip()]:
                    ok_cc, err_cc = validate_email_address(addr)
                    if not ok_cc:
                        raise ValueError(err_cc)
            if not clean_subject:
                clean_subject = "(No Subject)"

        draft_id = f"drf_{uuid.uuid4().hex[:8]}"
        entry: Dict[str, Any] = {
            "id": draft_id,
            "channel": ch,
            "platform": (platform or ("email" if ch == "email" else "generic")).strip().lower(),
            "recipient": clean_recipient,
            "cc": clean_cc,
            "subject": clean_subject,
            "body": clean_body,
            "reply_to_uid": str(reply_to_uid or "").strip(),
            "status": "pending",
            "created_at": time.time(),
            "sent_at": None,
        }
        drafts = self._load()
        drafts.append(entry)
        self._save(drafts)
        return entry

    def list_drafts(self, channel: Optional[str] = None, status: Optional[str] = "pending") -> List[Dict[str, Any]]:
        drafts = self._load()
        if channel:
            ch = channel.strip().lower()
            drafts = [d for d in drafts if d.get("channel") == ch]
        if status and status.lower() != "all":
            st = status.strip().lower()
            drafts = [d for d in drafts if d.get("status") == st]
        return list(reversed(drafts))

    def get_draft(self, draft_id: str) -> Optional[Dict[str, Any]]:
        target = (draft_id or "").strip()
        for d in self._load():
            if d.get("id") == target:
                return d
        return None

    def mark_sent(self, draft_id: str) -> Optional[Dict[str, Any]]:
        target = (draft_id or "").strip()
        drafts = self._load()
        for d in drafts:
            if d.get("id") == target:
                d["status"] = "sent"
                d["sent_at"] = time.time()
                self._save(drafts)
                return d
        return None

    def delete_draft(self, draft_id: str) -> bool:
        target = (draft_id or "").strip()
        drafts = self._load()
        kept = [d for d in drafts if d.get("id") != target]
        if len(kept) == len(drafts):
            return False
        self._save(kept)
        return True


class EmailClient:
    """IMAP inbox reader/triage & SMTP sender using App Password auth."""

    def __init__(
        self,
        address: Optional[str] = None,
        password: Optional[str] = None,
        imap_host: Optional[str] = None,
        imap_port: Optional[int] = None,
        smtp_host: Optional[str] = None,
        smtp_port: Optional[int] = None,
        timeout: float = 15.0,
    ):
        load_dotenv_file()
        self._explicit_address = address
        self._explicit_password = password
        self._explicit_imap_host = imap_host
        self._explicit_imap_port = imap_port
        self._explicit_smtp_host = smtp_host
        self._explicit_smtp_port = smtp_port
        self.timeout = timeout

    @property
    def address(self) -> str:
        return (self._explicit_address if self._explicit_address is not None else os.environ.get("EZAN_EMAIL_ADDRESS", "")).strip()

    @property
    def password(self) -> str:
        return (self._explicit_password if self._explicit_password is not None else os.environ.get("EZAN_EMAIL_APP_PASSWORD", "")).strip()

    @property
    def imap_host(self) -> str:
        return (self._explicit_imap_host if self._explicit_imap_host is not None else os.environ.get("EZAN_IMAP_HOST", "imap.gmail.com")).strip()

    @property
    def imap_port(self) -> int:
        if self._explicit_imap_port is not None:
            return int(self._explicit_imap_port)
        return clamp_int(os.environ.get("EZAN_IMAP_PORT", 993), default=993, min_val=1, max_val=65535)

    @property
    def smtp_host(self) -> str:
        return (self._explicit_smtp_host if self._explicit_smtp_host is not None else os.environ.get("EZAN_SMTP_HOST", "smtp.gmail.com")).strip()

    @property
    def smtp_port(self) -> int:
        if self._explicit_smtp_port is not None:
            return int(self._explicit_smtp_port)
        return clamp_int(os.environ.get("EZAN_SMTP_PORT", 465), default=465, min_val=1, max_val=65535)

    @property
    def configured(self) -> bool:
        return bool(self.address and self.password)

    def _require_configured(self) -> None:
        if not self.configured:
            raise RuntimeError(
                "Email credentials not configured. Set EZAN_EMAIL_ADDRESS and EZAN_EMAIL_APP_PASSWORD in .env."
            )

    def _connect_imap(self) -> imaplib.IMAP4_SSL:
        self._require_configured()
        conn = imaplib.IMAP4_SSL(self.imap_host, self.imap_port, timeout=self.timeout)
        conn.login(self.address, self.password)
        return conn

    def list_emails(
        self,
        folder: str = "INBOX",
        limit: int = 10,
        unread_only: bool = False,
        search_query: str = "",
    ) -> List[Dict[str, Any]]:
        safe_limit = clamp_int(limit, default=10, min_val=1, max_val=30)
        safe_folder = re.sub(r"[^A-Za-z0-9_.\-/ ]", "", folder or "INBOX").strip() or "INBOX"
        conn = self._connect_imap()
        try:
            status, _ = conn.select(f'"{safe_folder}"', readonly=True)
            if status != "OK":
                raise RuntimeError(f"Could not open mailbox folder '{safe_folder}'.")

            criteria: List[str] = ["UNSEEN" if unread_only else "ALL"]
            q = (search_query or "").replace('"', "").replace("\r", "").replace("\n", "").strip()
            if q:
                criteria.extend(["TEXT", f'"{q}"'])

            typ, data = conn.uid("search", None, *criteria)
            if typ != "OK" or not data or not data[0]:
                return []

            uids = data[0].split()
            recent_uids = list(reversed(uids[-safe_limit:]))
            results: List[Dict[str, Any]] = []
            for uid_bytes in recent_uids:
                uid_str = uid_bytes.decode("ascii", errors="ignore")
                typ_f, msg_data = conn.uid("fetch", uid_bytes, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)] FLAGS)")
                if typ_f != "OK" or not msg_data:
                    continue
                raw_hdr = b""
                flags_raw = ""
                for item in msg_data:
                    if isinstance(item, tuple) and len(item) >= 2:
                        flags_raw = item[0].decode("latin1", errors="ignore")
                        raw_hdr = item[1]
                        break
                parsed = email.message_from_bytes(raw_hdr, policy=email.policy.default)
                sender = _decode_header_str(parsed.get("From"))
                subject = _decode_header_str(parsed.get("Subject")) or "(No Subject)"
                date_str = _decode_header_str(parsed.get("Date"))
                is_unread = "\\Seen" not in flags_raw
                results.append({
                    "uid": uid_str,
                    "from": sender,
                    "subject": subject,
                    "date": date_str,
                    "unread": is_unread,
                    "priority": classify_priority(subject, sender),
                })
            return results
        finally:
            try:
                conn.logout()
            except Exception:
                pass

    def read_email(self, uid: str, folder: str = "INBOX", max_chars: int = 4000) -> Dict[str, Any]:
        clean_uid = re.sub(r"[^0-9]", "", str(uid or ""))
        if not clean_uid:
            raise ValueError("Invalid email UID (expected numeric UID from triage_inbox).")
        safe_folder = re.sub(r"[^A-Za-z0-9_.\-/ ]", "", folder or "INBOX").strip() or "INBOX"
        conn = self._connect_imap()
        try:
            status, _ = conn.select(f'"{safe_folder}"', readonly=True)
            if status != "OK":
                raise RuntimeError(f"Could not open mailbox folder '{safe_folder}'.")
            typ, msg_data = conn.uid("fetch", clean_uid.encode("ascii"), "(BODY.PEEK[])")
            if typ != "OK" or not msg_data:
                raise RuntimeError(f"Email UID {clean_uid} not found.")
            raw_bytes = b""
            for item in msg_data:
                if isinstance(item, tuple) and len(item) >= 2:
                    raw_bytes = item[1]
                    break
            if not raw_bytes:
                raise RuntimeError(f"Email UID {clean_uid} returned empty content.")
            msg = email.message_from_bytes(raw_bytes)
            return {
                "uid": clean_uid,
                "from": _decode_header_str(msg.get("From")),
                "to": _decode_header_str(msg.get("To")),
                "subject": _decode_header_str(msg.get("Subject")) or "(No Subject)",
                "date": _decode_header_str(msg.get("Date")),
                "body": _extract_body_text(msg, max_chars=max_chars),
            }
        finally:
            try:
                conn.logout()
            except Exception:
                pass

    def send_email(self, recipient: str, subject: str, body: str, cc: str = "") -> None:
        self._require_configured()
        ok, err = validate_email_address(recipient)
        if not ok:
            raise ValueError(err)
        if _has_crlf(subject):
            raise ValueError("Subject cannot contain newlines.")

        msg = EmailMessage()
        msg["From"] = self.address
        msg["To"] = recipient.strip()
        msg["Subject"] = subject.strip() or "(No Subject)"
        if cc.strip():
            cc_list = []
            for addr in [a.strip() for a in cc.split(",") if a.strip()]:
                ok_cc, err_cc = validate_email_address(addr)
                if not ok_cc:
                    raise ValueError(err_cc)
                cc_list.append(addr)
            if cc_list:
                msg["Cc"] = ", ".join(cc_list)
        msg.set_content(body)

        if self.smtp_port == 465:
            with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=self.timeout) as smtp:
                smtp.login(self.address, self.password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.timeout) as smtp:
                smtp.starttls()
                smtp.login(self.address, self.password)
                smtp.send_message(msg)


def _mask_secret_in_text(text: str, secret: str) -> str:
    cleaned = str(text or "")
    if secret and len(secret) >= 6:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact_secrets(cleaned)


class TelegramUserClient:
    """Personal Telegram account client via official MTProto API (Telethon).

    Requires:
      - EZAN_TELEGRAM_API_ID and EZAN_TELEGRAM_API_HASH (from https://my.telegram.org)
      - One-time interactive login via `./venv/bin/python scripts/login_telegram.py`
        which saves a local gitignored session at `data/telegram_user.session`.
    """

    def __init__(
        self,
        api_id: Optional[int] = None,
        api_hash: Optional[str] = None,
        session_path: Optional[Path] = None,
        allowed_chats: Optional[str] = None,
    ):
        load_dotenv_file()
        self._explicit_api_id = api_id
        self._explicit_api_hash = api_hash
        self._explicit_session_path = Path(session_path) if session_path else None
        self._explicit_allowed = allowed_chats

    @property
    def api_id(self) -> int:
        if self._explicit_api_id is not None:
            return int(self._explicit_api_id)
        raw = (os.environ.get("EZAN_TELEGRAM_API_ID") or "").strip()
        try:
            return int(raw)
        except ValueError:
            return 0

    @property
    def api_hash(self) -> str:
        return (
            self._explicit_api_hash
            if self._explicit_api_hash is not None
            else os.environ.get("EZAN_TELEGRAM_API_HASH", "")
        ).strip()

    @property
    def session_path(self) -> Path:
        if self._explicit_session_path is not None:
            return self._explicit_session_path
        raw = (os.environ.get("EZAN_TELEGRAM_SESSION") or "").strip()
        return Path(raw) if raw else DEFAULT_TELEGRAM_SESSION

    @property
    def allowed_chats(self) -> List[str]:
        raw = (
            self._explicit_allowed
            if self._explicit_allowed is not None
            else os.environ.get("EZAN_TELEGRAM_ALLOWED_CHATS", "")
        )
        return [c.strip() for c in str(raw or "").split(",") if c.strip()]

    @property
    def session_exists(self) -> bool:
        p = self.session_path
        # Telethon may store either exact path or path + ".session"
        return p.is_file() or Path(f"{p}.session").is_file()

    @property
    def configured(self) -> bool:
        return bool(self.api_id > 0 and self.api_hash and self.session_exists)

    def _require_configured(self) -> None:
        if not (self.api_id > 0 and self.api_hash):
            raise RuntimeError(
                "Telegram API credentials missing. Set EZAN_TELEGRAM_API_ID and EZAN_TELEGRAM_API_HASH in .env "
                "(from https://my.telegram.org)."
            )
        if not self.session_exists:
            raise RuntimeError(
                "Personal Telegram session not logged in yet. Run: ./venv/bin/python scripts/login_telegram.py"
            )

    def _run_async(self, coro_factory):
        import asyncio
        from telethon import TelegramClient as TelethonClient

        self._require_configured()
        sess = str(self.session_path)
        if sess.endswith(".session"):
            sess = sess[:-8]

        async def _runner():
            client = TelethonClient(sess, self.api_id, self.api_hash)
            await client.connect()
            try:
                if not await client.is_user_authorized():
                    raise RuntimeError(
                        "Telegram session expired or not authorized. Run: ./venv/bin/python scripts/login_telegram.py"
                    )
                return await coro_factory(client)
            finally:
                await client.disconnect()

        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_runner())
        except Exception as exc:
            raise RuntimeError(_mask_secret_in_text(str(exc), self.api_hash)) from None
        finally:
            loop.close()

    def list_messages(self, limit: int = 10, unread_only: bool = False) -> List[Dict[str, Any]]:
        safe_limit = clamp_int(limit, default=10, min_val=1, max_val=30)
        allowed = set(self.allowed_chats)

        async def _fetch(client) -> List[Dict[str, Any]]:
            items: List[Dict[str, Any]] = []
            async for dialog in client.iter_dialogs(limit=max(safe_limit * 3, 30)):
                if not dialog.is_user:
                    continue
                entity = dialog.entity
                if getattr(entity, "bot", False):
                    continue
                uid = str(getattr(entity, "id", ""))
                username = getattr(entity, "username", "") or ""
                if allowed and uid not in allowed and f"@{username}" not in allowed:
                    continue
                unread = int(getattr(dialog, "unread_count", 0) or 0)
                if unread_only and unread == 0:
                    continue
                msg = dialog.message
                text = (getattr(msg, "message", "") or "").strip() if msg else ""
                if not text:
                    continue
                first = getattr(entity, "first_name", "") or ""
                last = getattr(entity, "last_name", "") or ""
                name = " ".join(x for x in (first, last) if x).strip()
                handle = f"@{username}" if username else (name or uid)
                date_obj = getattr(msg, "date", None)
                items.append({
                    "platform": "telegram",
                    "id": str(getattr(msg, "id", "") or ""),
                    "chat_id": f"@{username}" if username else uid,
                    "from": handle,
                    "text": redact_secrets(text[:400]),
                    "unread": unread,
                    "date": date_obj.isoformat() if date_obj else "",
                })
                if len(items) >= safe_limit:
                    break
            return items

        return self._run_async(_fetch)

    def send_message(self, recipient: str, text: str) -> Dict[str, Any]:
        target_raw = str(recipient or "").strip()
        if not target_raw:
            raise ValueError("Telegram recipient (@username or numeric user ID) is required.")
        allowed = set(self.allowed_chats)
        if allowed and target_raw not in allowed and target_raw.lstrip("@") not in allowed:
            raise ValueError(f"Recipient '{target_raw}' is not in EZAN_TELEGRAM_ALLOWED_CHATS.")
        target: Any = int(target_raw) if target_raw.lstrip("-").isdigit() else target_raw

        async def _send(client) -> Dict[str, Any]:
            sent = await client.send_message(target, str(text))
            return {"message_id": getattr(sent, "id", None)}

        return self._run_async(_send)


class TelegramClient:
    """Official Telegram Bot API client (draft-first DM triage & confirmed send)."""

    BASE_URL = "https://api.telegram.org"

    def __init__(self, bot_token: Optional[str] = None, allowed_chats: Optional[str] = None, timeout: float = 15.0):
        load_dotenv_file()
        self._explicit_token = bot_token
        self._explicit_allowed = allowed_chats
        self.timeout = timeout

    @property
    def bot_token(self) -> str:
        return (self._explicit_token if self._explicit_token is not None else os.environ.get("EZAN_TELEGRAM_BOT_TOKEN", "")).strip()

    @property
    def allowed_chats(self) -> List[str]:
        raw = self._explicit_allowed if self._explicit_allowed is not None else os.environ.get("EZAN_TELEGRAM_ALLOWED_CHATS", "")
        return [c.strip() for c in str(raw or "").split(",") if c.strip()]

    @property
    def configured(self) -> bool:
        return bool(self.bot_token)

    def _require_configured(self) -> None:
        if not self.configured:
            raise RuntimeError("Telegram bot token not configured. Set EZAN_TELEGRAM_BOT_TOKEN in .env.")

    def _url(self, method: str) -> str:
        return f"{self.BASE_URL}/bot{self.bot_token}/{method}"

    def list_messages(self, limit: int = 10) -> List[Dict[str, Any]]:
        self._require_configured()
        safe_limit = clamp_int(limit, default=10, min_val=1, max_val=30)
        try:
            resp = requests.get(
                self._url("getUpdates"),
                params={"limit": min(safe_limit * 2, 100), "timeout": 0},
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Telegram HTTP {resp.status_code}")
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"Telegram API error: {data.get('description', 'unknown')}")
        except Exception as exc:
            raise RuntimeError(_mask_secret_in_text(str(exc), self.bot_token)) from None

        allowed = set(self.allowed_chats)
        items: List[Dict[str, Any]] = []
        for upd in reversed(data.get("result") or []):
            msg = upd.get("message") or upd.get("edited_message") or {}
            text = (msg.get("text") or msg.get("caption") or "").strip()
            chat = msg.get("chat") or {}
            chat_id = str(chat.get("id") or "")
            if not chat_id or not text:
                continue
            if allowed and chat_id not in allowed:
                continue
            sender = msg.get("from") or {}
            name = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x).strip()
            username = sender.get("username") or ""
            handle = f"@{username}" if username else (name or chat_id)
            items.append({
                "platform": "telegram",
                "id": str(msg.get("message_id") or upd.get("update_id") or ""),
                "chat_id": chat_id,
                "from": handle,
                "text": redact_secrets(text[:400]),
                "date": str(msg.get("date") or ""),
            })
            if len(items) >= safe_limit:
                break
        return items

    def send_message(self, chat_id: str, text: str) -> Dict[str, Any]:
        self._require_configured()
        target = str(chat_id or "").strip()
        if not target:
            raise ValueError("Telegram chat_id is required as recipient.")
        allowed = set(self.allowed_chats)
        if allowed and target not in allowed:
            raise ValueError(f"Chat ID '{target}' is not in EZAN_TELEGRAM_ALLOWED_CHATS.")
        try:
            resp = requests.post(
                self._url("sendMessage"),
                json={"chat_id": target, "text": str(text)},
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Telegram HTTP {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"Telegram API error: {data.get('description', 'unknown')}")
            return data.get("result") or {}
        except Exception as exc:
            raise RuntimeError(_mask_secret_in_text(str(exc), self.bot_token)) from None


class InstagramClient:
    """Official Meta Instagram Messaging Graph API client (Business/Creator accounts)."""

    BASE_URL = "https://graph.instagram.com/v21.0"

    def __init__(self, access_token: Optional[str] = None, ig_user_id: Optional[str] = None, timeout: float = 15.0):
        load_dotenv_file()
        self._explicit_token = access_token
        self._explicit_user_id = ig_user_id
        self.timeout = timeout

    @property
    def access_token(self) -> str:
        return (self._explicit_token if self._explicit_token is not None else os.environ.get("EZAN_INSTAGRAM_ACCESS_TOKEN", "")).strip()

    @property
    def ig_user_id(self) -> str:
        return (self._explicit_user_id if self._explicit_user_id is not None else os.environ.get("EZAN_INSTAGRAM_IG_USER_ID", "")).strip()

    @property
    def configured(self) -> bool:
        return bool(self.access_token and self.ig_user_id)

    def _require_configured(self) -> None:
        if not self.configured:
            raise RuntimeError(
                "Instagram Messaging API credentials not configured. "
                "Set EZAN_INSTAGRAM_ACCESS_TOKEN and EZAN_INSTAGRAM_IG_USER_ID in .env."
            )

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def list_messages(self, limit: int = 10) -> List[Dict[str, Any]]:
        self._require_configured()
        safe_limit = clamp_int(limit, default=10, min_val=1, max_val=25)
        try:
            resp = requests.get(
                f"{self.BASE_URL}/{self.ig_user_id}/conversations",
                headers=self._headers(),
                params={
                    "platform": "instagram",
                    "limit": safe_limit,
                    "fields": "id,updated_time,participants,messages.limit(2){id,message,from,created_time}",
                },
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Instagram Graph HTTP {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(_mask_secret_in_text(str(exc), self.access_token)) from None

        items: List[Dict[str, Any]] = []
        for conv in data.get("data") or []:
            msgs = (conv.get("messages") or {}).get("data") or []
            latest = msgs[0] if msgs else {}
            sender = latest.get("from") or {}
            sender_id = str(sender.get("id") or "")
            sender_name = sender.get("username") or sender.get("name") or sender_id
            # Prefer other participant ID as reply recipient when latest message is self
            reply_id = sender_id
            if not reply_id or reply_id == self.ig_user_id:
                for p in (conv.get("participants") or {}).get("data") or []:
                    pid = str(p.get("id") or "")
                    if pid and pid != self.ig_user_id:
                        reply_id = pid
                        sender_name = p.get("username") or p.get("name") or pid
                        break
            text = (latest.get("message") or "").strip()
            if not text:
                continue
            items.append({
                "platform": "instagram",
                "id": str(latest.get("id") or conv.get("id") or ""),
                "chat_id": reply_id,
                "from": f"@{sender_name}" if sender_name and not str(sender_name).startswith("@") else str(sender_name),
                "text": redact_secrets(text[:400]),
                "date": str(latest.get("created_time") or conv.get("updated_time") or ""),
            })
        return items

    def send_message(self, recipient_id: str, text: str) -> Dict[str, Any]:
        self._require_configured()
        target = str(recipient_id or "").strip()
        if not target:
            raise ValueError("Instagram recipient IGSID is required.")
        try:
            resp = requests.post(
                f"{self.BASE_URL}/{self.ig_user_id}/messages",
                headers=self._headers(),
                json={
                    "recipient": {"id": target},
                    "message": {"text": str(text)},
                },
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Instagram Graph HTTP {resp.status_code}: {resp.text[:200]}")
            return resp.json()
        except Exception as exc:
            raise RuntimeError(_mask_secret_in_text(str(exc), self.access_token)) from None


class CommsManager:
    """High-level coordinator exposing draft-first email, Telegram & Instagram DM actions."""

    def __init__(
        self,
        email_client: Optional[EmailClient] = None,
        draft_store: Optional[CommsDraftStore] = None,
        telegram_client: Optional[TelegramClient] = None,
        instagram_client: Optional[InstagramClient] = None,
        telegram_user_client: Optional[TelegramUserClient] = None,
    ):
        self.email = email_client or EmailClient()
        self.drafts = draft_store or CommsDraftStore()
        self.telegram_user = telegram_user_client or TelegramUserClient()
        self.telegram = telegram_client or TelegramClient()
        self.instagram = instagram_client or InstagramClient()

    def _active_telegram(self):
        """Prefer personal MTProto Telegram session when logged in; fall back to Bot API."""
        if self.telegram_user.configured:
            return self.telegram_user
        return self.telegram

    def triage_dms(self, platform: str = "all", limit: int = 10) -> str:
        plat = (platform or "all").strip().lower()
        targets: List[Tuple[str, Any]] = []
        if plat in ("all", "telegram"):
            targets.append(("telegram", self._active_telegram()))
        if plat in ("all", "instagram"):
            targets.append(("instagram", self.instagram))
        if not targets:
            return f"[ERROR] Unknown DM platform '{platform}'. Use 'all', 'telegram', or 'instagram'."

        sections: List[str] = []
        for name, client in targets:
            if not client.configured:
                if name == "telegram":
                    env_hint = (
                        "EZAN_TELEGRAM_API_ID + EZAN_TELEGRAM_API_HASH in .env and run "
                        "`./venv/bin/python scripts/login_telegram.py`"
                    )
                else:
                    env_hint = "EZAN_INSTAGRAM_ACCESS_TOKEN + EZAN_INSTAGRAM_IG_USER_ID in .env"
                sections.append(f"[{name.upper()}] Not configured ({env_hint}).")
                continue
            try:
                msgs = client.list_messages(limit=limit)
            except Exception as exc:
                sections.append(f"[{name.upper()} ERROR] {redact_secrets(str(exc))}")
                continue
            if not msgs:
                sections.append(f"[{name.upper()}] No recent DMs found.")
                continue
            lines = [f"[{name.upper()}] {len(msgs)} recent DM(s):"]
            for m in msgs:
                unread = m.get("unread")
                badge = f" | {unread} unread" if unread else ""
                lines.append(f"- [ID {m['chat_id']}{badge}] {m['from']}: \"{m['text']}\"")
            sections.append("\n".join(lines))
        return "\n\n".join(sections)

    def triage_inbox(
        self,
        limit: int = 10,
        unread_only: bool = False,
        search_query: str = "",
        folder: str = "INBOX",
    ) -> str:
        try:
            items = self.email.list_emails(
                folder=folder,
                limit=limit,
                unread_only=unread_only,
                search_query=search_query,
            )
        except Exception as exc:
            return f"[ERROR] Inbox triage failed: {redact_secrets(str(exc))}"
        if not items:
            return f"No matching emails found in {folder}."

        order = {"urgent": 0, "action": 1, "fyi": 2, "promo": 3}
        items.sort(key=lambda x: (order.get(x["priority"], 9), 0 if x["unread"] else 1))
        lines = [f"Inbox Triage ({folder}, {len(items)} message(s)):"]
        for it in items:
            badge = it["priority"].upper()
            flag = "UNREAD" if it["unread"] else "read"
            lines.append(
                f"- [UID {it['uid']} | {badge} | {flag}] {it['subject']} — from {it['from']} ({it['date']})"
            )
        return "\n".join(lines)

    def read_email(self, uid: str, folder: str = "INBOX") -> str:
        try:
            data = self.email.read_email(uid=uid, folder=folder)
        except Exception as exc:
            return f"[ERROR] Could not read email: {redact_secrets(str(exc))}"
        return (
            f"Email UID {data['uid']}\n"
            f"From: {data['from']}\n"
            f"To: {data['to']}\n"
            f"Date: {data['date']}\n"
            f"Subject: {data['subject']}\n\n"
            f"{data['body']}"
        )

    def draft_message(
        self,
        channel: str,
        recipient: str,
        body: str,
        subject: str = "",
        cc: str = "",
        platform: str = "",
        reply_to_uid: str = "",
    ) -> str:
        try:
            draft = self.drafts.create_draft(
                channel=channel,
                recipient=recipient,
                body=body,
                subject=subject,
                cc=cc,
                platform=platform,
                reply_to_uid=reply_to_uid,
            )
        except Exception as exc:
            return f"[ERROR] Could not save draft: {exc}"

        header = f"[DRAFT SAVED — NOT SENT] ID: {draft['id']} ({draft['channel'].upper()}/{draft['platform']})"
        meta = f"To: {draft['recipient']}"
        if draft["cc"]:
            meta += f" | Cc: {draft['cc']}"
        if draft["channel"] == "email":
            meta += f"\nSubject: {draft['subject']}"
        return (
            f"{header}\n{meta}\n\n{draft['body']}\n\n"
            f"To send, explicitly confirm: manage_drafts(action='send', draft_id='{draft['id']}', confirm=true)."
        )

    def manage_drafts(
        self,
        action: str = "list",
        draft_id: str = "",
        channel: str = "",
        confirm: bool = False,
    ) -> str:
        act = (action or "list").strip().lower()
        if act == "list":
            items = self.drafts.list_drafts(channel=channel or None, status="pending")
            if not items:
                return "No pending drafts."
            lines = [f"Pending Drafts ({len(items)}):"]
            for d in items:
                subj = f" | Subject: {d['subject']}" if d["channel"] == "email" else ""
                preview = d["body"].replace("\n", " ")[:90]
                lines.append(f"- [{d['id']}] {d['channel'].upper()}/{d['platform']} -> {d['recipient']}{subj}: \"{preview}\"")
            return "\n".join(lines)

        if act == "delete":
            if not draft_id:
                return "[ERROR] draft_id is required to delete a draft."
            return f"[SUCCESS] Deleted draft {draft_id}." if self.drafts.delete_draft(draft_id) else f"[NOTICE] Draft '{draft_id}' not found."

        if act == "send":
            if not draft_id:
                return "[ERROR] draft_id is required to send a draft."
            draft = self.drafts.get_draft(draft_id)
            if not draft:
                return f"[ERROR] Draft '{draft_id}' not found."
            if draft.get("status") == "sent":
                return f"[NOTICE] Draft '{draft_id}' was already sent."
            if not confirm:
                return (
                    f"[CONFIRMATION REQUIRED] Refusing to send draft '{draft_id}' without confirm=true.\n"
                    f"To: {draft['recipient']} | Channel: {draft['channel'].upper()}\n"
                    f"Ask Biruk for explicit approval before calling manage_drafts(action='send', draft_id='{draft_id}', confirm=true)."
                )
            if draft["channel"] == "email":
                try:
                    self.email.send_email(
                        recipient=draft["recipient"],
                        subject=draft.get("subject", ""),
                        body=draft["body"],
                        cc=draft.get("cc", ""),
                    )
                except Exception as exc:
                    return f"[ERROR] Failed to send email draft '{draft_id}': {redact_secrets(str(exc))}"
                self.drafts.mark_sent(draft_id)
                return f"[SUCCESS] Sent email draft '{draft_id}' to {draft['recipient']} (Subject: {draft.get('subject', '')})."

            # Live DM transports (Personal Telegram MTProto preferred, Bot API fallback, & Instagram Graph API)
            plat = (draft.get("platform") or "").strip().lower()
            if plat == "telegram":
                tg = self._active_telegram()
                if tg.configured:
                    try:
                        tg.send_message(draft["recipient"], draft["body"])
                    except Exception as exc:
                        return f"[ERROR] Failed to send Telegram draft '{draft_id}': {redact_secrets(str(exc))}"
                    self.drafts.mark_sent(draft_id)
                    return f"[SUCCESS] Sent Telegram DM draft '{draft_id}' to {draft['recipient']}."

            if plat == "instagram" and self.instagram.configured:
                try:
                    self.instagram.send_message(draft["recipient"], draft["body"])
                except Exception as exc:
                    return f"[ERROR] Failed to send Instagram draft '{draft_id}': {redact_secrets(str(exc))}"
                self.drafts.mark_sent(draft_id)
                return f"[SUCCESS] Sent Instagram DM draft '{draft_id}' to {draft['recipient']}."

            return (
                f"[NOTICE] No live DM transport is configured for '{draft['platform']}' yet. "
                f"Draft '{draft_id}' remains saved and ready to copy for {draft['recipient']}:\n\n{draft['body']}"
            )

        return f"[ERROR] Unknown manage_drafts action '{action}'. Use 'list', 'send', or 'delete'."
