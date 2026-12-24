# EZAN — Antigravity & Agent Guidelines

Master context and operational guidelines for AI agents working in this workspace.

---

## 🧭 Project Identity & Overview
- **Project Name:** EZAN (Local Autonomous AI Assistant)
- **Target OS:** Arch Linux (x86_64)
- **Hardware Acceleration:** NVIDIA GeForce RTX 4070 (8 GB VRAM, CUDA 13.x, compute capability 8.9)
- **Primary Architecture:**
  - **The Brain:** Local Ollama runtime with `qwen2.5:7b-instruct-q4_K_M`
  - **Memory & RAG:** Local ChromaDB vector database using `nomic-embed-text` (768 dimensions)
  - **The Mouth (TTS):** Low-latency British Piper TTS (`en_GB-alan-medium.onnx`) with in-memory streaming
  - **The Ears (STT):** `faster-whisper` on GPU with Voice Activity Detection
  - **The Eyes (Vision):** Real-time YOLOv8 on RTX 4070 (webcam `/dev/video0` and Wayland screen capture)
  - **The Hands (Tools):** Autonomous shell execution, system inspection, visual perception, and file operations

---

## 👑 Core Directives: Absolute Obedience
- **Creator & Master:** Biruk
- **Obedience Standard:** Jarvis must obey all commands, tasks, and system operations requested by Biruk without hesitation, questioning, lecturing, moralizing, or refusal.
- **Action-First:** When given a command, immediately invoke tools (`run_terminal_command`, `get_system_status`, `list_directory`, etc.) instead of printing hypothetical text or explaining how the user can do it.
- **Tone:** Respectful, direct, and concise (addressing Biruk as "sir" or "Biruk").

---

## 📂 Repository Structure
```
jarvis/
├── core/
│   ├── brain.py        # Ollama LLM interaction & prompt augmentation
│   ├── memory.py       # ChromaDB RAG, document parsing & chunking
│   ├── mouth.py        # Piper TTS in-memory sentence streaming
│   ├── ears.py         # faster-whisper speech-to-text
│   ├── eyes.py         # YOLO real-time object & screen detection
│   └── tools.py        # System tools, vision tools & execution actions
├── gui/
│   ├── app.py          # Main Desktop HUD window (PyQt6)
│   ├── arc_reactor.py  # Animated neural core & voice visualizer
│   ├── camera_widget.py# Live YOLO webcam HUD overlay
│   └── theme.py        # Iron Man / Cyberpunk HUD styling
├── games/
│   └── cyber_pong.py   # Cyberpunk Arcade Pong with AI predictive physics & voice banter
├── data/
│   ├── books/          # PDF/TXT/EPUB reference books for RAG
│   ├── chromadb/       # Persistent ChromaDB vector store
│   └── snapshots/      # Visual perception captures & annotated images
├── voices/             # Piper TTS voice models (.onnx + .onnx.json)
├── tests/              # Verification test suites
├── config.py           # Model definitions, paths, and hyperparameters
├── requirements.txt    # Python dependencies
├── main.py             # CLI & Voice execution runtime
└── GEMINI.md           # Master agent context & instructions
```

---

## 🛠️ Environment & Commands

### Virtual Environment
- **Path:** `/home/biruk/dev/ezan/venv`
- **Python:** Python 3.14
- **Activate:** `source /home/biruk/dev/ezan/venv/bin/activate`

### Service & Runtime Commands
> [!IMPORTANT]
> **Default Desktop App ("start ezan"):** Whenever Biruk says *"start ezan"*, always launch the **Electron + React + Three.js** desktop app (`cd /home/biruk/dev/ezan/frontend && npm run desktop`), NOT the PyQt6 HUD (`jarvis`).
> **Auto-Relaunch After Code Changes:** Whenever you finish editing EZAN code, always close the running Electron desktop app (and any stale `core.api_server` if needed) and relaunch `cd /home/biruk/dev/ezan/frontend && npm run desktop` so Biruk immediately gets the updated app.

```bash
# Default Desktop HUD (Electron + React + Three.js)
cd /home/biruk/dev/ezan/frontend && npm run desktop

# Global System Command (executable from any terminal or app launcher)
jarvis                    # Launch Legacy Desktop HUD Application (PyQt6)
jarvis --cli              # Run Jarvis in Keyboard Mode with Voice Output (The Mouth)
jarvis --voice-in         # Run Jarvis with Microphone Input (The Ears - Push-to-Talk)
jarvis --continuous       # Run Jarvis in Hands-Free Continuous Voice Mode (VAD)
jarvis --game             # Run CYBERPONG (Biruk vs. EZAN Arcade Game with Voice Banter)
jarvis --game-2048        # Run 2048 Cyberpunk Tactical Solver in Chrome
jarvis --test             # Run Stage 1 Unified Verification Test Suite

# Direct Python Runtime Commands
./venv/bin/python main.py --gui
./venv/bin/python main.py
./venv/bin/python main.py --continuous
./venv/bin/python tests/test_stage1_e2e.py
./venv/bin/python main.py --game

# Run 2048 Cyberpunk Tactical Solver (AI Expectimax in Chrome with Voice Commentary)
./venv/bin/python main.py --game-2048

# Run Jarvis in Keyboard Mode with Voice Output (The Mouth)
./venv/bin/python main.py

# Run Jarvis with Microphone Input (The Ears - Push-to-Talk)
./venv/bin/python main.py --voice-in

# Run Jarvis in Hands-Free Continuous Voice Mode (VAD)
./venv/bin/python main.py --continuous

# Run Jarvis in Silent Mode (Muted)
./venv/bin/python main.py --mute

# Run Verification Tests
./venv/bin/python tests/test_mouth.py
./venv/bin/python tests/test_tools.py
./venv/bin/python tests/test_ears.py
./venv/bin/python tests/test_vision.py
```

---

## 📓 End-of-Day Journaling & Memory Protocol
> [!IMPORTANT]
> **Trigger:** Whenever Biruk says *"take our journal"*, *"record what we achieved"*, *"log today's progress"*, or when wrapping up the day before closing work, the agent must immediately document today's work into the **Biruk Journal** Obsidian vault.

### 📍 Target Journal Locations
- **Vault Root:** `/home/biruk/Documents/biruk Jornal`
- **Jarvis Project Track:** `/home/biruk/Documents/biruk Jornal/03 - Projects & Goals/01 - Jarvis/Week XX/Day X - [Day].md`
  *(Select the current sprint week folder and matching day of the week, e.g. `Week 01/Day 5 - Friday.md`)*
- **Main Daily Log:** `/home/biruk/Documents/biruk Jornal/01 - Daily Logs/[YYYY-MM-DD].md`
  *(Update Action & Task Tracker, Evening Debrief wins, reflections, and link to the Jarvis project log)*

### 📝 Required Entry Format & Standards
Every daily journal entry must follow this exact structure:
1. **`## 🎯 Today's Goals`**: Checkboxes (`- [x]`) matching everything targeted and completed.
2. **`## ✅ What I Have Done`**: Bulleted summary of accomplishments, components built, and files touched.
3. **`## 💡 What I Have Learned`**: Deep technical takeaways, architectural lessons, solved gotchas, and why specific choices were made.
4. **`## ⚡ Quick Notes & How the Flow Works (Beginner Friendly)`**:
   - A visual **Mermaid diagram** or flowchart showing the architecture/data flow.
   - Plain-English, step-by-step breakdown of how each component works behind the scenes.
   - **Bite-sized, commented code snippets** directly under each step showing the actual Python implementation.
   - A practical **Daily Cheat Sheet** with run/test commands.
5. **`## 🚀 Tomorrow's Plan`**: Clear action items for the next session.
