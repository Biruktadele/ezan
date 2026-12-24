const os = require("os");
const fs = require("fs");
const path = require("path");
const http = require("http");
const { execFile } = require("child_process");

const PROJECT_ROOT = path.resolve(__dirname, "..", "..");
const SESSION_DB_PATH = path.join(PROJECT_ROOT, "data", "sessions", "jarvis_sessions.db");
const CHROMA_DB_PATH = path.join(PROJECT_ROOT, "data", "chromadb", "chroma.sqlite3");
const VOICE_MODEL_PATH = path.join(PROJECT_ROOT, "voices", "en_GB-alan-medium.onnx");

let prevCpuTimes = null;
let prevNetStats = null;

function readCpuUsage() {
  try {
    const raw = fs.readFileSync("/proc/stat", "utf8");
    const line = raw.split("\n").find((l) => l.startsWith("cpu "));
    if (!line) return null;
    const parts = line.trim().split(/\s+/).slice(1).map(Number);
    const idle = (parts[3] || 0) + (parts[4] || 0);
    const total = parts.reduce((acc, v) => acc + (Number.isFinite(v) ? v : 0), 0);

    let pct = null;
    if (prevCpuTimes && total > prevCpuTimes.total) {
      const dTotal = total - prevCpuTimes.total;
      const dIdle = idle - prevCpuTimes.idle;
      pct = Math.round(((dTotal - dIdle) / dTotal) * 100);
    }
    prevCpuTimes = { total, idle };
    return pct;
  } catch {
    return null;
  }
}

function readCpuTemp() {
  try {
    const base = "/sys/class/thermal";
    if (!fs.existsSync(base)) return null;
    const zones = fs.readdirSync(base).filter((d) => d.startsWith("thermal_zone"));
    let fallbackTemp = null;
    for (const z of zones) {
      const typePath = path.join(base, z, "type");
      const tempPath = path.join(base, z, "temp");
      if (!fs.existsSync(tempPath)) continue;
      const type = fs.existsSync(typePath) ? fs.readFileSync(typePath, "utf8").trim().toLowerCase() : "";
      const milli = Number(fs.readFileSync(tempPath, "utf8").trim());
      if (!Number.isFinite(milli) || milli <= 0) continue;
      const c = Math.round(milli / 1000);
      if (type.includes("x86_pkg") || type.includes("k10temp") || type.includes("coretemp") || type.includes("cpu")) {
        return c;
      }
      if (fallbackTemp === null) fallbackTemp = c;
    }
    return fallbackTemp;
  } catch {
    return null;
  }
}

function readMemory() {
  const totalBytes = os.totalmem();
  let availBytes = os.freemem();
  try {
    const meminfo = fs.readFileSync("/proc/meminfo", "utf8");
    const match = meminfo.match(/^MemAvailable:\s+(\d+)\s+kB/m);
    if (match) {
      availBytes = Number(match[1]) * 1024;
    }
  } catch {
    // fallback to os.freemem()
  }
  const usedBytes = Math.max(0, totalBytes - availBytes);
  const toGB = (b) => Number((b / 1024 ** 3).toFixed(1));
  return {
    totalGB: toGB(totalBytes),
    usedGB: toGB(usedBytes),
    availGB: toGB(availBytes),
    percent: totalBytes > 0 ? Math.round((usedBytes / totalBytes) * 100) : 0,
  };
}

function readStorage() {
  try {
    const st = fs.statfsSync("/");
    const totalBytes = st.blocks * st.bsize;
    const availBytes = st.bavail * st.bsize;
    const freeBytes = st.bfree * st.bsize;
    const usedBytes = Math.max(0, totalBytes - freeBytes);
    const toGB = (b) => Number((b / 1024 ** 3).toFixed(1));
    return {
      mount: "/",
      totalGB: toGB(totalBytes),
      usedGB: toGB(usedBytes),
      availGB: toGB(availBytes),
      percent: totalBytes > 0 ? Math.round((usedBytes / totalBytes) * 100) : 0,
    };
  } catch {
    return null;
  }
}

function readNetwork() {
  const ifaces = os.networkInterfaces();
  let activeIface = null;
  for (const [name, addrs] of Object.entries(ifaces)) {
    if (name === "lo") continue;
    const hasIp = (addrs || []).some((a) => !a.internal && (a.family === "IPv4" || a.family === "IPv6"));
    if (hasIp) {
      activeIface = name;
      break;
    }
  }

  let rxBytes = 0;
  let txBytes = 0;
  try {
    const raw = fs.readFileSync("/proc/net/dev", "utf8");
    const lines = raw.split("\n").slice(2);
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed || !trimmed.includes(":")) continue;
      const [iface, rest] = trimmed.split(":");
      const ifName = iface.trim();
      if (ifName === "lo") continue;
      if (activeIface && ifName !== activeIface) continue;
      const nums = rest.trim().split(/\s+/).map(Number);
      rxBytes += nums[0] || 0;
      txBytes += nums[8] || 0;
    }
  } catch {
    // ignore
  }

  const now = Date.now();
  let downKBs = 0;
  let upKBs = 0;
  if (prevNetStats && now > prevNetStats.ts && activeIface) {
    const dtSec = (now - prevNetStats.ts) / 1000;
    downKBs = Math.max(0, Number((((rxBytes - prevNetStats.rxBytes) / 1024) / dtSec).toFixed(1)));
    upKBs = Math.max(0, Number((((txBytes - prevNetStats.txBytes) / 1024) / dtSec).toFixed(1)));
  }
  prevNetStats = { ts: now, rxBytes, txBytes };

  return {
    connected: Boolean(activeIface),
    iface: activeIface || "N/A",
    downKBs,
    upKBs,
  };
}

function readGpu() {
  return new Promise((resolve) => {
    execFile(
      "nvidia-smi",
      [
        "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
      ],
      { timeout: 1200 },
      (err, stdout) => {
        if (err || !stdout) {
          resolve({
            available: false,
            name: "N/A",
            util: null,
            temp: null,
            vramUsedMB: null,
            vramTotalMB: null,
          });
          return;
        }
        const first = stdout.trim().split("\n")[0] || "";
        const cols = first.split(",").map((s) => s.trim());
        const util = Number(cols[1]);
        const temp = Number(cols[2]);
        const vramUsed = Number(cols[3]);
        const vramTotal = Number(cols[4]);
        resolve({
          available: true,
          name: cols[0] || "NVIDIA GPU",
          util: Number.isFinite(util) ? util : null,
          temp: Number.isFinite(temp) ? temp : null,
          vramUsedMB: Number.isFinite(vramUsed) ? vramUsed : null,
          vramTotalMB: Number.isFinite(vramTotal) ? vramTotal : null,
        });
      }
    );
  });
}

function httpGetJson(url, timeoutMs = 900) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      if (res.statusCode !== 200) {
        res.resume();
        resolve(null);
        return;
      }
      let data = "";
      res.on("data", (chunk) => {
        data += chunk;
      });
      res.on("end", () => {
        try {
          resolve(JSON.parse(data));
        } catch {
          resolve(null);
        }
      });
    });
    req.on("error", () => resolve(null));
    req.on("timeout", () => {
      req.destroy();
      resolve(null);
    });
  });
}

async function readOllamaStatus() {
  const [tags, ps] = await Promise.all([
    httpGetJson("http://127.0.0.1:11434/api/tags"),
    httpGetJson("http://127.0.0.1:11434/api/ps"),
  ]);

  if (!tags) {
    return {
      connected: false,
      status: "DISCONNECTED",
      activeModel: "N/A",
      availableCount: 0,
      loadedCount: 0,
    };
  }

  const models = Array.isArray(tags.models) ? tags.models : [];
  const running = ps && Array.isArray(ps.models) ? ps.models : [];
  const activeModel =
    (running[0] && running[0].name) ||
    (models[0] && models[0].name) ||
    "None";

  return {
    connected: true,
    status: running.length > 0 ? "READY" : "READY",
    activeModel,
    availableCount: models.length,
    loadedCount: running.length,
  };
}

async function getSystemTelemetry() {
  const cpus = os.cpus();
  const cpuModel = cpus[0]?.model?.replace(/\s+/g, " ").trim() || "Unknown CPU";
  const cpuUtil = readCpuUsage();
  const cpuTemp = readCpuTemp();
  const memory = readMemory();
  const storage = readStorage();
  const network = readNetwork();

  const [gpu, ai, apiHealth] = await Promise.all([
    readGpu(),
    readOllamaStatus(),
    httpGetJson("http://127.0.0.1:8000/health", 500),
  ]);

  const services = [
    { id: "ipc", label: "Electron IPC", status: "ONLINE" },
    { id: "ollama", label: "Ollama AI", status: ai.connected ? "ONLINE" : "DISCONNECTED" },
    { id: "api", label: "Backend API", status: apiHealth ? "ONLINE" : "OFFLINE" },
    { id: "db", label: "Session DB", status: fs.existsSync(SESSION_DB_PATH) ? "READY" : "UNAVAILABLE" },
    { id: "chroma", label: "ChromaDB RAG", status: fs.existsSync(CHROMA_DB_PATH) ? "READY" : "UNAVAILABLE" },
    { id: "voice", label: "Piper Voice", status: fs.existsSync(VOICE_MODEL_PATH) ? "READY" : "MISSING" },
    { id: "files", label: "File Access", status: fs.existsSync(PROJECT_ROOT) ? "ONLINE" : "ERROR" },
  ];

  // Overall system health derived strictly from real checks
  let systemHealth = "ONLINE";
  if (!ai.connected || !network.connected || !gpu.available) {
    systemHealth = "DEGRADED";
  }

  return {
    timestamp: Date.now(),
    systemHealth,
    cpu: {
      model: cpuModel,
      cores: cpus.length,
      util: cpuUtil,
      temp: cpuTemp,
    },
    memory,
    storage,
    gpu,
    network,
    ai,
    services,
  };
}

module.exports = { getSystemTelemetry };
