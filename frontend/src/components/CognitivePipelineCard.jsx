import React from "react";

const STAGES = ["ANALYZING", "PROCESSING", "LEARNING", "ADAPTING", "READY"];

export default function CognitivePipelineCard({ coreState = "READY" }) {
  return (
    <div className="hud-panel p-3.5 flex items-center gap-3">
      {/* Rotating Holographic Ring Globe */}
      <div className="relative w-24 h-24 shrink-0 flex items-center justify-center">
        <svg viewBox="0 0 120 120" className="w-full h-full animate-[spin_14s_linear_infinite] motion-reduce:animate-none">
          <circle
            cx="60"
            cy="60"
            r="52"
            fill="none"
            stroke="rgba(0, 229, 255, 0.35)"
            strokeWidth="1.5"
            strokeDasharray="16 8"
          />
          <circle
            cx="60"
            cy="60"
            r="42"
            fill="none"
            stroke="rgba(0, 229, 255, 0.85)"
            strokeWidth="2.5"
            strokeDasharray="48 22 18 14"
          />
        </svg>
        <svg
          viewBox="0 0 120 120"
          className="absolute inset-0 w-full h-full animate-[spin_9s_linear_infinite_reverse] motion-reduce:animate-none"
        >
          <circle
            cx="60"
            cy="60"
            r="32"
            fill="rgba(0, 140, 255, 0.16)"
            stroke="rgba(0, 255, 163, 0.65)"
            strokeWidth="1.5"
            strokeDasharray="24 12"
          />
        </svg>
        <div className="absolute w-9 h-9 rounded-full bg-radial from-cyan-300/70 via-cyan-500/30 to-transparent shadow-[0_0_20px_#00e5ff]" />
      </div>

      {/* Pipeline Nodes matching reference top-right card */}
      <div className="flex-1 flex flex-col gap-1.5">
        {STAGES.map((stage) => {
          const isErr = coreState === "ERROR";
          const active =
            !isErr &&
            (coreState === stage ||
              (coreState === "IDLE" && stage === "READY") ||
              (coreState === "THINKING" && stage === "ANALYZING") ||
              (coreState === "SPEAKING" && stage === "ADAPTING") ||
              (coreState === "LISTENING" && stage === "LEARNING"));
          return (
            <div key={stage} className="flex items-center gap-2.5">
              <span
                className={`w-3 h-3 rounded-full border flex items-center justify-center transition-all ${
                  isErr
                    ? "border-rose-400/50 bg-rose-500/15"
                    : active
                    ? "border-cyan-300 bg-cyan-400/30 shadow-[0_0_10px_#00e5ff]"
                    : "border-cyan-500/40 bg-transparent"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    isErr ? "bg-rose-400" : active ? "bg-cyan-200" : "bg-cyan-500/30"
                  }`}
                />
              </span>
              <span
                className={`font-tech text-[11px] tracking-[0.16em] transition-colors ${
                  active ? "text-[#E5F7FF] font-bold" : "text-[#607B8D]"
                }`}
              >
                {stage}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
