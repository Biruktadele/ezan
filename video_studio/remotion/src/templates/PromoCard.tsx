import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneStage, usePlanFont } from "../components/SceneStage";

export const PromoCard: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";
  const fontFamily = usePlanFont(plan.media?.fontUrl);

  const enter = spring({ frame, fps, config: { damping: 12, stiffness: 120 } });
  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const hasMedia = (plan.scenes || []).some((s: any) => s.publicUrl);

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 40%, ${accent}40 0%, #051121 52%, #02050b 100%)`,
        color: "#F0FBFF",
        fontFamily,
      }}
    >
      <SceneStage plan={plan} />

      <AbsoluteFill
        style={{
          alignItems: "center",
          justifyContent: "space-between",
          padding: 80,
          textAlign: "center",
        }}
      >
        <div
          style={{
            transform: `scale(${enter})`,
            padding: "14px 36px",
            borderRadius: 999,
            border: `2px solid ${accent}aa`,
            background: "rgba(4, 14, 28, 0.72)",
            fontSize: 30,
            letterSpacing: 6,
            color: accent,
            fontWeight: 700,
          }}
        >
          {plan.title || "LAUNCH"}
        </div>

        <div
          style={{
            border: `2px solid ${accent}${hasMedia ? "66" : "aa"}`,
            borderRadius: 36,
            padding: "46px 48px",
            background: hasMedia ? "rgba(4, 14, 28, 0.56)" : "rgba(4, 14, 28, 0.78)",
            boxShadow: `0 0 60px ${accent}30`,
            width: "100%",
          }}
        >
          <h1 style={{ fontSize: 84, fontWeight: 900, lineHeight: 1.04, margin: 0, textShadow: `0 4px 24px rgba(0,0,0,0.8)` }}>
            {plan.headline || "NOW LIVE"}
          </h1>
          {plan.subheadline && (
            <p style={{ fontSize: 38, opacity: 0.9, marginTop: 22, lineHeight: 1.25 }}>
              {plan.subheadline}
            </p>
          )}
        </div>

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 28, width: "100%" }}>
          {activeCaption && (
            <div
              style={{
                background: "rgba(2, 8, 18, 0.84)",
                border: `2px solid ${accent}77`,
                borderRadius: 22,
                padding: "20px 34px",
                fontSize: 40,
                color: "#E6FAFF",
                fontWeight: 700,
                maxWidth: "94%",
              }}
            >
              {activeCaption.text}
            </div>
          )}
          <div
            style={{
              background: accent,
              color: "#020810",
              padding: "22px 60px",
              borderRadius: 999,
              fontSize: 38,
              fontWeight: 900,
              letterSpacing: 1,
            }}
          >
            {plan.cta_text || "Stay Connected"}
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
