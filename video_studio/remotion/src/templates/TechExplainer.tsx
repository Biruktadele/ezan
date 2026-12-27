import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";

export const TechExplainer: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";

  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const progress = Math.min(1, sec / Math.max(1, plan.duration_sec || 10));
  const slideIn = interpolate(frame, [0, 20], [-60, 0], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(135deg, #040b16 0%, #07192d 60%, #02060d 100%)`,
        color: "#E8F8FF",
        fontFamily: "system-ui, sans-serif",
        padding: 84,
        justifyContent: "space-between",
      }}
    >
      <div style={{ borderLeft: `8px solid ${accent}`, paddingLeft: 32, transform: `translateX(${slideIn}px)` }}>
        <div style={{ fontSize: 26, letterSpacing: 4, color: accent, fontWeight: 700 }}>
          {(plan.title || "TECH EXPLAINER").toUpperCase()}
        </div>
        <h1 style={{ fontSize: 72, fontWeight: 800, margin: "12px 0 0 0" }}>
          {plan.headline || "How It Works"}
        </h1>
        {plan.subheadline && (
          <p style={{ fontSize: 34, opacity: 0.78, margin: "16px 0 0 0" }}>{plan.subheadline}</p>
        )}
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
        {activeCaption && (
          <div
            style={{
              background: "rgba(3, 12, 24, 0.88)",
              borderLeft: `6px solid ${accent}`,
              padding: "22px 34px",
              fontSize: 40,
              fontWeight: 600,
              maxWidth: "82%",
              borderRadius: 12,
            }}
          >
            {activeCaption.text}
          </div>
        )}
        <div style={{ width: "100%", height: 10, background: "rgba(255,255,255,0.12)", borderRadius: 999, overflow: "hidden" }}>
          <div style={{ width: `${progress * 100}%`, height: "100%", background: accent }} />
        </div>
      </div>
    </AbsoluteFill>
  );
};
