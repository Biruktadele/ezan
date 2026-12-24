# EZAN — Local Autonomous AI Assistant (v2.0)

An offline-first, private AI assistant built for **Arch Linux (x86_64)** on an **NVIDIA GeForce RTX 4070 (8 GB VRAM)**, featuring an Electron + React + Three.js 3D desktop HUD, a FastAPI/WebSocket backend, local voice I/O, YOLOv8 vision, RAG + episodic memory, Obsidian integration, and 28 autonomous tools.

> **New here?** See [USER_GUIDE.md](USER_GUIDE.md) for daily commands, voice/tool workflows, custom skills, systemd daemon setup, and troubleshooting.

---

## Architecture

```
            [ Electron + React + Three.js Desktop HUD ]
                │  app://jarvis (localhost IPC & WS)
                ▼
  ┌─────────────────────────┬─────────────────────────────┐
  │ FastAPI + WS (:8000)    │ Persistent Voice Worker     │
  │ core/api_server.py      │ faster-whisper + Piper TTS  │
  └───────────┬─────────────┴──────────────┬──────────────┘
              ▼                            ▼
     [ AssistantBrain (core/brain.py) — Ollama Runtime ]
     qwen2.5:7b-instruct-q4_K_M  |  4096 ctx  |  30m warm VRAM
              │
  ┌───────────┼──────────────────┬────────────────────────┐
  ▼           ▼                  ▼                        ▼
[ Memory ]  [ 28 Tools ]      [ Vision & Eyes ]       [ Daemon ]
SQLite +    core/tools.py     YOLOv8 + OpenCV         core/daemon.py
ChromaDB    core/security.py  moondream VLM           Alerts + Reminders
RAG Books   Obsidian / Web    Face recognition        systemd user unit
```

### Core Capabilities
- **Local LLM Brain:** `qwen2.5:7b-instruct-q4_K_M` via Ollama (`40.2 tok/s`, 100% tool routing on local RTX 4070 benchmark), with fallback prompt-based tool mode for non-native models (`dolphin-llama3:8b`).
- **Voice I/O:** Low-latency `faster-whisper` STT (`base.en`) and British Piper TTS (`en_GB-alan-medium.onnx`).
- **Vision:** Real-time YOLOv8 webcam stream (`/ws/vision`), screen capture, `moondream` VQA, and persistent face memory.
- **Persistent Memory:** SQLite session checkpointing with tool-boundary-safe token compaction + ChromaDB episodic recall and RAG over `data/books/`.
- **28 Autonomous Tools:** Shell execution, file I/O, system metrics, Hyprland app/window control, Obsidian vault (`search_notes`, `read_note`, `append_note`), Playwright headless web search/browsing, dev skills (`git_auto_commit`, `review_code`), declarative custom skills (`skills/`), parallel `delegate_task` orchestration, reminders, and proactive system alerts.
- **Security Boundaries (`core/security.py`):** Regex-based command validation, sensitive credential/system path guards, `shell=False` app launching, protected-process termination guards, secret redaction on tool outputs, custom-skill env sanitization, cloud-metadata SSRF blocking, and strict localhost/Electron CORS & WebSocket origin enforcement.

---

## Project Structure

```text
jarvis/
├── config.py                  # Models, VRAM/context tuning, paths, thresholds
├── main.py                    # Rich CLI, voice modes, legacy GUI & games launcher
├── core/
│   ├── api_server.py          # FastAPI + WebSocket backend (:8000)
│   ├── brain.py               # Ollama inference, streaming, tool routing, compaction
│   ├── browser.py             # Playwright headless web search & page extraction
│   ├── daemon.py              # Health monitor daemon, alerts & JSON reminder store
│   ├── delegation.py          # Parallel sub-worker task orchestrator
│   ├── dev_skills.py          # git_auto_commit, review_code, schema validation
│   ├── ears.py                # faster-whisper STT with VAD
│   ├── eyes.py                # YOLOv8 webcam/screen vision + moondream VQA
│   ├── face_memory.py         # Persistent face recognition registry
│   ├── memory.py              # ChromaDB RAG ingestion & querying
│   ├── mouth.py               # Piper TTS streaming output
│   ├── notes.py               # Sandboxed Obsidian vault integration
│   ├── security.py            # Centralized command/path/origin/secret guards
│   ├── session_memory.py      # SQLite checkpoints, compaction & episodic recall
│   ├── skill_registry.py      # Pydantic-validated declarative custom skills
│   └── tools.py               # 28 tool handlers & Ollama JSON schemas
├── frontend/                  # Default Electron + React + Three.js desktop HUD
│   ├── electron/              # Main process, preload, backend/voice bridges
│   └── src/                   # HUD components, 3D avatar, gestures, hooks
├── gui/                       # Legacy PyQt6 / QML desktop HUDs
├── games/                     # CyberPong & 2048 tactical AI solver
├── scripts/
│   └── ezan-monitor.service # Optional systemd --user daemon unit
├── skills/                    # Declarative custom skills (e.g. repo_health)
├── data/                      # Books, ChromaDB, SQLite sessions, faces, snapshots
├── voices/                    # Piper ONNX voice models
└── tests/                     # Unit, security, schema-parity & E2E suites
```

---

## Quick Setup (Arch Linux)

### 1. System Prerequisites & Models
```bash
sudo pacman -S ollama python-pip nodejs npm
ollama serve

# Pull active models (RTX 4070 8 GB VRAM)
ollama pull qwen2.5:7b-instruct-q4_K_M
ollama pull nomic-embed-text
ollama pull moondream:latest
```

### 2. Python Environment
```bash
cd /home/biruk/dev/ezan
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Desktop HUD Dependencies
```bash
cd /home/biruk/dev/ezan/frontend
npm install
npm run build
```

---

## Running EZAN

### Default Desktop HUD (Electron + React + Three.js)
```bash
cd /home/biruk/dev/ezan/frontend && npm run desktop
```
*(Automatically starts `core.api_server` on `127.0.0.1:8000` and the persistent voice worker.)*

### CLI, Voice & Games
```bash
./venv/bin/python main.py                  # Keyboard CLI with TTS voice output
./venv/bin/python main.py --mute           # Text-only CLI
./venv/bin/python main.py --voice-in       # Push-to-talk microphone mode
./venv/bin/python main.py --continuous     # Hands-free continuous VAD mode
./venv/bin/python main.py --list-sessions  # List saved SQLite sessions
./venv/bin/python main.py --game           # Launch CyberPong
./venv/bin/python main.py --game-2048      # Launch 2048 AI tactical solver
```

---

## Verification & Testing

```bash
# Fast unit, security, daemon, notes, dev skills, schema parity & delegation tests
./venv/bin/python -m unittest \
  tests/test_security.py \
  tests/test_notes.py \
  tests/test_skill_registry.py \
  tests/test_daemon.py \
  tests/test_dev_skills.py \
  tests/test_delegation.py -v

# Additional module & end-to-end suites
./venv/bin/python tests/test_session_memory.py
./venv/bin/python tests/test_stage2_e2e.py
./venv/bin/python tests/benchmark_stage2.py --all
```
