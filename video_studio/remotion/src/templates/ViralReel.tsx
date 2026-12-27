import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneStage, usePlanFont } from "../components/SceneStage";

export const ViralReel: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";
  const fontFamily = usePlanFont(plan.media?.fontUrl);

  const hasMedia = (plan.scenes || []).some((s: any) => s.publicUrl);
  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const headline = (plan.headline || "").trim();
  const cta = (plan.cta_text || "").trim();
  const enter = spring({ frame, fps, config: { mass: 0.6, stiffness: 170, damping: 16, overshootClamping: true } });

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 28%, ${accent}26 0%, #050f1e 55%, #02060d 100%)`,
        color: "#F0FAFF",
        fontFamily,
      }}
    >
      <SceneStage plan={plan} />

      <AbsoluteFill
        style={{
          padding: "110px 64px 200px 64px",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", opacity: enter }}>
          {plan.title?.trim() ? (
            <div style={{ padding: "10px 24px", borderRadius: 999, background: "rgba(2,8,18,0.58)", border: `1.5px solid ${accent}77`, fontSize: 24, letterSpacing: 2.5, color: accent, fontWeight: 600 }}>
              {plan.title}
            </div>
          ) : (
            <div />
          )}
        </div>

        {headline && !hasMedia && (
          <div style={{ textAlign: "center" }}>
            <h1 style={{ fontSize: 82, fontWeight: 900, lineHeight: 1.05, margin: 0, textShadow: "0 6px 28px rgba(0,0,0,0.8)" }}>
              {headline}
            </h1>
          </div>
        )}

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22 }}>
          {activeCaption && activeCaption.text?.trim() && (
            <div
              style={{
                background: "rgba(2, 8, 18, 0.78)",
                backdropFilter: "blur(10px)",
                border: `1.5px solid ${accent}55`,
                borderRadius: 20,
                padding: "20px 34px",
                fontSize: 44,
                fontWeight: 800,
                textAlign: "center",
                maxWidth: "94%",
                transform: `translateY(${interpolate(enter, [0, 1], [16, 0])}px)`,
              }}
            >
              {activeCaption.text}
            </div>
          )}
          {cta && (
            <div style={{ background: accent, color: "#020810", padding: "14px 40px", borderRadius: 999, fontSize: 30, fontWeight: 800 }}>
              {cta}
            </div>
          )}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
