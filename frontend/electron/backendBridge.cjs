const path = require("path");
const fs = require("fs");
const http = require("http");
const { spawn } = require("child_process");

const PROJECT_ROOT = path.resolve(__dirname, "..", "..");
const VENV_PYTHON = path.join(PROJECT_ROOT, "venv", "bin", "python");

let ollamaProc = null;
let apiProc = null;

function httpCheck(url, timeoutMs = 800) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

function httpJson(method, urlPath, bodyObj = null, timeoutMs = 5000) {
  return new Promise((resolve) => {
    const body = bodyObj ? JSON.stringify(bodyObj) : null;
    const req = http.request(
      {
        host: "127.0.0.1",
        port: 8000,
        path: urlPath,
        method,
        headers: body
          ? { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) }
          : undefined,
        timeout: timeoutMs,
      },
      (res) => {
        let raw = "";
        res.on("data", (c) => {
          raw += c;
        });
        res.on("end", () => {
          try {
            resolve(JSON.parse(raw));
          } catch {
            resolve({ ok: false, error: "Invalid JSON from backend" });
          }
        });
      }
    );
    req.on("error", (err) => resolve({ ok: false, error: err?.message || "Backend offline" }));
    req.on("timeout", () => {
      req.destroy();
      resolve({ ok: false, error: "Backend request timed out" });
    });
    if (body) req.write(body);
    req.end();
  });
}

async function ensureBackendServices() {
  // 1. Ensure Ollama daemon is running if installed
  const ollamaUp = await httpCheck("http://127.0.0.1:11434/api/tags");
  if (!ollamaUp && !ollamaProc) {
    try {
      ollamaProc = spawn("ollama", ["serve"], {
        stdio: "ignore",
        detached: false,
      });
      ollamaProc.on("exit", () => {
        ollamaProc = null;
      });
    } catch {
      ollamaProc = null;
    }
  }

  // 2. Ensure Python FastAPI backend (core.api_server) is running
  const apiUp = await httpCheck("http://127.0.0.1:8000/health");
  if (!apiUp && !apiProc && fs.existsSync(VENV_PYTHON)) {
    apiProc = spawn(VENV_PYTHON, ["-m", "core.api_server"], {
      cwd: PROJECT_ROOT,
      stdio: "ignore",
      detached: false,
    });
    apiProc.on("exit", () => {
      apiProc = null;
    });
  }
}

function disposeBackendServices() {
  if (apiProc && !apiProc.killed) {
    apiProc.kill();
    apiProc = null;
  }
  if (ollamaProc && !ollamaProc.killed) {
    ollamaProc.kill();
    ollamaProc = null;
  }
}

module.exports = {
  ensureBackendServices,
  disposeBackendServices,
  httpJson,
  httpCheck,
};
