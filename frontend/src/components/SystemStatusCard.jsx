import React, { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { PANEL_ENTER_RIGHT, HUD_TRANSITIONS } from "../motion/hudMotion";
import {
  Activity,
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Cpu,
  HardDrive,
  MemoryStick,
  Network,
  Sparkles,
  Server,
} from "lucide-react";

import PanelHeader, { StatusBadge } from "./ui/PanelHeader";

const HEALTH_TONE = {
  ONLINE: "emerald",
  CONNECTING: "cyan",
  DEGRADED: "amber",
  OFFLINE: "muted",
  ERROR: "rose",
};

function formatRate(kbs) {
  if (typeof kbs !== "number" || !Number.isFinite(kbs)) return "N/A";
  if (kbs >= 1024) return `${(kbs / 1024).toFixed(2)} MB/s`;
  return `${kbs.toFixed(1)} KB/s`;
}

function CircularGauge({ value, label, size = 48 }) {
  const pct = typeof value === "number" ? Math.min(100, Math.max(0, value)) : 0;
  const r = 18;
  const circ = 2 * Math.PI * r;
  const offset = circ * (1 - pct / 100);
  const strokeColor =
    pct >= 85 ? "#f59e0b" : pct >= 65 ? "#168bff" : "#00e5ff";

  return (
    <div className="relative flex items-center justify-center shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 44 44" className="w-full h-full -rotate-90">
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke="rgba(22, 139, 255, 0.18)"
          strokeWidth="3.5"
        />
        <circle
          cx="22"
          cy="22"
          r={r}
          fill="none"
          stroke={strokeColor}
          strokeWidth="3.5"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 450ms ease, stroke 300ms ease" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-mono-hud text-[10px] font-semibold text-[#E5F7FF] leading-none">
          {typeof value === "number" ? `${pct}%` : "N/A"}
        </span>
        {label && (
          <span className="text-[7px] font-mono-hud text-[#607B8D] mt-0.5">
            {label}
          </span>
        )}
      </div>
    </div>
  );
}

function Sparkline({ data = [], color = "#00e5ff", maxOverride = null }) {
  const w = 120;
  const h = 24;
  if (!data || data.length < 2) {
    return (
      <div className="h-6 w-full flex items-center justify-end text-[9px] font-mono-hud text-[#607B8D]">
        COLLECTING...
      </div>
    );
  }
  const maxVal = maxOverride || Math.max(10, ...data);
  const pts = data
    .map((v, i) => {
      const x = (i / (data.length - 1)) * w;
      const y = h - 2 - (Math.min(maxVal, Math.max(0, v)) / maxVal) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-6 overflow-visible">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="1.4"
        strokeLinejoin="round"
        strokeLinecap="round"
        points={pts}
      />
    </svg>
  );
}

function UsageBar({ percent }) {
  const pct = typeof percent === "number" ? Math.min(100, Math.max(0, percent)) : 0;
  const barColor =
    pct >= 90
      ? "from-rose-600 via-rose-400 to-amber-300"
      : pct >= 75
      ? "from-amber-600 via-amber-400 to-yellow-300"
      : "from-[#075078] via-[#168BFF] to-[#00E5FF]";

  return (
    <div className="h-2 rounded-sm hud-surface-inset overflow-hidden p-[1px]">
      <div
        className={`h-full rounded-xs bg-gradient-to-r ${barColor} transition-all duration-500`}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

function statusDotClass(status) {
  if (status === "ONLINE" || status === "READY") return "bg-emerald-400";
  if (status === "CONNECTING" || status === "DEGRADED") return "bg-amber-400";
  return "bg-rose-400/80";
}

export default function SystemStatusCard({
  telemetry,
  connectionState = "CONNECTING",
  history = { cpu: [], ram: [], net: [] },
  alerts = [],
  coreState = "IDLE",
}) {
  const [servicesExpanded, setServicesExpanded] = useState(false);
  const healthTone = HEALTH_TONE[connectionState] || "muted";

  const cpu = telemetry?.cpu;
  const mem = telemetry?.memory;
  const disk = telemetry?.storage;
  const gpu = telemetry?.gpu;
  const net = telemetry?.network;
  const ai = telemetry?.ai;
  const services = telemetry?.services || [];
  const healthyServices = services.filter(
    (s) => s.status === "ONLINE" || s.status === "READY"
  ).length;

  const aiDisplayState = !ai
    ? "OFFLINE"
    : !ai.connected
    ? "DISCONNECTED"
    : coreState === "THINKING"
    ? "THINKING"
    : coreState === "SPEAKING" || coreState === "PROCESSING"
    ? "GENERATING"
    : ai.status || "READY";

  return (
    <motion.section
      aria-label="System Telemetry and Diagnostics"
      {...PANEL_ENTER_RIGHT}
      className="hud-panel p-3.5 flex-1 flex flex-col min-h-0 gap-2.5"
    >
      {/* 4.3 System Status Header */}
      <PanelHeader
        icon={Activity}
        eyebrow="EZAN // TELEMETRY"
        title="System Status"
        rightContent={<StatusBadge label={connectionState} tone={healthTone} />}
      />

      {/* Scrollable Telemetry Body */}
      <div className="flex-1 overflow-y-auto hud-scroll flex flex-col gap-2.5 pr-1">
        {/* 4.4 CPU Monitoring */}
        <div className="hud-surface-inset rounded-md p-2 flex items-center gap-2.5">
          <CircularGauge value={cpu?.util} label="CPU" />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-1">
              <span className="font-tech text-[11px] font-semibold tracking-wider text-[#E5F7FF] flex items-center gap-1 truncate">
                <Cpu className="w-3 h-3 text-[#00E5FF] shrink-0" />
                {cpu?.cores ? `${cpu.cores} CORES` : "CPU N/A"}
              </span>
              <span className="font-mono-hud text-[10px] text-[#91A9B8] shrink-0">
                {typeof cpu?.temp === "number" ? `${cpu.temp}°C` : "TEMP N/A"}
              </span>
            </div>
            <div className="text-[9px] font-mono-hud text-[#607B8D] truncate mb-0.5">
              {cpu?.model || "N/A"}
            </div>
            <Sparkline data={history.cpu} color="#00e5ff" maxOverride={100} />
          </div>
        </div>

        {/* 4.5 RAM & 4.6 Storage Monitoring */}
        <div className="hud-surface-inset rounded-md p-2 flex flex-col gap-2">
          <div>
            <div className="flex items-center justify-between text-[10px] mb-1">
              <span className="font-tech font-semibold tracking-wider text-[#91A9B8] flex items-center gap-1">
                <MemoryStick className="w-3 h-3 text-[#00AFCB]" />
                RAM
              </span>
              <span className="font-mono-hud text-[#E5F7FF]">
                {mem
                  ? `${mem.usedGB}/${mem.totalGB} GB (${mem.percent}%)`
                  : "N/A"}
              </span>
            </div>
            <UsageBar percent={mem?.percent} />
          </div>

          <div>
            <div className="flex items-center justify-between text-[10px] mb-1">
              <span className="font-tech font-semibold tracking-wider text-[#91A9B8] flex items-center gap-1">
                <HardDrive className="w-3 h-3 text-[#00AFCB]" />
                STORAGE (/)
              </span>
              <span className="font-mono-hud text-[#E5F7FF]">
                {disk
                  ? `${disk.usedGB}/${disk.totalGB} GB (${disk.percent}%)`
                  : "N/A"}
              </span>
            </div>
            <UsageBar percent={disk?.percent} />
          </div>
        </div>

        {/* 4.7 GPU Monitoring */}
        <div className="hud-surface-inset rounded-md p-2 flex flex-col gap-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-tech text-[11px] font-semibold tracking-wider text-[#E5F7FF] truncate">
              {gpu?.available ? gpu.name : "GPU: N/A"}
            </span>
            <span className="font-mono-hud text-[10px] text-[#00E5FF] shrink-0">
              {typeof gpu?.util === "number" ? `${gpu.util}%` : "N/A"}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono-hud text-[#91A9B8]">
            <span>
              VRAM:{" "}
              {typeof gpu?.vramUsedMB === "number" && typeof gpu?.vramTotalMB === "number"
                ? `${gpu.vramUsedMB}/${gpu.vramTotalMB} MB`
                : "N/A"}
            </span>
            <span>{typeof gpu?.temp === "number" ? `${gpu.temp}°C` : "TEMP N/A"}</span>
          </div>
          {gpu?.available && typeof gpu?.vramTotalMB === "number" && gpu.vramTotalMB > 0 && (
            <UsageBar percent={Math.round((gpu.vramUsedMB / gpu.vramTotalMB) * 100)} />
          )}
        </div>

        {/* 4.8 Network Monitoring */}
        <div className="hud-surface-inset rounded-md p-2 flex flex-col gap-1">
          <div className="flex items-center justify-between text-[10px]">
            <span className="font-tech font-semibold tracking-wider text-[#91A9B8] flex items-center gap-1">
              <Network className="w-3 h-3 text-[#00AFCB]" />
              NET · {net?.iface || "N/A"}
            </span>
            <span
              className={`font-mono-hud ${
                net?.connected ? "text-emerald-300" : "text-rose-300"
              }`}
            >
              {net ? (net.connected ? "CONNECTED" : "DISCONNECTED") : "N/A"}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono-hud text-[#E5F7FF]">
            <span>↓ {formatRate(net?.downKBs)}</span>
            <span>↑ {formatRate(net?.upKBs)}</span>
          </div>
          <Sparkline data={history.net} color="#168bff" />
        </div>

        {/* 4.9 AI Model Status */}
        <div className="hud-surface-inset rounded-md p-2 flex flex-col gap-1">
          <div className="flex items-center justify-between text-[10px]">
            <span className="font-tech font-semibold tracking-wider text-[#91A9B8] flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-[#00E5FF]" />
              AI INFERENCE
            </span>
            <span
              className={`font-mono-hud ${
                ai?.connected ? "text-[#00E5FF]" : "text-amber-300"
              }`}
            >
              {aiDisplayState}
            </span>
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono-hud">
            <span className="text-[#E5F7FF] truncate">
              Model: {ai?.activeModel || "N/A"}
            </span>
            <span className="text-[#607B8D] shrink-0 ml-2">
              {ai?.connected ? `${ai.availableCount} avail` : "offline"}
            </span>
          </div>
        </div>

        {/* 4.10 EZAN Services (Expandable secondary detail) */}
        {services.length > 0 && (
          <div className="hud-surface-inset rounded-md p-2">
            <button
              type="button"
              onClick={() => setServicesExpanded((v) => !v)}
              aria-expanded={servicesExpanded}
              className="hud-focus w-full flex items-center justify-between text-[10px] font-tech font-semibold tracking-wider text-[#91A9B8] hover:text-[#E5F7FF] transition cursor-pointer rounded"
            >
              <span className="flex items-center gap-1">
                <Server className="w-3 h-3 text-[#00AFCB]" />
                SERVICES
              </span>
              <span className="flex items-center gap-1.5 font-mono-hud text-[9px] text-[#00E5FF]">
                <span>{healthyServices}/{services.length} READY</span>
                {servicesExpanded ? (
                  <ChevronDown className="w-3 h-3" />
                ) : (
                  <ChevronRight className="w-3 h-3" />
                )}
              </span>
            </button>
            <AnimatePresence initial={false}>
              {servicesExpanded && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={HUD_TRANSITIONS.expand}
                  className="overflow-hidden"
                >
                  <div className="grid grid-cols-2 gap-1 mt-1.5">
                    {services.map((svc) => (
                      <div
                        key={svc.id}
                        className="flex items-center justify-between px-1.5 py-0.5 rounded bg-[#030811]/70 border border-[#00E5FF]/10 text-[9px] font-mono-hud"
                        title={`${svc.label}: ${svc.status}`}
                      >
                        <span className="text-[#91A9B8] truncate">{svc.label}</span>
                        <span className="flex items-center gap-1 shrink-0 ml-1 text-[#E5F7FF]">
                          <span className={`w-1.5 h-1.5 rounded-full ${statusDotClass(svc.status)}`} />
                        </span>
                      </div>
                    ))}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        )}

        {/* 4.12 System Alerts */}
        {alerts.length > 0 && (
          <div className="rounded-md border border-amber-400/35 bg-amber-500/10 p-2 flex flex-col gap-1">
            {alerts.map((al) => (
              <div
                key={al.id}
                className={`flex items-center gap-1.5 text-[10px] font-mono-hud ${
                  al.level === "error" ? "text-rose-300" : "text-amber-200"
                }`}
              >
                <AlertTriangle className="w-3 h-3 shrink-0" />
                <span className="truncate">{al.message}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </motion.section>
  );
}
