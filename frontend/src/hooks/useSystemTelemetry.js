import { useEffect, useRef, useState } from "react";

const HISTORY_LEN = 22;

function pushHistory(arr, val) {
  if (typeof val !== "number" || !Number.isFinite(val)) return arr;
  const next = [...arr, val];
  return next.length > HISTORY_LEN ? next.slice(next.length - HISTORY_LEN) : next;
}

function buildAlerts(data) {
  if (!data) return [];
  const alerts = [];
  if (typeof data.cpu?.util === "number" && data.cpu.util >= 85) {
    alerts.push({ id: "high-cpu", level: "warning", message: `High CPU usage (${data.cpu.util}%)` });
  }
  if (typeof data.memory?.percent === "number" && data.memory.percent >= 85) {
    alerts.push({ id: "high-ram", level: "warning", message: `High memory usage (${data.memory.percent}%)` });
  }
  if (typeof data.storage?.percent === "number" && data.storage.percent >= 90) {
    alerts.push({ id: "low-disk", level: "warning", message: `Low disk space (${data.storage.availGB} GB free)` });
  }
  if (data.gpu && !data.gpu.available) {
    alerts.push({ id: "gpu-unavail", level: "warning", message: "GPU telemetry unavailable" });
  }
  if (data.network && !data.network.connected) {
    alerts.push({ id: "net-down", level: "error", message: "Network disconnected" });
  }
  if (data.ai && !data.ai.connected) {
    alerts.push({ id: "ai-down", level: "warning", message: "AI backend (Ollama) disconnected" });
  }
  return alerts;
}

/**
 * Real-time system telemetry hook backed by Electron IPC (systemMonitor.cjs).
 * Never fabricates hardware metrics when running outside Electron.
 */
export function useSystemTelemetry(pollMs = 2500) {
  const [telemetry, setTelemetry] = useState(null);
  const [connectionState, setConnectionState] = useState(() =>
    typeof window !== "undefined" && window.jarvisDesktop?.getSystemTelemetry
      ? "CONNECTING"
      : "OFFLINE"
  );
  const [history, setHistory] = useState({ cpu: [], ram: [], net: [] });
  const [alerts, setAlerts] = useState([]);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    const bridge = typeof window !== "undefined" ? window.jarvisDesktop : null;

    if (!bridge || typeof bridge.getSystemTelemetry !== "function") {
      setConnectionState("OFFLINE");
      setAlerts([
        {
          id: "ipc-offline",
          level: "warning",
          message: "Desktop telemetry bridge unavailable (browser mode)",
        },
      ]);
      return () => {
        mountedRef.current = false;
      };
    }

    let inFlight = false;
    const fetchOnce = async () => {
      if (inFlight || !mountedRef.current) return;
      inFlight = true;
      try {
        const data = await bridge.getSystemTelemetry();
        if (!mountedRef.current || !data) return;
        setTelemetry(data);
        setConnectionState(data.systemHealth || "ONLINE");
        setAlerts(buildAlerts(data));
        setHistory((prev) => ({
          cpu: pushHistory(prev.cpu, data.cpu?.util),
          ram: pushHistory(prev.ram, data.memory?.percent),
          net: pushHistory(
            prev.net,
            data.network?.connected
              ? Number(((data.network.downKBs || 0) + (data.network.upKBs || 0)).toFixed(1))
              : 0
          ),
        }));
      } catch {
        if (!mountedRef.current) return;
        setConnectionState("ERROR");
        setAlerts([{ id: "ipc-err", level: "error", message: "Telemetry polling error" }]);
      } finally {
        inFlight = false;
      }
    };

    fetchOnce();
    const timerId = setInterval(fetchOnce, pollMs);

    return () => {
      mountedRef.current = false;
      clearInterval(timerId);
    };
  }, [pollMs]);

  return { telemetry, connectionState, history, alerts };
}
