import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { GlobalEndShadowFade, SceneStage, usePlanFont } from "../components/SceneStage";

export const TechExplainer: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";
  const fontFamily = usePlanFont(plan.media?.fontUrl);

  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const progress = Math.min(1, sec / Math.max(1, plan.duration_sec || 10));
  const slide = spring({ frame, fps, config: { mass: 0.7, stiffness: 150, damping: 18, overshootClamping: true } });
  const headline = (plan.headline || "").trim();
  const subheadline = (plan.subheadline || "").trim();

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(135deg, #040b16 0%, #07192d 60%, #02060d 100%)`,
        color: "#EFF9FF",
        fontFamily,
      }}
    >
      <SceneStage plan={plan} />

      <AbsoluteFill style={{ padding: 76, justifyContent: "space-between" }}>
        {(headline || subheadline) ? (
          <div
            style={{
              borderLeft: `6px solid ${accent}`,
              background: "rgba(3,12,24,0.62)",
              backdropFilter: "blur(8px)",
              padding: "18px 30px",
              borderRadius: 10,
              maxWidth: "68%",
              opacity: slide,
              transform: `translateX(${interpolate(slide, [0, 1], [-40, 0])}px)`,
            }}
          >
            {plan.title?.trim() && (
              <div style={{ fontSize: 22, letterSpacing: 3.5, color: accent, fontWeight: 700 }}>
                {plan.title.toUpperCase()}
              </div>
            )}
            {headline && (
              <h1 style={{ fontSize: 58, fontWeight: 800, margin: "8px 0 0 0" }}>
                {headline}
              </h1>
            )}
            {subheadline && (
              <p style={{ fontSize: 28, opacity: 0.86, margin: "10px 0 0 0" }}>{subheadline}</p>
            )}
          </div>
        ) : (
          <div />
        )}

        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          {activeCaption && activeCaption.text?.trim() && (
            <div
              style={{
                background: "rgba(3, 12, 24, 0.8)",
                backdropFilter: "blur(8px)",
                borderLeft: `5px solid ${accent}`,
                padding: "18px 28px",
                fontSize: 36,
                fontWeight: 600,
                maxWidth: "78%",
                borderRadius: 10,
              }}
            >
              {activeCaption.text}
            </div>
          )}
          <div style={{ width: "100%", height: 6, background: "rgba(255,255,255,0.16)", borderRadius: 999, overflow: "hidden" }}>
            <div style={{ width: `${progress * 100}%`, height: "100%", background: accent }} />
          </div>
        </div>
      </AbsoluteFill>
      <GlobalEndShadowFade plan={plan} />
    </AbsoluteFill>
  );
};
