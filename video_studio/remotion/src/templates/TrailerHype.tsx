import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { DynamicTextOverlay, SceneStage, getActiveScene, usePlanFont } from "../components/SceneStage";

export interface TrailerHypeProps {
  plan?: any;
}

/**
 * 100% Plan-Driven Editorial Trailer Hype Template.
 * Reads all scenes, boxed word reveals, 3-panel split stacks, flash transitions,
 * brand name/handle, date label, accent color, font, music & SFX directly from `plan`.
 */
export const TrailerHype: React.FC<TrailerHypeProps> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const totalSec = plan?.duration_sec || 18.9;
  const accent = plan?.accent_color || "#A61B1B";
  const fontFamily = usePlanFont(plan?.media?.fontUrl);

  const { scene, index } = getActiveScene(plan, sec);
  const sceneStartF = Math.round(((scene?.start_sec) || 0) * fps);
  const scenes: any[] = plan?.scenes || [];
  const isFinalScene = scenes.length > 0 && index === scenes.length - 1;
  const isOutro = isFinalScene || sec >= Math.max(0, totalSec - 4.0);

  const activeCaptionObj = (plan?.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const text = (
    scene?.caption ||
    activeCaptionObj?.text ||
    (isOutro ? plan?.cta_text : index === 0 ? plan?.headline : "") ||
    ""
  ).trim();

  const effectiveStyle =
    scene?.text_style && scene.text_style !== "auto"
      ? scene.text_style
      : "boxed_editorial";

  const footerOp = isOutro
    ? interpolate(frame - sceneStartF, [14, 32], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : 0;

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000", overflow: "hidden", fontFamily }}>
      {/* Dynamic Scene Renderer (black_title, split_3_horizontal, phone_card, full media, LUT, flash wipes, music & SFX) */}
      <SceneStage plan={plan} />

      {/* Centered Boxed Editorial Text Reveal */}
      <AbsoluteFill
        style={{
          justifyContent: "center",
          alignItems: "center",
          paddingBottom: isOutro ? 40 : 0,
        }}
      >
        <DynamicTextOverlay
          text={text}
          styleMode={effectiveStyle}
          accentColor={accent}
          barBgColor={plan?.bar_bg_hex || "#FFFFFF"}
          barTextColor={plan?.bar_text_hex || "#060606"}
          fontFamily={fontFamily}
          sceneStartFrame={sceneStartF}
          accentLastWord={scene?.accent_last_word !== false || isOutro || index === 0}
          topHeader={scene?.top_header || (isOutro && plan?.date_label ? plan.date_label : undefined)}
          placement="center"
          fontSize={index === 0 ? 96 : isOutro ? 90 : 80}
        />
      </AbsoluteFill>

      {/* Clean Minimalist Brand Footer on Final Scene */}
      {isOutro && (plan?.brand_name || plan?.brand_handle) && (
        <div
          style={{
            position: "absolute",
            bottom: 112,
            left: 0,
            right: 0,
            textAlign: "center",
            opacity: footerOp,
            fontFamily: "Inter, system-ui, sans-serif",
            color: "#FFFFFF",
          }}
        >
          {plan.brand_name && (
            <div
              style={{
                display: "inline-block",
                fontSize: 40,
                fontWeight: 600,
                letterSpacing: "0.02em",
                borderBottom: "3px solid rgba(255,255,255,0.85)",
                paddingBottom: 4,
              }}
            >
              {plan.brand_name}
            </div>
          )}
          {plan.brand_handle && (
            <div style={{ fontSize: 28, color: "rgba(255,255,255,0.82)", marginTop: 10 }}>
              {plan.brand_handle}
            </div>
          )}
        </div>
      )}

      {/* Cinema edge vignette */}
      <AbsoluteFill
        style={{
          pointerEvents: "none",
          background: "radial-gradient(ellipse at center, rgba(0,0,0,0) 52%, rgba(0,0,0,0.52) 100%)",
        }}
      />

      {/* Global final transition-shadow fade covering ALL layers (video + text + footer) */}
      {(() => {
        const endFadeSec = Number(plan?.end_shadow_fade_sec || 0);
        if (endFadeSec <= 0.05) return null;
        const totalF = Math.max(fps, Math.round(totalSec * fps));
        const fadeF = Math.max(8, Math.round(endFadeSec * fps));
        const rem = Math.max(0, totalF - frame);
        if (rem >= fadeF) return null;
        const op = interpolate(rem, [0, fadeF], [0.96, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return <AbsoluteFill style={{ pointerEvents: "none", backgroundColor: "#000000", opacity: op }} />;
      })()}
    </AbsoluteFill>
  );
};
