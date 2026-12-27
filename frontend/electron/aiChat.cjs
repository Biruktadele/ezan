const http = require("http");
const { httpCheck } = require("./backendBridge.cjs");

const OLLAMA_HOST = "127.0.0.1";
const OLLAMA_PORT = 11434;
const API_PORT = 8000;
const PREFERRED_MODELS = ["qwen3.5:9b", "qwen2.5:7b-instruct-q4_K_M", "dolphin-llama3:8b"];

const activeRequests = new Map();

function fetchAvailableModels() {
  return new Promise((resolve) => {
    const req = http.get(
      { host: OLLAMA_HOST, port: OLLAMA_PORT, path: "/api/tags", timeout: 1500 },
      (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          resolve({ ok: false, models: [] });
          return;
        }
        let raw = "";
        res.on("data", (c) => {
          raw += c;
        });
        res.on("end", () => {
          try {
            const parsed = JSON.parse(raw);
            const names = Array.isArray(parsed.models)
              ? parsed.models.map((m) => m.name).filter(Boolean)
              : [];
            resolve({ ok: true, models: names });
          } catch {
            resolve({ ok: false, models: [] });
          }
        });
      }
    );
    req.on("error", () => resolve({ ok: false, models: [] }));
    req.on("timeout", () => {
      req.destroy();
      resolve({ ok: false, models: [] });
    });
  });
}

async function startAiChatStream(sender, { requestId, messages = [], model = null }) {
  if (!requestId || !sender) return;

  const emit = (payload) => {
    if (!sender.isDestroyed()) {
      sender.send("jarvis:ai-chat-event", { requestId, ...payload });
    }
  };

  emit({ type: "status", status: "INITIALIZING" });

  // Prefer full Python AssistantBrain + Tools + RAG + Sessions on :8000.
  // Retry briefly on cold startup so the very first message still gets tools.
  let apiReady = false;
  for (let attempt = 0; attempt < 7; attempt += 1) {
    apiReady = await httpCheck(`http://127.0.0.1:${API_PORT}/health`, 500);
    if (apiReady) break;
    await new Promise((r) => setTimeout(r, 400));
  }
  if (apiReady) {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    const promptText = lastUser?.content || "";
    if (!promptText.trim()) {
      emit({ type: "error", code: "EMPTY_PROMPT", message: "Empty prompt." });
      return;
    }

    const body = JSON.stringify({ prompt: promptText });
    const req = http.request(
      {
        host: OLLAMA_HOST,
        port: API_PORT,
        path: "/api/chat/stream",
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(body),
        },
        timeout: 180000,
      },
      (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          activeRequests.delete(requestId);
          emit({
            type: "error",
            code: "BACKEND_HTTP_ERROR",
            message: `EZAN backend returned status ${res.statusCode}.`,
          });
          return;
        }

        let buffer = "";
        res.on("data", (chunk) => {
          buffer += chunk.toString("utf8");
          const lines = buffer.split("\n");
          buffer = lines.pop() || "";

          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed) continue;
            try {
              const evt = JSON.parse(trimmed);
              emit(evt);
              if (evt.type === "done" || evt.type === "error") {
                activeRequests.delete(requestId);
              }
            } catch {
              // ignore partial line
            }
          }
        });

        res.on("end", () => {
          if (activeRequests.has(requestId)) {
            activeRequests.delete(requestId);
            emit({ type: "done" });
          }
        });
      }
    );

    const entry = { req, cancelled: false };
    activeRequests.set(requestId, entry);

    req.on("timeout", () => {
      activeRequests.delete(requestId);
      req.destroy();
      emit({ type: "error", code: "TIMEOUT", message: "EZAN backend request timed out." });
    });

    req.on("error", (err) => {
      activeRequests.delete(requestId);
      if (entry.cancelled) {
        emit({ type: "cancelled" });
        return;
      }
      emit({
        type: "error",
        code: "BACKEND_ERROR",
        message: err?.message || "Failed to reach EZAN backend.",
      });
    });

    req.write(body);
    req.end();
    return;
  }

  const tags = await fetchAvailableModels();
  if (!tags.ok) {
    emit({
      type: "error",
      code: "BACKEND_DISCONNECTED",
      message: "Ollama AI backend is disconnected (127.0.0.1:11434 unreachable). Start Ollama to enable live AI responses.",
    });
    return;
  }

  if (tags.models.length === 0) {
    emit({
      type: "error",
      code: "MODEL_UNAVAILABLE",
      message: "Ollama is running, but no models are installed.",
    });
    return;
  }

  const selectedModel =
    (model && tags.models.includes(model) && model) ||
    PREFERRED_MODELS.find((m) => tags.models.includes(m)) ||
    tags.models[0];

  emit({ type: "status", status: "PROCESSING_REQUEST", model: selectedModel });

  const isThinkingModel = /qwen3|deepseek-r1/i.test(selectedModel || "");
  const body = JSON.stringify({
    model: selectedModel,
    stream: true,
    ...(isThinkingModel ? { think: false } : {}),
    options: { num_ctx: 12288, temperature: 0.3 },
    messages: [
      {
        role: "system",
        content:
          "You are EZAN, Biruk's concise, intelligent AI assistant running on Arch Linux. Address Biruk respectfully as 'sir' or 'Biruk'. Always respond in English only.\n" +
          `CURRENT LOCAL DATE & TIME: ${new Date().toLocaleString("en-US", { weekday: "long", year: "numeric", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" })}\n` +
          "Always use this exact date/time when asked about today, the day, date, or time — never output placeholders like [current date].\n" +
          "USER-FACING OUTPUT ONLY:\n" +
          "- A tool or backend payload is NOT a final answer. Never expose raw JSON, XML, API bodies, tool arguments, execution metadata, or backend logs unless explicitly requested.\n" +
          "- Always interpret results into a clean, natural, human-readable response.\n" +
          "- Use clean formatting: short paragraphs, clear headings, bullet/numbered lists, tables, and bold emphasis where appropriate.\n" +
          "- Put all code, commands, or configs in properly labeled code blocks separate from explanations.\n" +
          "- Adapt your tone and detail level (concise, technical, conversational, or detailed) to the request.\n" +
          "- 3D AVATAR INTERACTION (OPTIONAL): You may optionally begin your reply with `[[emotion:LEVEL, gesture:NAME]]` where `emotion` is `normal|happy|calm|curious|serious|alert` (default `normal`) and `gesture` is `none|Hello_Wave|Welcome_Gesture|Thumbs_Up|Pointing|Arm_Raise|Hand_Open_Close|Look_Around|Upper_Body_Turn` (default `none`). Keep `normal` and `none` unless an emotion/gesture genuinely fits.",
      },
      ...messages.map((m) => ({
        role: m.role === "user" ? "user" : "assistant",
        content: String(m.content || ""),
      })),
    ],
  });

  const req = http.request(
    {
      host: OLLAMA_HOST,
      port: OLLAMA_PORT,
      path: "/api/chat",
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Content-Length": Buffer.byteLength(body),
      },
      timeout: 45000,
    },
    (res) => {
      if (res.statusCode !== 200) {
        res.resume();
        activeRequests.delete(requestId);
        emit({
          type: "error",
          code: "HTTP_ERROR",
          message: `Ollama returned status ${res.statusCode}.`,
        });
        return;
      }

      emit({ type: "status", status: "GENERATING", model: selectedModel });
      let buffer = "";

      res.on("data", (chunk) => {
        buffer += chunk.toString("utf8");
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const evt = JSON.parse(trimmed);
            if (evt.error) {
              emit({ type: "error", code: "MODEL_ERROR", message: evt.error });
              return;
            }
            const delta = evt.message?.content || "";
            if (delta) {
              emit({ type: "chunk", content: delta, model: selectedModel });
            }
            if (evt.done) {
              activeRequests.delete(requestId);
              emit({ type: "done", model: selectedModel });
            }
          } catch {
            // ignore partial JSON line
          }
        }
      });

      res.on("end", () => {
        if (activeRequests.has(requestId)) {
          activeRequests.delete(requestId);
          emit({ type: "done", model: selectedModel });
        }
      });
    }
  );

  const entry = { req, cancelled: false };
  activeRequests.set(requestId, entry);

  req.on("timeout", () => {
    activeRequests.delete(requestId);
    req.destroy();
    emit({
      type: "error",
      code: "TIMEOUT",
      message: "AI request timed out after 45 seconds.",
    });
  });

  req.on("error", (err) => {
    activeRequests.delete(requestId);
    if (entry.cancelled) {
      emit({ type: "cancelled" });
      return;
    }
    emit({
      type: "error",
      code: "REQUEST_FAILED",
      message: err?.message || "Failed to communicate with Ollama.",
    });
  });

  req.write(body);
  req.end();
}

function cancelAiChatStream(requestId) {
  const entry = activeRequests.get(requestId);
  if (!entry) return false;
  entry.cancelled = true;
  activeRequests.delete(requestId);
  entry.req.destroy();
  return true;
}

module.exports = { startAiChatStream, cancelAiChatStream };
