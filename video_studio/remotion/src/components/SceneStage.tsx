import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  OffthreadVideo,
  Sequence,
  continueRender,
  delayRender,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export function usePlanFont(fontUrl?: string) {
  const [family, setFamily] = useState("Inter, system-ui, -apple-system, sans-serif");
  useEffect(() => {
    if (!fontUrl) {
      setFamily("Inter, system-ui, -apple-system, sans-serif");
      return;
    }
    const handle = delayRender("Loading optional EZAN display font");
    const fontName = "EZANPlanFont";
    const face = new FontFace(fontName, `url(${staticFile(fontUrl)})`);
    face
      .load()
      .then((loaded) => {
        document.fonts.add(loaded);
        setFamily(`"${fontName}", Inter, system-ui, sans-serif`);
        continueRender(handle);
      })
      .catch(() => {
        continueRender(handle);
      });
  }, [fontUrl]);
  return family;
}

/** Map registered .cube LUT IDs to real-time CSS cinema grades in Remotion. */
export function lutToCssFilter(lutId?: string): string {
  switch ((lutId || "").toLowerCase()) {
    case "lut_moody_dark":
      return "contrast(1.16) brightness(0.84) saturate(0.82)";
    case "lut_cyber_cyan":
      return "contrast(1.14) saturate(1.12) hue-rotate(-6deg)";
    case "lut_warm_cinema":
      return "contrast(1.10) sepia(0.14) saturate(1.14)";
    case "lut_vintage_bw":
      return "grayscale(1) contrast(1.24) brightness(0.94)";
    default:
      return "contrast(1.04) saturate(1.02)";
  }
}

export function getActiveScene(plan: any, sec: number) {
  const scenes: any[] = plan?.scenes || [];
  if (!scenes.length) return { scene: null, index: -1 };
  const idx = scenes.findIndex((s) => sec >= (s.start_sec || 0) && sec < (s.end_sec || 9999));
  if (idx >= 0) return { scene: scenes[idx], index: idx };
  return { scene: scenes[scenes.length - 1], index: scenes.length - 1 };
}

/** Real plan-driven typography overlay supporting boxed editorial, glitch punch, centered bold, & minimal clean. */
export const DynamicTextOverlay: React.FC<{
  text: string;
  styleMode: string;
  accentColor: string;
  barBgColor?: string;
  barTextColor?: string;
  fontFamily: string;
  sceneStartFrame: number;
  accentLastWord?: boolean;
  topHeader?: string;
  placement?: "center" | "lower";
  fontSize?: number;
}> = ({
  text,
  styleMode,
  accentColor,
  barBgColor = "#FFFFFF",
  barTextColor = "#060606",
  fontFamily,
  sceneStartFrame,
  accentLastWord = true,
  topHeader,
  placement = "center",
  fontSize,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rel = Math.max(0, frame - sceneStartFrame);
  const clean = (text || "").trim();
  if (!clean || styleMode === "none") return null;

  // Allow explicit multi-line splits with "||" or smart automatic wrapping
  const rawLines = clean.includes("||")
    ? clean.split("||").map((l) => l.trim()).filter(Boolean)
    : (() => {
        const words = clean.split(/\s+/);
        if (words.length <= 2) return [words.join(" ")];
        if (words.length === 3) return [words.slice(0, 2).join(" "), words[2]];
        if (words.length === 4) return [words.slice(0, 2).join(" "), words.slice(2).join(" ")];
        const mid = Math.ceil(words.length / 2);
        return [words.slice(0, mid).join(" "), words.slice(mid).join(" ")];
      })();

  const baseSize = fontSize || (styleMode === "boxed_editorial" ? 78 : styleMode === "centered_bold" ? 84 : styleMode === "glitch_punch" ? 74 : 44);

  if (styleMode === "boxed_editorial") {
    let cursor = 2;
    return (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          gap: 10,
          padding: "0 44px",
        }}
      >
        {topHeader && (
          <div
            style={{
              fontFamily,
              fontSize: Math.round(baseSize * 0.88),
              letterSpacing: "0.05em",
              color: "#FFFFFF",
              marginBottom: 4,
              opacity: interpolate(rel, [0, 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
              textShadow: "0 8px 26px rgba(0,0,0,0.88)",
              textTransform: "uppercase",
            }}
          >
            {topHeader}
          </div>
        )}
        {rawLines.map((line, li) => {
          const isFinalLine = li === rawLines.length - 1;
          const words = line.split(/\s+/).filter(Boolean);
          // Group lead words into one white bar on multi-word final line so punch word pops cleanly in red!
          const tokens: { text: string; isAccent: boolean }[] = [];
          if (isFinalLine && accentLastWord && words.length >= 2) {
            tokens.push({ text: words.slice(0, -1).join(" "), isAccent: false });
            tokens.push({ text: words[words.length - 1], isAccent: true });
          } else {
            tokens.push({ text: line, isAccent: isFinalLine && accentLastWord && words.length === 1 });
          }
          return (
            <div key={li} style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "nowrap" }}>
              {tokens.map((tok, ti) => {
                const start = cursor;
                cursor += 11;
                const lr = rel - start;
                if (lr < 0) return null;
                const sp = spring({
                  frame: lr,
                  fps,
                  config: { mass: 0.55, stiffness: 250, damping: 19, overshootClamping: true },
                });
                const revealPct = interpolate(lr, [0, 9], [0, 100], {
                  extrapolateLeft: "clamp",
                  extrapolateRight: "clamp",
                  easing: Easing.out(Easing.cubic),
                });
                const chars = Math.max(1, Math.ceil((tok.text.length * Math.min(lr + 1, 9)) / 9));
                const ty = interpolate(sp, [0, 1], [14, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
                const sc = interpolate(sp, [0, 1], [0.94, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
                return (
                  <span
                    key={ti}
                    style={{
                      display: "inline-block",
                      backgroundColor: tok.isAccent ? accentColor : barBgColor,
                      color: tok.isAccent ? "#FFFFFF" : barTextColor,
                      fontFamily,
                      fontSize: baseSize,
                      fontWeight: 900,
                      lineHeight: 1.0,
                      letterSpacing: "0.02em",
                      textTransform: "uppercase",
                      padding: "8px 18px 6px 18px",
                      clipPath: `inset(0 ${Math.max(0, 100 - revealPct)}% 0 0)`,
                      transform: `translateY(${ty}px) scale(${sc})`,
                      boxShadow: tok.isAccent
                        ? `0 12px 32px ${accentColor}80, 0 4px 12px rgba(0,0,0,0.65)`
                        : "0 10px 26px rgba(0,0,0,0.68)",
                    }}
                  >
                    {tok.text.slice(0, chars)}
                  </span>
                );
              })}
            </div>
          );
        })}
      </div>
    );
  }

  if (styleMode === "glitch_punch") {
    const enter = spring({ frame: rel, fps, config: { mass: 0.5, stiffness: 260, damping: 18, overshootClamping: true } });
    const glitchActive = rel < 10;
    const dx = glitchActive ? Math.sin(rel * 4.5) * (10 - rel) * 1.1 : 0;
    const op = interpolate(rel, [0, 6], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    return (
      <div
        style={{
          fontFamily,
          fontSize: baseSize,
          fontWeight: 900,
          lineHeight: 1.04,
          textAlign: "center",
          textTransform: "uppercase",
          color: "#FFFFFF",
          padding: "0 52px",
          opacity: op,
          transform: `translateX(${dx}px) scale(${interpolate(enter, [0, 1], [1.14, 1])})`,
          textShadow: glitchActive
            ? `${dx}px 0 0 ${accentColor}, ${-dx}px 0 0 #00E5FF, 0 8px 30px rgba(0,0,0,0.85)`
            : `0 6px 28px rgba(0,0,0,0.85), 0 0 18px ${accentColor}55`,
        }}
      >
        {rawLines.map((l, i) => (
          <div key={i}>{l}</div>
        ))}
      </div>
    );
  }

  if (styleMode === "centered_bold") {
    const enter = spring({ frame: rel, fps, config: { mass: 0.65, stiffness: 180, damping: 18, overshootClamping: true } });
    return (
      <div
        style={{
          fontFamily,
          fontSize: baseSize,
          fontWeight: 900,
          lineHeight: 1.05,
          textAlign: "center",
          textTransform: "uppercase",
          color: "#FFFFFF",
          padding: "0 56px",
          opacity: interpolate(rel, [0, 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
          transform: `translateY(${interpolate(enter, [0, 1], [22, 0])}px)`,
          textShadow: "0 10px 34px rgba(0,0,0,0.85)",
        }}
      >
        {rawLines.map((l, i) => (
          <div key={i} style={{ color: i === rawLines.length - 1 && accentLastWord ? accentColor : "#FFFFFF" }}>
            {l}
          </div>
        ))}
      </div>
    );
  }

  // minimal_clean
  const enter = spring({ frame: rel, fps, config: { mass: 0.65, stiffness: 170, damping: 18, overshootClamping: true } });
  return (
    <div
      style={{
        background: placement === "lower" ? "rgba(2, 8, 18, 0.72)" : "rgba(2, 8, 18, 0.56)",
        backdropFilter: "blur(8px)",
        border: "1px solid rgba(255,255,255,0.16)",
        borderRadius: 16,
        padding: "16px 30px",
        fontFamily,
        fontSize: baseSize,
        fontWeight: 700,
        textAlign: "center",
        maxWidth: "88%",
        color: "#F4FAFF",
        opacity: interpolate(rel, [0, 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
        transform: `translateY(${interpolate(enter, [0, 1], [14, 0])}px)`,
        textShadow: "0 2px 12px rgba(0,0,0,0.6)",
      }}
    >
      {rawLines.join(" ")}
    </div>
  );
};

export const SceneStage: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const media = plan?.media || {};
  const fxRefs: string[] = Array.isArray(plan?.community_template_refs) ? plan.community_template_refs : [];
  const hasZoomPulse = fxRefs.includes("zoom-pulse");
  const hasVigPulse = fxRefs.includes("vignette-pulse");
  const cssGrade = lutToCssFilter(plan?.lut_asset_id);
  const accent = plan?.accent_color || "#00E5FF";

  const { scene: active, index: activeIdx } = getActiveScene(plan, sec);
  const isFinalScene = (plan?.scenes || []).length > 0 && activeIdx === (plan?.scenes || []).length - 1;
  const musicVol = plan?.has_voiceover ? 0.24 : 0.86;

  // Beat-synced subtle pulse (128 BPM ~ 0.468s per beat) when AI selected zoom-pulse/vignette-pulse
  const beatPhase = (sec * (128 / 60)) % 1;
  const pulseKick = Math.exp(-beatPhase * 6.5);
  const beatScaleBoost = hasZoomPulse ? 1 + pulseKick * 0.022 : 1;

  let visualNode: React.ReactNode = null;
  let transitionOverlay: React.ReactNode = null;

  if (active) {
    const startF = Math.round((active.start_sec || 0) * fps);
    const endF = Math.max(startF + 1, Math.round((active.end_sec || 3) * fps));
    const localF = Math.max(0, frame - startF);
    const rawProgress = Math.max(0, Math.min(1, localF / (endF - startF)));
    const eased = Easing.inOut(Easing.cubic)(rawProgress);
    const transition: string = active.transition || "dissolve";
    const layout: string = active.layout || "full";

    // Transition math
    let sceneOpacity = 1;
    let sceneTx = 0;
    let zoomEntry = 1;
    const transitionOut: string = active.transition_out || "none";
    const sceneShadowFadeSec = Number(active.shadow_fade_sec || 0);
    const outFadeFrames = sceneShadowFadeSec > 0 ? Math.max(8, Math.round(sceneShadowFadeSec * fps)) : 18;
    let exitShadowOpacity = 0;

    if (transition === "dissolve") {
      const fin = interpolate(localF, [0, 7], [0.22, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      const fout = interpolate(endF - frame, [0, 7], [0.28, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      sceneOpacity = Math.min(fin, fout);
    } else if (transition === "fade_from_black") {
      sceneOpacity = interpolate(localF, [0, 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    } else if (transition === "slide_left") {
      const sp = spring({ frame: localF, fps, config: { mass: 0.6, stiffness: 210, damping: 20, overshootClamping: true } });
      sceneTx = interpolate(sp, [0, 1], [14, 0]);
    } else if (transition === "zoom_blur") {
      zoomEntry = interpolate(localF, [0, 9], [1.18, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.out(Easing.cubic),
      });
    } else if (transition === "flash_white" && localF < 6) {
      transitionOverlay = (
        <AbsoluteFill
          style={{
            backgroundColor: "#FFFFFF",
            opacity: interpolate(localF, [0, 6], [0.78, 0], { extrapolateRight: "clamp" }),
            pointerEvents: "none",
          }}
        />
      );
    } else if (transition === "flash_cream" && localF < 12) {
      const slidePct = interpolate(localF, [0, 11], [0, 100], {
        extrapolateRight: "clamp",
        easing: Easing.out(Easing.cubic),
      });
      transitionOverlay = (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: `${slidePct}%`,
            height: "100%",
            backgroundColor: "#EFECE1",
            opacity: interpolate(localF, [0, 12], [0.95, 0], { extrapolateRight: "clamp" }),
            pointerEvents: "none",
          }}
        />
      );
    }

    // Transition OUT (exact scene fade-to-black / cinematic transition shadow!)
    if (transitionOut === "fade_to_black" || transitionOut === "shadow_fade") {
      const remain = Math.max(0, endF - frame);
      if (remain < outFadeFrames) {
        exitShadowOpacity = interpolate(remain, [0, outFadeFrames], [transitionOut === "shadow_fade" ? 0.96 : 1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });
      }
    }

    // Global end-of-video shadow transition fade
    const totalF = Math.max(fps, Math.round((plan?.duration_sec || 18.9) * fps));
    const endFadeSec = Number(plan?.end_shadow_fade_sec || 0);
    if (endFadeSec > 0) {
      const endFadeF = Math.round(endFadeSec * fps);
      const tailRemain = Math.max(0, totalF - frame);
      if (tailRemain < endFadeF) {
        const gFade = interpolate(tailRemain, [0, endFadeF], [0.98, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });
        exitShadowOpacity = Math.max(exitShadowOpacity, gFade);
      }
    }

    const sceneBg = active.bg_color || plan?.background_hex || "#000000";
    const sceneGlow = active.glow_color || plan?.glow_hex || "#0E3E4A";
    const showGhost = Boolean(active.ghost_echo || isFinalScene);
    const vigAmt = Number(active.vignette_strength ?? plan?.global_vignette ?? 0.55);

    let kbScale = 1;
    let kbTx = 0;
    if (active.motion === "ken_burns_in") kbScale = interpolate(eased, [0, 1], [1.0, 1.09]);
    else if (active.motion === "ken_burns_out") kbScale = interpolate(eased, [0, 1], [1.09, 1.0]);
    else if (active.motion === "pan_left") {
      kbScale = 1.09;
      kbTx = interpolate(eased, [0, 1], [2.4, -2.4]);
    } else if (active.motion === "pan_right") {
      kbScale = 1.09;
      kbTx = interpolate(eased, [0, 1], [-2.4, 2.4]);
    }

    if (layout === "black_title") {
      visualNode = <AbsoluteFill style={{ backgroundColor: sceneBg }} />;
    } else if (layout === "split_3_horizontal") {
      const panels: string[] =
        (active.extraPublicUrls || []).length >= 2
          ? active.extraPublicUrls.slice(0, 3)
          : [active.publicUrl].filter(Boolean);
      visualNode = (
        <AbsoluteFill style={{ backgroundColor: "#000000", opacity: sceneOpacity }}>
          {panels.map((pUrl: string, pi: number) => {
            const pLocal = Math.max(0, localF - pi * 9);
            const sp = spring({
              frame: pLocal,
              fps,
              config: { mass: 0.65, stiffness: 190, damping: 20, overshootClamping: true },
            });
            const ptx = interpolate(sp, [0, 1], [pi % 2 === 0 ? -110 : 110, 0]);
            const pop = interpolate(pLocal, [0, 7], [0, 1], { extrapolateRight: "clamp" });
            return (
              <div
                key={pi}
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  top: `${(pi * 100) / panels.length}%`,
                  height: `${100 / panels.length + 0.3}%`,
                  overflow: "hidden",
                  opacity: pop,
                  transform: `translateX(${ptx}px)`,
                  borderTop: pi > 0 ? "3px solid rgba(0,0,0,0.85)" : "none",
                }}
              >
                <Img
                  src={staticFile(pUrl)}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    transform: `scale(${kbScale * beatScaleBoost})`,
                    filter: cssGrade,
                  }}
                />
              </div>
            );
          })}
        </AbsoluteFill>
      );
    } else if (layout === "phone_card" && active.publicUrl) {
      const phoneIn = spring({
        frame: localF,
        fps,
        config: { mass: 1.0, stiffness: 110, damping: 18, overshootClamping: true },
      });
      const phoneY = interpolate(phoneIn, [0, 1], [58, 0]);
      visualNode = (
        <AbsoluteFill style={{ backgroundColor: sceneBg, overflow: "hidden" }}>
          <AbsoluteFill
            style={{
              background: `radial-gradient(circle at 15% 85%, ${sceneGlow}88 0%, rgba(0,0,0,0) 48%), radial-gradient(circle at 85% 15%, ${sceneGlow}66 0%, rgba(0,0,0,0) 46%)`,
            }}
          />
          {showGhost && plan?.date_label && (
            <div
              style={{
                position: "absolute",
                inset: 0,
                display: "flex",
                flexDirection: "column",
                justifyContent: "center",
                alignItems: "center",
                opacity: 0.13,
                fontSize: 180,
                fontWeight: 900,
                lineHeight: 0.9,
                color: "#FFFFFF",
                letterSpacing: "0.03em",
                whiteSpace: "nowrap",
              }}
            >
              <div>{plan.date_label}</div>
              <div>{plan.cta_text || ""}</div>
            </div>
          )}
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: "50%",
              width: 650,
              height: 1150,
              borderRadius: 40,
              overflow: "hidden",
              transform: `translate(-50%, -50%) translateY(${phoneY}px) scale(${beatScaleBoost})`,
              opacity: 0.48,
              boxShadow: "0 30px 90px rgba(0,0,0,0.85)",
            }}
          >
            <Img src={staticFile(active.publicUrl)} style={{ width: "100%", height: "100%", objectFit: "cover", filter: cssGrade }} />
          </div>
        </AbsoluteFill>
      );
    } else if (active.publicUrl) {
      const mStyle: React.CSSProperties = {
        width: "100%",
        height: "100%",
        objectFit: "cover",
        transform: `scale(${kbScale * zoomEntry * beatScaleBoost}) translateX(${kbTx + sceneTx}%)`,
        opacity: sceneOpacity,
        filter: cssGrade,
      };
      visualNode = (
        <AbsoluteFill style={{ overflow: "hidden", backgroundColor: "#040912" }}>
          {active.kind === "video" ? (
            <OffthreadVideo src={staticFile(active.publicUrl)} style={mStyle} />
          ) : (
            <Img src={staticFile(active.publicUrl)} style={mStyle} />
          )}
          <AbsoluteFill
            style={{
              background:
                "linear-gradient(180deg, rgba(2,6,14,0.34) 0%, rgba(2,6,14,0.05) 38%, rgba(2,6,14,0.06) 66%, rgba(2,6,14,0.62) 100%)",
            }}
          />
        </AbsoluteFill>
      );
    }

    // Per-scene OpenCV-measured radial vignette shadow + transition-out shadow fade
    const shadowOverlay = (
      <>
        {vigAmt > 0.05 && (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              background: `radial-gradient(ellipse at center, rgba(0,0,0,0) 42%, rgba(0,0,0,${Math.min(0.88, vigAmt * 0.92).toFixed(2)}) 100%)`,
            }}
          />
        )}
        {exitShadowOpacity > 0.01 && (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              background: `radial-gradient(ellipse at center, rgba(0,0,0,${(exitShadowOpacity * 0.92).toFixed(3)}) 25%, rgba(0,0,0,${exitShadowOpacity.toFixed(3)}) 100%)`,
            }}
          />
        )}
      </>
    );
    transitionOverlay = (
      <>
        {transitionOverlay}
        {shadowOverlay}
      </>
    );
  }

  return (
    <>
      {visualNode}
      {transitionOverlay}

      {/* Optional transparent overlay PNG (only when explicitly chosen by planner) */}
      {media.overlayUrl && (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          <Img
            src={staticFile(media.overlayUrl)}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "cover",
              opacity: hasVigPulse ? 0.62 + pulseKick * 0.25 : 0.72,
            }}
          />
        </AbsoluteFill>
      )}

      {/* Background music & SFX (muted automatically when merging extracted original soundtrack via FFmpeg) */}
      {!plan?.mute_internal_audio && media.musicUrl && <Audio src={staticFile(media.musicUrl)} volume={musicVol} loop />}

      {!plan?.mute_internal_audio &&
        (media.sfx || []).map((cue: any, idx: number) => (
          <Sequence key={idx} from={Math.max(0, Math.round((cue.at_sec || 0) * fps))}>
            <Audio src={staticFile(cue.url)} volume={0.55} />
          </Sequence>
        ))}
    </>
  );
};
