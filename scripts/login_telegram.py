#!/usr/bin/env python3
"""
One-time interactive login for Biruk's personal Telegram account (MTProto via Telethon).

Usage:
  1. Get your `api_id` and `api_hash` from https://my.telegram.org (API development tools).
  2. Add them to `/home/biruk/dev/ezan/.env`:
       EZAN_TELEGRAM_API_ID=12345678
       EZAN_TELEGRAM_API_HASH=your_api_hash_here
  3. Run:
       ./venv/bin/python scripts/login_telegram.py
  4. Enter your phone number, login code, and optional 2FA password right here in the terminal.
     (Session is saved to gitignored `data/telegram_user.session` with chmod 600.)
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.comms import DEFAULT_TELEGRAM_SESSION
from core.llm_providers import load_dotenv_file


def main() -> None:
    load_dotenv_file()

    api_id_raw = (os.environ.get("EZAN_TELEGRAM_API_ID") or "").strip()
    api_hash = (os.environ.get("EZAN_TELEGRAM_API_HASH") or "").strip()

    if not api_id_raw:
        api_id_raw = input("Enter EZAN_TELEGRAM_API_ID (from https://my.telegram.org): ").strip()
    if not api_hash:
        api_hash = input("Enter EZAN_TELEGRAM_API_HASH (from https://my.telegram.org): ").strip()

    try:
        api_id = int(api_id_raw)
    except ValueError:
        print("[-] Invalid api_id (must be an integer).")
        sys.exit(1)
    if not api_hash:
        print("[-] api_hash cannot be empty.")
        sys.exit(1)

    session_file = Path(os.environ.get("EZAN_TELEGRAM_SESSION") or DEFAULT_TELEGRAM_SESSION)
    session_file.parent.mkdir(parents=True, exist_ok=True)
    session_base = str(session_file)
    if session_base.endswith(".session"):
        session_base = session_base[:-8]

    from telethon.sync import TelegramClient

    print(f"\n[*] Logging in to personal Telegram account...")
    print(f"[*] Session will be saved privately at: {session_base}.session\n")

    with TelegramClient(session_base, api_id, api_hash) as client:
        me = client.get_me()
        handle = f"@{me.username}" if getattr(me, "username", None) else getattr(me, "first_name", "User")
        print(f"\n[+] Logged in successfully as {handle} (ID: {me.id})!")

    actual_session = Path(f"{session_base}.session")
    if actual_session.exists():
        os.chmod(actual_session, 0o600)
        print(f"[+] Secured permissions (chmod 600) on {actual_session}")

    print("[+] EZAN can now triage your personal Telegram DMs and draft/send replies (with confirm=true).")


if __name__ == "__main__":
    main()
