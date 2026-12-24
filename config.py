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
LLM_MODEL = "qwen2.5:7b-instruct-q4_K_M"     # or "dolphin-llama3:8b"
EMBED_MODEL = "nomic-embed-text"
STT_MODEL = "base.en"                     # faster-whisper speech recognition

# Ollama Endpoint & GPU Latency Tuning
OLLAMA_HOST = "http://127.0.0.1:11434"
OLLAMA_KEEP_ALIVE = "30m"    # Keep active LLM warm in RTX 4070 VRAM
LLM_NUM_CTX = 4096           # Bounded KV cache so 7B/8B stays 100% on 8GB VRAM
LLM_TEMPERATURE = 0.3        # Crisp, deterministic tool routing & answers

# RAG Configuration
CHUNK_SIZE = 1000       # Characters per chunk
CHUNK_OVERLAP = 150     # Overlap to maintain context between chunks
TOP_K_RESULTS = 4       # How many relevant book passages to inject
MAX_RAG_DISTANCE = 320.0 # Maximum L2 distance for semantic relevance cutoff

# Voice Configuration
VOICE_MODEL_NAME = "en_GB-alan-medium.onnx"
VOICE_MODEL_PATH = VOICES_DIR / VOICE_MODEL_NAME

# Vision Configuration (The Eyes)
YOLO_MODEL_NAME = "yolov8n.pt"
WEBCAM_DEVICE_INDEX = 0
VISION_CONF_THRESHOLD = 0.35
