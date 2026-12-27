import React, { useEffect, useRef, useState } from "react";
import { Camera, Globe, Eye } from "lucide-react";

// Compact normalized continent polygons [x, y] (0..1) used to paint a crisp dotted world map
const CONTINENT_POLYS = [
  // North America
  [[0.07,0.18],[0.16,0.13],[0.27,0.15],[0.31,0.22],[0.26,0.31],[0.23,0.40],[0.26,0.47],[0.21,0.46],[0.15,0.36],[0.09,0.28]],
  // Greenland
  [[0.34,0.08],[0.42,0.07],[0.41,0.18],[0.35,0.19]],
  // South America
  [[0.25,0.51],[0.33,0.52],[0.38,0.61],[0.35,0.75],[0.31,0.88],[0.27,0.83],[0.26,0.68],[0.24,0.58]],
  // Europe
  [[0.46,0.18],[0.55,0.15],[0.61,0.21],[0.57,0.31],[0.49,0.33],[0.45,0.27]],
  // Africa
  [[0.46,0.37],[0.56,0.36],[0.62,0.45],[0.61,0.58],[0.56,0.76],[0.51,0.74],[0.48,0.56],[0.44,0.46]],
  // Asia
  [[0.58,0.17],[0.71,0.14],[0.86,0.20],[0.88,0.32],[0.80,0.44],[0.72,0.49],[0.66,0.45],[0.60,0.36],[0.57,0.27]],
  // Japan / East rim
  [[0.85,0.31],[0.88,0.34],[0.86,0.41],[0.84,0.37]],
  // SE Asia / Indonesia
  [[0.75,0.52],[0.84,0.54],[0.83,0.58],[0.76,0.56]],
  // Australia
  [[0.79,0.65],[0.89,0.64],[0.91,0.75],[0.83,0.79],[0.77,0.73]],
];

const HUBS = [
  { name: "ADDIS", x: 0.59, y: 0.50, primary: true },
  { name: "NYC", x: 0.25, y: 0.30 },
  { name: "LON", x: 0.49, y: 0.24 },
  { name: "DXB", x: 0.64, y: 0.40 },
  { name: "SIN", x: 0.77, y: 0.52 },
  { name: "TYO", x: 0.85, y: 0.34 },
  { name: "SYD", x: 0.87, y: 0.73 },
];

function pointInPoly(px, py, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0], yi = poly[i][1];
    const xj = poly[j][0], yj = poly[j][1];
    const intersect = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-9) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function buildDotGrid(cols = 64, rows = 32) {
  const dots = [];
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const nx = (c + 0.5) / cols;
      const ny = (r + 0.5) / rows;
      for (const poly of CONTINENT_POLYS) {
        if (pointInPoly(nx, ny, poly)) {
          dots.push({ x: nx, y: ny, seed: (r * 31 + c * 17) % 100 });
          break;
        }
      }
    }
  }
  return dots;
}

const WORLD_DOTS = buildDotGrid(62, 30);

function quadPoint(p0, p1, p2, u) {
  const m = 1 - u;
  return {
    x: m * m * p0.x + 2 * m * u * p1.x + u * u * p2.x,
    y: m * m * p0.y + 2 * m * u * p1.y + u * u * p2.y,
  };
}

export default function WorldAccessCard() {
  const [mode, setMode] = useState("GLOBAL"); // GLOBAL | VISION | SNAP
  const [camFrame, setCamFrame] = useState(null);
  const [camDetections, setCamDetections] = useState([]);
  const [camError, setCamError] = useState(null);
  const [snapBusy, setSnapBusy] = useState(false);
  const containerRef = useRef(null);
  const canvasRef = useRef(null);

  const captureSnapshot = async () => {
    setMode("SNAP");
    setSnapBusy(true);
    setCamError(null);
    try {
      const res = await fetch("http://127.0.0.1:8000/api/vision/snapshot");
      const data = await res.json();
      if (data.ok && data.imageBase64) {
        setCamFrame(`data:image/jpeg;base64,${data.imageBase64}`);
        setCamDetections(Array.isArray(data.detections) ? data.detections : []);
      } else {
        setCamError(data.error || "Snapshot failed");
      }
    } catch {
      setCamError("Snapshot unavailable (backend offline)");
    } finally {
      setSnapBusy(false);
    }
  };

  useEffect(() => {
    if (mode !== "VISION") {
      if (mode === "GLOBAL") {
        setCamFrame(null);
        setCamDetections([]);
        setCamError(null);
      }
      return undefined;
    }

    let ws = null;
    let closed = false;
    try {
      ws = new WebSocket("ws://127.0.0.1:8000/ws/vision");
      ws.onmessage = (evt) => {
        if (closed) return;
        try {
          const data = JSON.parse(evt.data);
          if (data.ok && data.imageBase64) {
            setCamFrame(`data:image/jpeg;base64,${data.imageBase64}`);
            setCamDetections(data.detections || []);
            setCamError(null);
          } else if (data.error) {
            setCamError(data.error);
          }
        } catch {
          // ignore malformed frame
        }
      };
      ws.onerror = () => {
        if (!closed) setCamError("Vision stream unavailable (backend offline)");
      };
    } catch {
      setCamError("Failed to connect to vision stream");
    }

    return () => {
      closed = true;
      if (ws && ws.readyState <= WebSocket.OPEN) {
        ws.close();
      }
    };
  }, [mode]);

  useEffect(() => {
    if (mode !== "GLOBAL") return undefined;
    const canvas = canvasRef.current;
    const wrap = containerRef.current;
    if (!canvas || !wrap) return undefined;
    const ctx = canvas.getContext("2d");
    let raf = 0;
    let t = 0;
    let cssW = wrap.clientWidth || 320;
    let cssH = wrap.clientHeight || 192;

    const resize = () => {
      cssW = wrap.clientWidth || 320;
      cssH = wrap.clientHeight || 192;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(cssW * dpr);
      canvas.height = Math.round(cssH * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);

    const primary = HUBS[0];
    const peers = HUBS.slice(1);

    const render = () => {
      t += 0.016;
      const w = cssW;
      const h = cssH;
      ctx.clearRect(0, 0, w, h);

      // Soft ambient radial backdrop centered on East Africa hub
      const bgGrad = ctx.createRadialGradient(
        primary.x * w, primary.y * h, 6,
        primary.x * w, primary.y * h, Math.max(w, h) * 0.72
      );
      bgGrad.addColorStop(0, "rgba(0, 229, 255, 0.14)");
      bgGrad.addColorStop(0.45, "rgba(6, 20, 38, 0.28)");
      bgGrad.addColorStop(1, "rgba(3, 8, 17, 0.0)");
      ctx.fillStyle = bgGrad;
      ctx.fillRect(0, 0, w, h);

      // Ultra-subtle dashed equator & prime parallels (no boxed grid borders)
      ctx.save();
      ctx.setLineDash([2, 6]);
      ctx.strokeStyle = "rgba(0, 229, 255, 0.08)";
      ctx.lineWidth = 1;
      for (const fy of [0.28, 0.5, 0.72]) {
        ctx.beginPath();
        ctx.moveTo(w * 0.04, h * fy);
        ctx.lineTo(w * 0.96, h * fy);
        ctx.stroke();
      }
      ctx.restore();

      // Sleek dotted continents
      for (const d of WORLD_DOTS) {
        const px = d.x * w;
        const py = d.y * h;
        const shimmer = 0.26 + 0.16 * Math.sin(t * 1.4 + d.seed * 0.18);
        const distHub = Math.hypot(d.x - primary.x, d.y - primary.y);
        const highlight = Math.max(0, 1 - distHub * 3.5);
        ctx.fillStyle = highlight > 0.25
          ? `rgba(0, 255, 180, ${0.28 + highlight * 0.36})`
          : `rgba(0, 220, 255, ${shimmer})`;
        ctx.beginPath();
        ctx.arc(px, py, highlight > 0.35 ? 1.55 : 1.25, 0, Math.PI * 2);
        ctx.fill();
      }

      // Soft expanding sonar ring from Addis Ababa hub
      const ringPhase = (t * 0.55) % 1;
      ctx.strokeStyle = `rgba(0, 255, 163, ${(1 - ringPhase) * 0.45})`;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(primary.x * w, primary.y * h, 6 + ringPhase * 42, 0, Math.PI * 2);
      ctx.stroke();

      // Curved data arcs + traveling light packets
      const p0 = { x: primary.x * w, y: primary.y * h };
      peers.forEach((hub, idx) => {
        const p2 = { x: hub.x * w, y: hub.y * h };
        const dist = Math.hypot(p2.x - p0.x, p2.y - p0.y);
        const p1 = {
          x: (p0.x + p2.x) * 0.5,
          y: Math.min(p0.y, p2.y) - Math.min(46, dist * 0.28),
        };

        const arcGrad = ctx.createLinearGradient(p0.x, p0.y, p2.x, p2.y);
        arcGrad.addColorStop(0, "rgba(0, 255, 163, 0.55)");
        arcGrad.addColorStop(1, "rgba(0, 229, 255, 0.22)");
        ctx.strokeStyle = arcGrad;
        ctx.lineWidth = 1.15;
        ctx.beginPath();
        ctx.moveTo(p0.x, p0.y);
        ctx.quadraticCurveTo(p1.x, p1.y, p2.x, p2.y);
        ctx.stroke();

        // Traveling signal packet
        const u = (t * (0.28 + (idx % 3) * 0.06) + idx * 0.19) % 1;
        const pt = quadPoint(p0, p1, p2, u);
        const packetGlow = ctx.createRadialGradient(pt.x, pt.y, 0.5, pt.x, pt.y, 6);
        packetGlow.addColorStop(0, "rgba(255, 255, 255, 0.95)");
        packetGlow.addColorStop(0.4, "rgba(0, 255, 195, 0.7)");
        packetGlow.addColorStop(1, "rgba(0, 229, 255, 0)");
        ctx.fillStyle = packetGlow;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 6, 0, Math.PI * 2);
        ctx.fill();

        // Remote hub node
        ctx.fillStyle = "#00e5ff";
        ctx.beginPath();
        ctx.arc(p2.x, p2.y, 2.2, 0, Math.PI * 2);
        ctx.fill();
      });

      // Primary Addis Ababa beacon
      const beaconGlow = ctx.createRadialGradient(p0.x, p0.y, 1, p0.x, p0.y, 12);
      beaconGlow.addColorStop(0, "rgba(0, 255, 163, 0.95)");
      beaconGlow.addColorStop(0.5, "rgba(0, 255, 163, 0.28)");
      beaconGlow.addColorStop(1, "rgba(0, 255, 163, 0)");
      ctx.fillStyle = beaconGlow;
      ctx.beginPath();
      ctx.arc(p0.x, p0.y, 12, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#eafff7";
      ctx.beginPath();
      ctx.arc(p0.x, p0.y, 2.8, 0, Math.PI * 2);
      ctx.fill();

      raf = requestAnimationFrame(render);
    };

    render();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, [mode]);

  return (
    <div className="relative hud-panel p-3.5 flex flex-col gap-2.5 border-0 h-full min-h-0">
      <div className="flex items-center justify-between">
        <span className="hud-section-label">
          Global Information Access
        </span>
        <div className="flex gap-1 bg-[#030811]/60 p-0.5 rounded-full">
          <button
            onClick={() => setMode("GLOBAL")}
            className={`px-2.5 py-0.5 text-[9px] font-mono-hud rounded-full transition cursor-pointer ${
              mode === "GLOBAL"
                ? "bg-[#00E5FF]/20 text-[#E5F7FF] shadow-[0_0_10px_rgba(0,229,255,0.28)]"
                : "text-[#8BA3B4] hover:text-[#E5F7FF]"
            }`}
          >
            <Globe className="inline w-2.5 h-2.5 mr-1" />
            NET
          </button>
          <button
            onClick={() => setMode("VISION")}
            className={`px-2.5 py-0.5 text-[9px] font-mono-hud rounded-full transition cursor-pointer ${
              mode === "VISION"
                ? "bg-emerald-500/25 text-emerald-100 shadow-[0_0_10px_rgba(16,185,129,0.3)]"
                : "text-[#8BA3B4] hover:text-emerald-200"
            }`}
          >
            <Eye className="inline w-2.5 h-2.5 mr-1" />
            CAM
          </button>
          <button
            onClick={captureSnapshot}
            title="Capture one-shot YOLOv8 snapshot"
            className={`px-2 py-0.5 text-[9px] font-mono-hud rounded-full transition cursor-pointer ${
              mode === "SNAP"
                ? "bg-cyan-500/25 text-cyan-100 shadow-[0_0_10px_rgba(0,229,255,0.3)]"
                : "text-[#8BA3B4] hover:text-cyan-200"
            }`}
          >
            <Camera className="inline w-2.5 h-2.5 mr-1" />
            {snapBusy ? "..." : "SNAP"}
          </button>
        </div>
      </div>

      {/* Borderless, sleek viewport that stretches with card resize */}
      <div
        ref={containerRef}
        className="relative flex-1 min-h-[168px] w-full rounded-lg overflow-hidden bg-gradient-to-b from-[#04101f]/75 via-[#030b16]/85 to-[#020710]/90"
      >
        {mode === "GLOBAL" ? (
          <>
            <canvas ref={canvasRef} className="w-full h-full block" />
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-[#020710]/85 to-transparent" />
            <div className="absolute bottom-2 left-2.5 flex items-center gap-1.5 text-[9.5px] font-mono-hud tracking-wide text-emerald-300/95">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(16,185,129,0.9)] animate-pulse" />
              <span>ADDIS · GLOBAL LINK · LIVE</span>
            </div>
            <div className="absolute bottom-2 right-2.5 text-[8.5px] font-mono-hud text-[#79DDF2]/80">
              {HUBS.length - 1} RELAYS
            </div>
          </>
        ) : camFrame ? (
          <>
            <img
              src={camFrame}
              alt="EZAN Optical Vision Feed"
              className="w-full h-full object-cover"
            />
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-[#020710]/85 to-transparent" />
            <div className="absolute bottom-2 left-2.5 right-2.5 flex items-center justify-between text-[9.5px] font-mono-hud">
              <span className="inline-flex items-center gap-1.5 text-emerald-300 truncate bg-[#020710]/60 backdrop-blur-sm px-2 py-0.5 rounded-full">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                {mode === "SNAP" ? "SNAPSHOT" : "YOLO LIVE"} {camDetections.length > 0 ? `· ${camDetections.map((d) => d.label).slice(0, 3).join(", ")}` : ""}
              </span>
            </div>
          </>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center text-center px-3">
            <div className="w-10 h-10 rounded-full bg-emerald-500/10 flex items-center justify-center mb-2 animate-pulse motion-reduce:animate-none">
              <Eye className="w-5 h-5 text-emerald-300" />
            </div>
            <span className="text-[10.5px] font-mono-hud text-emerald-300">
              {camError ? "VISION OFFLINE" : "CONNECTING OPTICAL FEED..."}
            </span>
            <span className="text-[9px] font-mono-hud text-[#91A9B8] truncate max-w-full mt-0.5">
              {camError || "YOLOv8 /dev/video0 stream"}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
