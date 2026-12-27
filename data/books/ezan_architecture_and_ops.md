# EZAN v2.0 Architecture, Tools & Operations Guide

Concise operational reference for EZAN, Biruk's local-first AI assistant on Arch Linux (RTX 4070 8 GB VRAM).

---

## 1. Hybrid Brain Architecture
- **Local Commander (`qwen3.5:9b` via Ollama):** Fast voice, HUD orchestration, app launching, system actions, and tool routing (`LLM_THINK=False`, `LLM_NUM_CTX=12288`, `5.9 GB` / 100% GPU).
- **Cloud Hybrid Router (`core/llm_providers.py`):** Configured in `.env` with `EZAN_LLM_MODE=hybrid`, `EZAN_CLOUD_PROVIDER=gemini`, and `EZAN_GEMINI_MODEL=gemini-3.5-flash-lite` (automatic fallback to local Ollama if cloud fails or is offline).
- **Specialist Executor (`core/claude_bridge.py` / `claude_delegate`):** Delegates heavy coding, multi-file refactoring, deep architecture review, or complex writing to local Claude Code CLI (`claude -p`, `shell=False`, default free model `claude-haiku-5-5`).
  - `mode="read"` (default): read-only `--permission-mode plan`.
  - `mode="execute"`: allows file edits via `acceptEdits`, **requires `confirm=true`**.
  - Strips `EZAN_*`, `GEMINI_*`, and `OPENAI_*` env secrets from child process; `--no-session-persistence`; logs to gitignored `data/claude_audit.jsonl` (`chmod 600`).

---

## 2. Connected Social & Comms Suite (41 Total Tools)
All 6 platform suites enforce **defense-in-depth**: read-only runs immediately; **every mutating/outbound/destructive action refuses unless `confirm=true`**; secrets/keys/`*.session`/`.env` files are hard-blocked from upload; remote URLs enforce public HTTPS + SSRF checks; incoming external text is tagged `[UNTRUSTED_<PLATFORM>_DATA]`; all actions log to `chmod 600` gitignored audit files (`data/<platform>_audit.jsonl`).

| Platform | Tool | Auth & Key Notes |
|---|---|---|
| **Telegram** | `telegram_control` | Personal MTProto session (`data/telegram_user.session`, `chmod 600`). Full DMs, groups, channels, media, replies, edits, deletes, pins, schedules. |
| **Gmail** | `gmail_control` | IMAP/SMTP App Password (`team.ezanai@gmail.com`). Triage, search, read, sandboxed attachments (`data/gmail_downloads/`), threaded replies, archive, move, trash. |
| **Discord** | `discord_control` | Official Bot REST API v10 (`ezan#1938` in `EZAN HQ`, capped `429` retry). Channels, threads, embeds, files, edits, deletes, reactions, pins, DMs. |
| **Instagram** | `instagram_control` | Official Meta Graph API v21.0 (`@astu.connect`, Creator). DMs, posts, comments, photo/reel/carousel publishing (public HTTPS URLs). |
| **TikTok** | `tiktok_control` | Official Open API v2 Sandbox (`AstuConnect`, hex SHA-256 PKCE via `scripts/login_tiktok.py`, auto-refreshing `data/tiktok_tokens.json`). Videos, drafts, Direct Post (`SELF_ONLY` default). |
| **Reddit** | `reddit_control` | Official OAuth2 REST API. Ready for keys once Data Access Request (`astuconnects`) is approved. |

Reusable setup playbook lives globally at `~/.gemini/config/skills/social-media-connect/SKILL.md`.

---

## 3. Desktop HUD, Daemon & Services
- **Start Desktop HUD (Electron + React + Three.js):** `cd /home/biruk/dev/ezan/frontend && npm run desktop`
- **Live HUD Ops (`TodayCard.jsx`):** Tabbed `CLOCK | ALERTS | REMIND | MEM` wired to `/api/alerts`, `/api/reminders` (GET + quick-add POST), and `/api/memories`.
- **Vision Controls (`WorldAccessCard.jsx`):** `NET` (relay map), `CAM` (live YOLOv8 WebSocket), and `SNAP` (one-shot `/api/vision/snapshot`).
- **Stream Cancel:** Client disconnects trigger `cancel_event` in `core/api_server.py` to immediately close in-flight LLM streams and release `_lock`.
- **Background Monitor Daemon:** `systemctl --user status ezan-monitor.service` (enabled and active; runs `python -m core.daemon`).

---

## 4. Security Boundaries (`core/security.py`)
- Blocks destructive shell commands (`rm -rf /`, `mkfs`, `dd` to block devices, curl-pipe-shell, power commands).
- Blocks reading/writing credential stores (`.env`, `.ssh/id_*`, `.aws/credentials`, `.netrc`, `*.session`, `*.session-journal`, `/etc/shadow`, `/proc/*/environ`).
- Blocks SSRF metadata hosts (`169.254.169.254`, `metadata.google.internal`).
- Redacts API keys, tokens, and private keys from tool outputs and audit logs.
- GitHub Pages policy & verification site: `https://biruktadele.github.io/ezan/` (`docs/`).
