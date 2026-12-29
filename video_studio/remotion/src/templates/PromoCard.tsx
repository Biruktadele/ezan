import React from "react";
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { GlobalEndShadowFade, SceneStage, usePlanFont } from "../components/SceneStage";

export const PromoCard: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const accent = plan.accent_color || "#00E5FF";
  const fontFamily = usePlanFont(plan.media?.fontUrl);

  const hasMedia = (plan.scenes || []).some((s: any) => s.publicUrl);
  const badgeEnter = spring({ frame, fps, config: { mass: 0.6, stiffness: 160, damping: 16, overshootClamping: true } });
  const headEnter = spring({ frame: frame - 5, fps, config: { mass: 0.8, stiffness: 140, damping: 16, overshootClamping: true } });
  const ctaEnter = spring({ frame: frame - 10, fps, config: { mass: 0.6, stiffness: 160, damping: 16, overshootClamping: true } });

  const activeCaption = (plan.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const headline = (plan.headline || "").trim();
  const subheadline = (plan.subheadline || "").trim();
  const cta = (plan.cta_text || "").trim();

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 35%, ${accent}28 0%, #050f1e 56%, #02050b 100%)`,
        color: "#F2FAFF",
        fontFamily,
      }}
    >
      <SceneStage plan={plan} />

      <AbsoluteFill
        style={{
          alignItems: "center",
          justifyContent: "space-between",
          padding: "110px 68px 180px 68px",
          textAlign: "center",
        }}
      >
        {plan.title?.trim() ? (
          <div
            style={{
              opacity: badgeEnter,
              transform: `translateY(${interpolate(badgeEnter, [0, 1], [-18, 0])}px)`,
              padding: "10px 28px",
              borderRadius: 999,
              border: `1.5px solid ${accent}88`,
              background: "rgba(4, 14, 28, 0.56)",
              backdropFilter: "blur(8px)",
              fontSize: 24,
              letterSpacing: 4,
              color: accent,
              fontWeight: 600,
            }}
          >
            {plan.title}
          </div>
        ) : (
          <div />
        )}

        {(headline || subheadline) && !hasMedia && (
          <div
            style={{
              opacity: headEnter,
              transform: `translateY(${interpolate(headEnter, [0, 1], [24, 0])}px)`,
              width: "100%",
            }}
          >
            {headline && (
              <h1 style={{ fontSize: 82, fontWeight: 800, lineHeight: 1.05, margin: 0, textShadow: "0 6px 28px rgba(0,0,0,0.6)" }}>
                {headline}
              </h1>
            )}
            {subheadline && (
              <p style={{ fontSize: 34, opacity: 0.86, marginTop: 20, lineHeight: 1.3 }}>
                {subheadline}
              </p>
            )}
          </div>
        )}

        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22, width: "100%" }}>
          {activeCaption && activeCaption.text?.trim() && (
            <div
              style={{
                background: "rgba(3, 10, 20, 0.72)",
                backdropFilter: "blur(10px)",
                border: `1px solid ${accent}44`,
                borderRadius: 18,
                padding: "18px 32px",
                fontSize: 40,
                color: "#EFF9FF",
                fontWeight: 700,
                maxWidth: "92%",
                textShadow: "0 2px 10px rgba(0,0,0,0.65)",
              }}
            >
              {activeCaption.text}
            </div>
          )}
          {cta && (
            <div
              style={{
                opacity: ctaEnter,
                transform: `scale(${interpolate(ctaEnter, [0, 1], [0.92, 1])})`,
                background: accent,
                color: "#020810",
                padding: "16px 46px",
                borderRadius: 999,
                fontSize: 32,
                fontWeight: 800,
                letterSpacing: 0.5,
              }}
            >
              {cta}
            </div>
          )}
        </div>
      </AbsoluteFill>
      <GlobalEndShadowFade plan={plan} />
    </AbsoluteFill>
  );
};
