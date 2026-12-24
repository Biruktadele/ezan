# EZAN — Daily User Guide

A practical quick-reference for running, customizing, and maintaining EZAN on Arch Linux.

---

## 1. Starting EZAN

### Desktop HUD (Recommended)
```bash
cd /home/biruk/dev/ezan/frontend && npm run desktop
```
This launches the Electron + React + Three.js HUD (`app://ezan`), automatically spawning:
- **Backend API & WebSocket server:** `http://127.0.0.1:8000` (`core.api_server`)
- **Voice worker:** `faster-whisper` STT + Piper TTS (`frontend/electron/voice_worker.py`)
- **Background monitor thread:** checks Ollama, RTX 4070 temp/VRAM, CPU/RAM/disk, battery, and due reminders every 45 seconds.

**HUD Shortcuts:**
- `F11` — Toggle fullscreen
- `F12` or `Ctrl+Shift+I` — Toggle DevTools
- `Ctrl+R` — Reload HUD

### Keyboard & Voice CLI
```bash
cd /home/biruk/dev/ezan
./venv/bin/python main.py                # Text input + spoken Piper TTS reply
./venv/bin/python main.py --mute         # Silent text-only mode
./venv/bin/python main.py --voice-in     # Push-to-talk microphone input
./venv/bin/python main.py --continuous   # Hands-free continuous VAD voice mode
./venv/bin/python main.py --new-session  # Start fresh instead of restoring last session
./venv/bin/python main.py --session <id> # Resume a specific session by ID prefix
```

### CLI Slash Commands
| Command | Purpose |
| :--- | :--- |
| `/sessions` | List saved SQLite conversation checkpoints |
| `/resume <id_prefix>` | Restore a saved conversation session |
| `/new` | Summarize/save current session and start a clean one |
| `/memory` | Show recent long-term episodic memories |
| `/remember <fact>` | Save a preference or fact to episodic memory |
| `/stats` | Show context token usage, compaction count, and turns |
| `/compact` | Manually compact and summarize older turns |
| `/help` | Display the full CLI command reference |

---

## 2. What You Can Ask EZAN To Do

- **System & Terminal:** *"Check my GPU temp"*, *"List files in core/"*, *"Run git status"*, *"Read config.py"*
- **Apps & Windows (Hyprland):** *"Open Obsidian"*, *"Launch Chrome"*, *"What apps are open?"*, *"Close Firefox"*
- **Vision & Face Memory:** *"Look through the camera — am I wearing glasses?"*, *"What's on my screen?"*, *"Remember my face as Biruk"*, *"Who do you know?"*
- **Obsidian Vault:** *"Search my notes for Week 3"*, *"Read my latest daily log"*, *"Append this win to Week 03"*
- **Web Research (Playwright):** *"Search the web for Hyprland IPC docs"*, *"Read https://wiki.archlinux.org/..."*
- **Developer Skills:** *"Preview a git commit message for ."*, *"Review my code in core/tools.py"*, *"Run the repo_health skill"*
- **Memory & Reminders:** *"Remember that I prefer concise replies"*, *"Remind me in 20 minutes to stretch"*, *"Check my alerts"*
- **Parallel Delegation:** *"Delegate a research and code check across these targets"*

---

## 3. Adding Books & Notes to RAG

Drop `.pdf`, `.txt`, or `.md` reference files into:
```text
/home/biruk/dev/ezan/data/books/
```
EZAN chunks and embeds them with `nomic-embed-text` into `data/chromadb/` for local retrieval during non-greeting queries.

---

## 4. Creating Custom Skills

Add a folder under `/home/biruk/dev/ezan/skills/<skill_name>/` with:
1. `skill.json` — Declarative manifest (`name` in snake_case, `description`, `runner`: `"python"` or `"bash"`, relative `entrypoint`, `timeout_seconds`, and `parameters`).
2. Your script (e.g., `run.py` or `run.sh`) — reads JSON arguments from `stdin` or `$EZAN_SKILL_ARGS`.

See [skills/repo_health/](skills/repo_health/) for a working template. Custom skills automatically run with sanitized environment variables (secret keys stripped) and redacted outputs.

---

## 5. Optional: 24/7 Background Monitor Daemon (`systemd`)

Normally alerts and reminders run while the Electron HUD is open. To keep them active all the time in the background:

```bash
mkdir -p ~/.config/systemd/user
cp /home/biruk/dev/ezan/scripts/ezan-monitor.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now ezan-monitor.service

# Check status / logs
systemctl --user status ezan-monitor.service
journalctl --user -u ezan-monitor.service -f
```

Reminders are persisted in `/home/biruk/dev/ezan/data/schedules.json` and trigger desktop notifications via `notify-send` (with `hyprctl notify` fallback).

---

## 6. Security Defaults

All guardrails live in [core/security.py](core/security.py):
- **Terminal commands:** Blocks destructive recursive `rm` on root/home/system dirs, disk formatting/partitioning, raw block-device `dd`/redirects, power commands, fork bombs, and `curl|wget ... | sh`. Normal dev commands (`rm -rf ./dist`, `git`, `nvidia-smi`, etc.) remain allowed.
- **Files & notes:** Blocks `/etc/shadow`, `/etc/sudoers`, `/proc/*/environ`, `~/.ssh/id_*`, `.env` (`.env.example`/`.sample`/`.template` allowed), writes to OS system directories, and Obsidian vault path escapes.
- **Apps & processes:** App launching uses `shell=False`; `close_application` refuses flags, names shorter than 2 chars, and protected processes (`systemd`, `hyprland`, `electron`, `jarvis`, `ollama`, etc.).
- **Local API & WebSocket:** Only allows `app://ezan` and local dev origins; `/ws/vision` rejects foreign `Origin` headers with close code `1008`.
- **Browser:** Blocks cloud-metadata / link-local SSRF targets (`169.254.169.254`, `metadata.google.internal`).
- **Outputs & skills:** Redacts obvious API keys, tokens, and private key blocks in command/file/skill outputs.

---

## 7. Quick Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| HUD shows Ollama disconnected | Run `ollama serve` and confirm `curl http://127.0.0.1:11434/api/tags` responds |
| Backend `:8000` health check | Run `curl http://127.0.0.1:8000/health` (check `ollamaConnected`, `dbReady`, `chromaReady`) |
| Electron GPU/Vulkan warning on Wayland | Non-fatal warning from `wayland_surface_factory.cc`; ignore or launch with `ELECTRON_FORCE_X11=1` |
| Camera won't open in HUD | Check `ls /dev/video*` and confirm no other app is locking `/dev/video0` |
| Stale backend after editing Python | Stop old `core.api_server` and relaunch `cd frontend && npm run desktop` |
| Reset or inspect configuration | Edit [config.py](config.py) (`LLM_MODEL`, `LLM_NUM_CTX`, `OLLAMA_KEEP_ALIVE`, `VISION_CONF_THRESHOLD`) |
