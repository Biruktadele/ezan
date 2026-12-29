import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { DynamicTextOverlay, GlobalEndShadowFade, SceneStage, getActiveScene, usePlanFont } from "../components/SceneStage";

export const ViralReel: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const totalSec = plan?.duration_sec || 15;
  const accent = plan?.accent_color || "#00E5FF";
  const fontFamily = usePlanFont(plan?.media?.fontUrl);

  const { scene } = getActiveScene(plan, sec);
  const sceneStartF = Math.round(((scene?.start_sec) || 0) * fps);
  const activeCaptionObj = (plan?.captions || []).find(
    (c: any) => sec >= c.start_sec && sec < c.end_sec
  );
  const displayText = (scene?.caption || activeCaptionObj?.text || "").trim();
  const effectiveTextStyle =
    scene?.text_style && scene.text_style !== "auto"
      ? scene.text_style
      : plan?.text_style || "minimal_clean";

  // Show CTA & footer ONLY in the final 3.2 seconds — never burned onto every frame!
  const isOutro = sec >= Math.max(0, totalSec - 3.2);
  const textPosition: "center" | "lower" | "upper" =
    scene?.text_position === "upper" || scene?.text_position === "lower" || scene?.text_position === "center"
      ? scene.text_position
      : effectiveTextStyle !== "minimal_clean"
      ? "center"
      : "lower";
  const cta = (plan?.cta_text || "").trim();

  return (
    <AbsoluteFill
      style={{
        background: plan?.background_hex || "#02060d",
        color: "#F0FAFF",
        fontFamily,
      }}
    >
      <SceneStage plan={plan} />

      <AbsoluteFill
        style={{
          padding:
            textPosition === "lower" && isOutro && (plan?.brand_name || plan?.brand_handle)
              ? "110px 44px 260px 44px"
              : "110px 44px 180px 44px",
          justifyContent: textPosition === "upper" ? "flex-start" : textPosition === "lower" ? "flex-end" : "center",
          alignItems: "center",
          gap: 24,
        }}
      >
      <DynamicTextOverlay
          text={displayText}
          styleMode={effectiveTextStyle}
          accentColor={accent}
          barBgColor={plan?.bar_bg_hex || "#FFFFFF"}
          barTextColor={plan?.bar_text_hex || "#060606"}
          fontFamily={fontFamily}
          sceneStartFrame={sceneStartF}
          accentLastWord={Boolean(scene?.accent_last_word ?? true)}
          topHeader={scene?.top_header || (isOutro && scene?.ghost_echo && plan?.date_label ? plan.date_label : undefined)}
          placement={textPosition}
          textReveal={scene?.text_reveal || "typewriter_bar"}
          trackPoints={scene?.track_points}
          spatial={scene?.spatial}
        />

        {isOutro && cta && effectiveTextStyle === "minimal_clean" && (
          <div
            style={{
              background: accent,
              color: "#FFFFFF",
              padding: "14px 42px",
              borderRadius: 999,
              fontSize: 30,
              fontWeight: 800,
              letterSpacing: "0.04em",
              boxShadow: `0 10px 30px ${accent}55`,
            }}
          >
            {cta}
          </div>
        )}
      </AbsoluteFill>

      {isOutro && (plan?.brand_name || plan?.brand_handle) && (
        <div
          style={{
            position: "absolute",
            bottom: 108,
            left: 0,
            right: 0,
            textAlign: "center",
            fontFamily: "Inter, system-ui, sans-serif",
            color: "#FFFFFF",
          }}
        >
          {plan.brand_name && (
            <div
              style={{
                display: "inline-block",
                fontSize: 38,
                fontWeight: 600,
                borderBottom: "3px solid rgba(255,255,255,0.85)",
                paddingBottom: 4,
              }}
            >
              {plan.brand_name}
            </div>
          )}
          {plan.brand_handle && (
            <div style={{ fontSize: 26, color: "rgba(255,255,255,0.82)", marginTop: 8 }}>
              {plan.brand_handle}
            </div>
          )}
        </div>
      )}
      <GlobalEndShadowFade plan={plan} />
    </AbsoluteFill>
  );
};
