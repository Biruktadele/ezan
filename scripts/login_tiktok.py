#!/usr/bin/env python3
"""
One-time interactive OAuth 2.0 (PKCE) login for TikTok Open API v2.

Usage:
  1. Create an app at https://developers.tiktok.com/ with:
       - Login Kit (redirect URI: http://127.0.0.1:8765/callback)
       - Content Posting API
       - Scopes: user.info.basic,video.list,video.upload,video.publish
  2. Save EZAN_TIKTOK_CLIENT_KEY and EZAN_TIKTOK_CLIENT_SECRET in `.env`.
  3. Run:
       ./venv/bin/python scripts/login_tiktok.py
  4. Approve in your browser; tokens are saved privately at `data/tiktok_tokens.json` (chmod 600).
"""

import base64
import hashlib
import os
import secrets
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.llm_providers import load_dotenv_file
from core.tiktok_suite import DEFAULT_TIKTOK_TOKENS_PATH, TIKTOK_API_BASE

REDIRECT_URI = "http://127.0.0.1:8765/callback"
SCOPES = "user.info.basic,video.list,video.upload,video.publish"


def main() -> None:
    load_dotenv_file()
    client_key = (os.environ.get("EZAN_TIKTOK_CLIENT_KEY") or "").strip()
    client_secret = (os.environ.get("EZAN_TIKTOK_CLIENT_SECRET") or "").strip()
    if not (client_key and client_secret):
        print("[-] Missing EZAN_TIKTOK_CLIENT_KEY or EZAN_TIKTOK_CLIENT_SECRET in .env.")
        sys.exit(1)

    state = secrets.token_urlsafe(24)
    code_verifier = secrets.token_urlsafe(64)
    # TikTok Desktop Login Kit requires lowercase hex-encoded SHA-256 (not base64url)
    code_challenge = hashlib.sha256(code_verifier.encode("ascii")).hexdigest()

    params = {
        "client_key": client_key,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    auth_url = f"https://www.tiktok.com/v2/auth/authorize/?{urlencode(params)}"
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            if qs.get("state", [""])[0] != state:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Invalid OAuth state.")
                return
            result["code"] = qs.get("code", [""])[0]
            result["error"] = qs.get("error", [""])[0]
            result["done"] = True
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"TikTok login complete! You can close this tab and return to EZAN.")

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 8765), Handler)
    print("\n[*] Opening TikTok authorization page in your browser...")
    print(f"[*] If it doesn't open automatically, visit:\n{auth_url}\n")
    webbrowser.open(auth_url)
    while not result.get("done"):
        server.handle_request()
    server.server_close()

    if result.get("error") or not result.get("code"):
        print(f"[-] Authorization failed: {result.get('error') or 'no code returned'}")
        sys.exit(1)

    resp = requests.post(
        f"{TIKTOK_API_BASE}/oauth/token/",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "client_key": client_key,
            "client_secret": client_secret,
            "code": result["code"],
            "grant_type": "authorization_code",
            "redirect_uri": REDIRECT_URI,
            "code_verifier": code_verifier,
        },
        timeout=20,
    )
    if resp.status_code != 200:
        print(f"[-] Token exchange failed: HTTP {resp.status_code} — {resp.text[:200]}")
        sys.exit(1)
    data = resp.json()
    if not data.get("access_token") and isinstance(data.get("data"), dict):
        data = data["data"]
    if not data.get("access_token"):
        err_code = data.get("error") or (data.get("data") or {}).get("error_code") or "unknown"
        err_desc = data.get("error_description") or (data.get("data") or {}).get("description") or str(list(data.keys()))
        print(f"[-] No access_token returned by TikTok: {err_code} — {err_desc}")
        sys.exit(1)

    data["expires_at"] = time.time() + int(data.get("expires_in", 86400))
    DEFAULT_TIKTOK_TOKENS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_TIKTOK_TOKENS_PATH.write_text(__import__("json").dumps(data, indent=2), encoding="utf-8")
    os.chmod(DEFAULT_TIKTOK_TOKENS_PATH, 0o600)
    print(f"[+] TikTok tokens saved privately at {DEFAULT_TIKTOK_TOKENS_PATH} (chmod 600).")


if __name__ == "__main__":
    main()
