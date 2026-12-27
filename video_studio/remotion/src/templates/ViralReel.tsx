import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";

export const ViralReel: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";

  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const punch = spring({ frame: frame % 90, fps, config: { damping: 14, stiffness: 140 } });
  const zoom = interpolate(punch, [0, 1], [1.0, 1.04]);

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 25%, ${accent}33 0%, #06101c 55%, #02060d 100%)`,
        color: "#E8F8FF",
        fontFamily: "system-ui, sans-serif",
        padding: 72,
        justifyContent: "space-between",
        transform: `scale(${zoom})`,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <div style={{ padding: "12px 28px", borderRadius: 999, border: `2px solid ${accent}88`, fontSize: 28, letterSpacing: 3, color: accent }}>
          {plan.title || "VIRAL REEL"}
        </div>
        <div style={{ fontSize: 26, opacity: 0.7 }}>{sec.toFixed(1)}s</div>
      </div>

      <div style={{ textAlign: "center" }}>
        <h1 style={{ fontSize: 88, fontWeight: 900, lineHeight: 1.05, margin: 0, textShadow: `0 0 36px ${accent}66` }}>
          {plan.headline || "WATCH THIS"}
        </h1>
        {plan.subheadline && (
          <p style={{ fontSize: 38, opacity: 0.85, marginTop: 28 }}>{plan.subheadline}</p>
        )}
      </div>

      <div style={{ minHeight: 240, display: "flex", flexDirection: "column", alignItems: "center", gap: 28 }}>
        {activeCaption && (
          <div
            style={{
              background: "rgba(2, 8, 18, 0.82)",
              border: `2px solid ${accent}66`,
              borderRadius: 24,
              padding: "28px 40px",
              fontSize: 48,
              fontWeight: 700,
              textAlign: "center",
              maxWidth: "96%",
            }}
          >
            {activeCaption.text}
          </div>
        )}
        <div style={{ background: accent, color: "#020810", padding: "18px 44px", borderRadius: 999, fontSize: 34, fontWeight: 800 }}>
          {plan.cta_text || "Stay Connected"}
        </div>
      </div>
    </AbsoluteFill>
  );
};
