import React from "react";

const TONE_MAP = {
  cyan: "text-[#00E5FF] border-[#00E5FF]/35 bg-[#00E5FF]/10",
  emerald: "text-emerald-300 border-emerald-400/40 bg-emerald-500/12",
  amber: "text-amber-300 border-amber-400/40 bg-amber-500/12",
  blue: "text-sky-300 border-sky-400/40 bg-sky-500/12",
  rose: "text-rose-300 border-rose-400/45 bg-rose-500/12",
  muted: "text-[#91A9B8] border-slate-500/35 bg-slate-500/10",
};

export function StatusBadge({ label, tone = "cyan", className = "" }) {
  const cls = TONE_MAP[tone] || TONE_MAP.cyan;
  return (
    <span
      className={`text-[9px] font-mono-hud px-1.5 py-0.5 rounded border shrink-0 leading-none ${cls} ${className}`}
    >
      {label}
    </span>
  );
}

/**
 * Shared futuristic panel header used across all HUD cards.
 */
export default function PanelHeader({
  icon: Icon,
  eyebrow,
  title,
  rightContent = null,
}) {
  return (
    <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#00E5FF]/15 shrink-0">
      <div className="flex items-center gap-2 min-w-0">
        {Icon && (
          <span className="w-6 h-6 rounded bg-[#071321] border border-[#00E5FF]/28 flex items-center justify-center text-[#00E5FF] shrink-0">
            <Icon className="w-3.5 h-3.5" />
          </span>
        )}
        <div className="min-w-0">
          {eyebrow && (
            <div className="hud-meta-label leading-none mb-0.5 text-[#00AFCB] truncate">
              {eyebrow}
            </div>
          )}
          <h2 className="hud-section-label leading-tight truncate">{title}</h2>
        </div>
      </div>
      {rightContent && (
        <div className="flex items-center gap-1.5 shrink-0">{rightContent}</div>
      )}
    </div>
  );
}
