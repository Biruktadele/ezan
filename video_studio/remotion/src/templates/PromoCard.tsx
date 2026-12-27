import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";

export const PromoCard: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 120 } });
  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 40%, ${accent}40 0%, #051121 52%, #02050b 100%)`,
        color: "#F0FBFF",
        fontFamily: "system-ui, sans-serif",
        alignItems: "center",
        justifyContent: "center",
        padding: 80,
        textAlign: "center",
        gap: 44,
      }}
    >
      <div
        style={{
          transform: `scale(${enter})`,
          border: `3px solid ${accent}aa`,
          borderRadius: 40,
          padding: "70px 60px",
          background: "rgba(4, 14, 28, 0.72)",
          boxShadow: `0 0 80px ${accent}33`,
          width: "100%",
        }}
      >
        <div style={{ fontSize: 30, letterSpacing: 6, color: accent, fontWeight: 700, marginBottom: 24 }}>
          {plan.title || "LAUNCH"}
        </div>
        <h1 style={{ fontSize: 96, fontWeight: 900, lineHeight: 1.02, margin: 0 }}>
          {plan.headline || "NOW LIVE"}
        </h1>
        {plan.subheadline && (
          <p style={{ fontSize: 40, opacity: 0.85, marginTop: 28, lineHeight: 1.3 }}>
            {plan.subheadline}
          </p>
        )}
        {activeCaption && (
          <div style={{ marginTop: 44, fontSize: 38, color: "#D6F5FF", fontWeight: 600 }}>
            {activeCaption.text}
          </div>
        )}
      </div>

      <div
        style={{
          background: accent,
          color: "#020810",
          padding: "24px 64px",
          borderRadius: 999,
          fontSize: 40,
          fontWeight: 900,
          letterSpacing: 1,
        }}
      >
        {plan.cta_text || "Stay Connected"}
      </div>
    </AbsoluteFill>
  );
};
