import React, { useEffect, useRef } from "react";
import { AlertTriangle, Mic, MicOff, RotateCcw, Square, Volume2 } from "lucide-react";

const STATE_META = {
  IDLE: { label: "Standby", badge: "IDLE", color: "#00e5ff", badgeCls: "text-[#00E5FF] border-[#00E5FF]/35 bg-[#00E5FF]/10" },
  LISTENING: { label: "Listening...", badge: "LISTENING", color: "#10b981", badgeCls: "text-emerald-300 border-emerald-400/45 bg-emerald-500/15" },
  TRANSCRIBING: { label: "Transcribing...", badge: "TRANSCRIBING", color: "#168bff", badgeCls: "text-sky-300 border-sky-400/45 bg-sky-500/15" },
  THINKING: { label: "Thinking...", badge: "THINKING", color: "#f59e0b", badgeCls: "text-amber-300 border-amber-400/45 bg-amber-500/15" },
  SPEAKING: { label: "Speaking...", badge: "SPEAKING", color: "#00e5ff", badgeCls: "text-[#00E5FF] border-[#00E5FF]/50 bg-[#00E5FF]/15" },
  MUTED: { label: "Mic Muted", badge: "MUTED", color: "#607b8d", badgeCls: "text-[#91A9B8] border-slate-500/40 bg-slate-500/10" },
  ERROR: { label: "Voice Error", badge: "ERROR", color: "#ef4444", badgeCls: "text-rose-300 border-rose-400/45 bg-rose-500/15" },
};

export default function ListeningWaveCard({
  voiceState = "IDLE",
  coreState = "IDLE",
  analyserRef,
  recognizedText = "",
  voiceError = null,
  deviceInfo = {},
  muted = false,
  canReplay = false,
  onToggleMic,
  onToggleMute,
  onInterrupt,
  onReplay,
}) {
  const canvasRef = useRef(null);

  const effectiveState =
    voiceState === "IDLE" && (coreState === "THINKING" || coreState === "PROCESSING")
      ? "THINKING"
      : voiceState;
  const meta = STATE_META[effectiveState] || STATE_META.IDLE;
  const isAudioReactive = effectiveState === "LISTENING" || effectiveState === "SPEAKING";

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const mid = h * 0.5;

    const drawBaseline = () => {
      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = meta.color;
      ctx.globalAlpha = effectiveState === "MUTED" ? 0.18 : 0.32;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, mid);
      ctx.lineTo(w, mid);
      ctx.stroke();
      ctx.globalAlpha = 1;
    };

    if (!isAudioReactive) {
      drawBaseline();
      return undefined;
    }

    let raf = 0;
    const analyser = analyserRef?.current;
    const bins = analyser ? new Uint8Array(analyser.frequencyBinCount) : null;

    const render = () => {
      raf = requestAnimationFrame(render);
      ctx.clearRect(0, 0, w, h);

      ctx.strokeStyle = meta.color;
      ctx.globalAlpha = 0.25;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, mid);
      ctx.lineTo(w, mid);
      ctx.stroke();
      ctx.globalAlpha = 1;

      if (!analyser || !bins) return;
      analyser.getByteFrequencyData(bins);

      const barCount = 48;
      const step = w / barCount;
      const usableBins = Math.min(bins.length, barCount);

      for (let i = 0; i < barCount; i++) {
        const binIdx = Math.floor((i / barCount) * usableBins);
        const norm = bins[binIdx] / 255;
        const barH = Math.max(1.5, norm * (h * 0.44));

        ctx.fillStyle = meta.color;
        ctx.fillRect(
          i * step + 1,
          mid - barH,
          Math.max(1.5, step * 0.52),
          barH * 2
        );
      }
    };

    render();
    return () => {
      if (raf) cancelAnimationFrame(raf);
    };
  }, [analyserRef, effectiveState, isAudioReactive, meta.color]);

  return (
    <div className="hud-panel p-3.5 flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          {effectiveState === "SPEAKING" ? (
            <Volume2 className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          ) : muted ? (
            <MicOff className="w-3.5 h-3.5 text-[#607B8D] shrink-0" />
          ) : (
            <Mic className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          )}
          <span className="hud-section-label truncate">{meta.label}</span>
        </div>

        <span className={`text-[9px] font-mono-hud px-1.5 py-0.5 rounded border shrink-0 ${meta.badgeCls}`}>
          {meta.badge}
        </span>
      </div>

      {/* Real-time Audio Waveform Canvas */}
      <div className="h-14 w-full rounded hud-surface-inset overflow-hidden">
        <canvas ref={canvasRef} width={300} height={56} className="w-full h-full" />
      </div>

      {/* Mic Device & Controls Row */}
      <div className="flex items-center justify-between gap-1.5">
        <span
          className="hud-meta-label truncate flex-1"
          title={`Input: ${deviceInfo.inputLabel || "N/A"} | Perm: ${deviceInfo.permission || "unknown"}`}
        >
          {deviceInfo.hasInput ? deviceInfo.inputLabel : "No Mic Detected"}
        </span>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onToggleMic}
            disabled={muted}
            aria-label={effectiveState === "LISTENING" ? "Stop Listening" : "Start Listening"}
            title={effectiveState === "LISTENING" ? "Stop Listening" : "Start Listening"}
            className={`hud-btn px-2 py-0.5 text-[9px] font-mono-hud cursor-pointer ${
              effectiveState === "LISTENING" ? "is-active border-emerald-400/70 text-emerald-200" : ""
            }`}
          >
            {effectiveState === "LISTENING" ? "Stop" : "Listen"}
          </button>

          {effectiveState === "SPEAKING" && onInterrupt && (
            <button
              type="button"
              onClick={onInterrupt}
              aria-label="Interrupt AI Speech"
              title="Interrupt AI Speech"
              className="hud-btn px-1.5 py-0.5 text-[9px] font-mono-hud text-rose-200 border-rose-400/45 cursor-pointer"
            >
              <Square className="w-2.5 h-2.5 fill-current" />
            </button>
          )}

          {canReplay && effectiveState !== "SPEAKING" && onReplay && (
            <button
              type="button"
              onClick={onReplay}
              aria-label="Replay last AI audio"
              title="Replay last AI audio"
              className="hud-btn px-1.5 py-0.5 text-[9px] font-mono-hud cursor-pointer"
            >
              <RotateCcw className="w-2.5 h-2.5" />
            </button>
          )}

          <button
            type="button"
            onClick={onToggleMute}
            aria-label={muted ? "Unmute Microphone" : "Mute Microphone"}
            title={muted ? "Unmute Microphone" : "Mute Microphone"}
            className={`hud-btn px-1.5 py-0.5 text-[9px] font-mono-hud cursor-pointer ${
              muted ? "text-rose-300 border-rose-400/40" : ""
            }`}
          >
            {muted ? <MicOff className="w-2.5 h-2.5" /> : <Mic className="w-2.5 h-2.5" />}
          </button>
        </div>
      </div>

      {/* Recognized Speech or Error Feedback */}
      {voiceError ? (
        <div className="flex items-start gap-1.5 text-[10px] font-mono-hud text-rose-300 bg-rose-500/10 border border-rose-400/35 rounded px-2 py-1">
          <AlertTriangle className="w-3 h-3 shrink-0 mt-0.5" />
          <span className="leading-snug">{voiceError}</span>
        </div>
      ) : recognizedText ? (
        <div className="text-[10px] font-mono-hud text-[#91A9B8] truncate px-1">
          “{recognizedText}”
        </div>
      ) : null}
    </div>
  );
}
