import os
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
BOOKS_DIR = DATA_DIR / "books"
CHROMA_DIR = DATA_DIR / "chromadb"
SESSIONS_DIR = DATA_DIR / "sessions"
SESSION_DB_PATH = SESSIONS_DIR / "jarvis_sessions.db"
VOICES_DIR = BASE_DIR / "voices"

# Conversational & Episodic Memory Configuration
CONTEXT_TOKEN_LIMIT = 6000      # Soft max prompt budget before auto-compaction
CONTEXT_COMPACT_TARGET = 3800   # Target token budget after compacting older turns
MIN_RECENT_MESSAGES = 6         # Minimum recent messages preserved verbatim during compaction
MAX_EPISODIC_RECALL = 4         # Max episodic memories injected per turn
AUTO_RESTORE_SESSION = True     # Restore latest active session on startup

# Models Configuration
# Recommended for RTX 4070 (8GB VRAM)
LLM_MODEL = "qwen3.5:9b"                     # alternatives: "qwen2.5:7b-instruct-q4_K_M", "dolphin-llama3:8b"
LLM_THINK = False                            # Disable internal thinking chains on Qwen3/R1 for fast voice & tool routing
EMBED_MODEL = "nomic-embed-text"
STT_MODEL = "base.en"                     # faster-whisper speech recognition

# Hybrid Multi-Model Cloud Routing (optional; keys live in env or gitignored .env)
LLM_MODE = os.environ.get("EZAN_LLM_MODE", "hybrid")                # "local" | "hybrid" | "cloud"
CLOUD_PROVIDER = os.environ.get("EZAN_CLOUD_PROVIDER", "auto")      # "auto" | "gemini" | "openai_compat"
GEMINI_MODEL = os.environ.get("EZAN_GEMINI_MODEL", "gemini-3.5-flash")
GEMINI_VIDEO_MODEL = os.environ.get("EZAN_GEMINI_VIDEO_MODEL", "gemini-omni-1.2-flash")
OPENAI_COMPAT_BASE_URL = os.environ.get("EZAN_OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
OPENAI_COMPAT_MODEL = os.environ.get("EZAN_OPENAI_MODEL", "openai/gpt-4o-mini")
CLOUD_ESCALATE_CHAR_THRESHOLD = 1200         # Escalate long prompts to cloud in hybrid mode (when configured)

# Ollama Endpoint & GPU Latency Tuning
OLLAMA_HOST = "http://127.0.0.1:11434"
OLLAMA_KEEP_ALIVE = "30m"    # Keep active LLM warm in RTX 4070 VRAM
LLM_NUM_CTX = 12288          # Fits base prompt + 28 tool schemas (~4450 tok) + 6000-tok history; stays 100% GPU on qwen3.5:9b (5.9 GB)
LLM_TEMPERATURE = 0.3        # Crisp, deterministic tool routing & answers

# RAG Configuration
CHUNK_SIZE = 1000       # Characters per chunk
CHUNK_OVERLAP = 150     # Overlap to maintain context between chunks
TOP_K_RESULTS = 4       # How many relevant book passages to inject
MAX_RAG_DISTANCE = 420.0 # Maximum L2 distance for semantic relevance cutoff (tuned for nomic-embed-text Hit@1 8/8)

# Voice Configuration
VOICE_MODEL_NAME = "en_GB-alan-medium.onnx"
VOICE_MODEL_PATH = VOICES_DIR / VOICE_MODEL_NAME

# Vision Configuration (The Eyes)
YOLO_MODEL_NAME = "yolov8n.pt"
WEBCAM_DEVICE_INDEX = 0
VISION_CONF_THRESHOLD = 0.35
