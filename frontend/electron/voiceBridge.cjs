const path = require("path");
const fs = require("fs");
const { spawn } = require("child_process");

const PROJECT_ROOT = path.resolve(__dirname, "..", "..");
const VENV_PYTHON = path.join(PROJECT_ROOT, "venv", "bin", "python");
const WORKER_SCRIPT = path.join(__dirname, "voice_worker.py");

let worker = null;
let stdoutBuf = "";
let nextId = 1;
const pending = new Map();

function ensureWorker() {
  if (worker && !worker.killed) return worker;

  if (!fs.existsSync(VENV_PYTHON) || !fs.existsSync(WORKER_SCRIPT)) {
    return null;
  }

  worker = spawn(VENV_PYTHON, ["-u", WORKER_SCRIPT], {
    cwd: PROJECT_ROOT,
    stdio: ["pipe", "pipe", "pipe"],
  });

  worker.stdout.on("data", (chunk) => {
    stdoutBuf += chunk.toString("utf8");
    const lines = stdoutBuf.split("\n");
    stdoutBuf = lines.pop() || "";

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const msg = JSON.parse(trimmed);
        const entry = pending.get(msg.id);
        if (entry) {
          clearTimeout(entry.timer);
          pending.delete(msg.id);
          entry.resolve(msg);
        }
      } catch {
        // ignore non-JSON output
      }
    }
  });

  worker.on("exit", () => {
    for (const [, entry] of pending.entries()) {
      clearTimeout(entry.timer);
      entry.resolve({ ok: false, error: "Voice worker exited unexpectedly" });
    }
    pending.clear();
    worker = null;
  });

  return worker;
}

function sendVoiceRequest(action, payload = {}, timeoutMs = 45000) {
  return new Promise((resolve) => {
    const proc = ensureWorker();
    if (!proc) {
      resolve({ ok: false, error: "Python voice environment unavailable" });
      return;
    }

    const id = nextId++;
    const timer = setTimeout(() => {
      pending.delete(id);
      resolve({ ok: false, error: `Voice ${action} timed out` });
    }, timeoutMs);

    pending.set(id, { resolve, timer });
    proc.stdin.write(JSON.stringify({ id, action, ...payload }) + "\n");
  });
}

function disposeVoiceWorker() {
  if (worker && !worker.killed) {
    worker.kill();
    worker = null;
  }
}

module.exports = { sendVoiceRequest, disposeVoiceWorker };
