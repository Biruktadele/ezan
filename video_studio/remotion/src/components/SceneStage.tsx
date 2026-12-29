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

/** Map normalized image coordinates [0..1] into exact rendered CSS object-cover viewport pixels. */
export function mapNormToCoverPx(
  nx: number,
  ny: number,
  mediaW?: number,
  mediaH?: number,
  viewW = 1080,
  viewH = 1920,
  focalX = 0.5,
  focalY = 0.5
): { x: number; y: number } {
  const mw = Number(mediaW || 0);
  const mh = Number(mediaH || 0);
  if (mw <= 0 || mh <= 0) {
    return { x: nx * viewW, y: ny * viewH };
  }
  const scale = Math.max(viewW / mw, viewH / mh);
  const drawW = mw * scale;
  const drawH = mh * scale;
  const offsetX = (viewW - drawW) * Math.max(0, Math.min(1, focalX));
  const offsetY = (viewH - drawH) * Math.max(0, Math.min(1, focalY));
  return {
    x: offsetX + nx * drawW,
    y: offsetY + ny * drawH,
  };
}

/**
 * Anchor-Locked, Object-Centered 3D Orbit Ring & Precision Headlight/Wheel Reticle.
 * Mounted inside the exact Ken Burns / zoom / pan container so it NEVER drifts off the anchor!
 */
export const AnchorOrbitRing: React.FC<{
  anchorOrbit: any;
  mediaWidth?: number;
  mediaHeight?: number;
  focalX?: number;
  focalY?: number;
  trackPoints?: { t: number; x: number; y: number }[];
  sceneStartFrame: number;
  fontFamily: string;
  accentColor: string;
}> = ({
  anchorOrbit,
  mediaWidth,
  mediaHeight,
  focalX = 0.5,
  focalY = 0.5,
  trackPoints,
  sceneStartFrame,
  fontFamily,
  accentColor,
}) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  if (!anchorOrbit || anchorOrbit.enabled !== true) return null;
  const sec = frame / fps;
  const rel = Math.max(0, frame - sceneStartFrame);
  const relSec = rel / fps;

  // Optical-flow tracked point overrides static anchor on moving videos!
  const tracked = sampleTrackPoint(trackPoints, sec);
  const nx = tracked ? tracked.x : Number(anchorOrbit.anchor_x_pct ?? 50) / 100;
  const ny = tracked ? tracked.y : Number(anchorOrbit.anchor_y_pct ?? 50) / 100;
  const pt = mapNormToCoverPx(nx, ny, mediaWidth, mediaHeight, width, height, focalX, focalY);

  const radiusPct = Number(anchorOrbit.radius_pct ?? 16);
  const r = Math.max(64, Math.min(460, (radiusPct / 100) * width));
  const box = Math.round(r * 2.75);
  const cx = box / 2;

  const dir = String(anchorOrbit.direction || "cw").toLowerCase() === "ccw" ? -1 : 1;
  const speedDps = Number(anchorOrbit.speed_dps ?? 48);
  const startDeg = Number(anchorOrbit.start_angle_deg ?? 0);
  const rotDeg = startDeg + dir * speedDps * relSec;

  const tiltX = Number(anchorOrbit.tilt_x_deg ?? 0);
  const tiltY = Number(anchorOrbit.tilt_y_deg ?? 0);
  const showReticle = Boolean(anchorOrbit.show_reticle ?? true);
  const flareColor = String(anchorOrbit.flare_color || accentColor || "#FFFFFF");
  const rawText = String(anchorOrbit.text || "").trim().toUpperCase();
  const ringText = rawText ? `${rawText}  •  ${rawText}  •  ` : "";

  const enter = spring({ frame: rel, fps, config: { mass: 0.55, stiffness: 200, damping: 16 } });
  const enterOp = interpolate(rel, [0, 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const pulse = 0.86 + 0.14 * Math.sin(rel * 0.22);
  const pathId = `ezan-anchor-orbit-${sceneStartFrame}-${Math.round(pt.x)}`;

  return (
    <div
      style={{
        position: "absolute",
        left: pt.x,
        top: pt.y,
        width: box,
        height: box,
        marginLeft: -box / 2,
        marginTop: -box / 2,
        opacity: enterOp,
        perspective: 950,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          width: "100%",
          height: "100%",
          transformStyle: "preserve-3d",
          transform: `scale(${interpolate(enter, [0, 1], [0.65, 1])}) rotateX(${tiltX.toFixed(1)}deg) rotateY(${tiltY.toFixed(1)}deg)`,
        }}
      >
        {/* Glowing core lens flare pinned straight onto the headlight / wheel anchor */}
        {showReticle && (
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: "50%",
              width: Math.round(r * 0.72),
              height: Math.round(r * 0.72),
              transform: `translate(-50%, -50%) scale(${pulse.toFixed(3)})`,
              borderRadius: "50%",
              background: `radial-gradient(circle, ${hexToRgba("#FFFFFF", 0.55)} 0%, ${hexToRgba(flareColor, 0.28)} 35%, rgba(0,0,0,0) 72%)`,
              mixBlendMode: "screen",
            }}
          />
        )}

        {/* Rotating anchor-centered HUD arcs + circular orbiting typography */}
        <svg
          width={box}
          height={box}
          viewBox={`0 0 ${box} ${box}`}
          style={{
            transform: `rotate(${rotDeg.toFixed(2)}deg)`,
            filter: `drop-shadow(0 4px 16px rgba(0,0,0,0.88)) drop-shadow(0 0 14px ${hexToRgba(flareColor, 0.55)})`,
          }}
        >
          <defs>
            <path id={pathId} d={`M ${cx},${cx - r} a ${r},${r} 0 1,1 -0.01,0`} />
          </defs>
          {showReticle && (
            <>
              <circle
                cx={cx}
                cy={cx}
                r={r * 0.80}
                fill="none"
                stroke={flareColor}
                strokeWidth="2.5"
                strokeDasharray="16 14"
                opacity="0.82"
              />
              <circle
                cx={cx}
                cy={cx}
                r={r * 0.56}
                fill="none"
                stroke="#FFFFFF"
                strokeWidth="1.8"
                strokeDasharray="6 18"
                opacity="0.65"
              />
              {/* Precision 4-point pivot crosshair */}
              <line x1={cx - r * 0.24} y1={cx} x2={cx - r * 0.08} y2={cx} stroke="#FFFFFF" strokeWidth="2.5" opacity="0.9" />
              <line x1={cx + r * 0.08} y1={cx} x2={cx + r * 0.24} y2={cx} stroke="#FFFFFF" strokeWidth="2.5" opacity="0.9" />
              <line x1={cx} y1={cx - r * 0.24} x2={cx} y2={cx - r * 0.08} stroke="#FFFFFF" strokeWidth="2.5" opacity="0.9" />
              <line x1={cx} y1={cx + r * 0.08} x2={cx} y2={cx + r * 0.24} stroke="#FFFFFF" strokeWidth="2.5" opacity="0.9" />
            </>
          )}
          {ringText && (
            <text
              fill="#FFFFFF"
              fontFamily={fontFamily}
              fontSize={Math.max(24, Math.min(48, Math.round(r * 0.24)))}
              fontWeight={900}
              letterSpacing="0.16em"
            >
              <textPath href={`#${pathId}`} startOffset="0%">
                {ringText}
              </textPath>
            </text>
          )}
        </svg>
      </div>
    </div>
  );
};

/** Map registered .cube LUT IDs to real-time CSS cinema grades in Remotion. */
export function lutToCssFilter(lutId?: string): string {
  switch ((lutId || "").toLowerCase()) {
    case "lut_moody_dark":
      return "contrast(1.16) brightness(0.84) saturate(0.82)";
    case "lut_cyber_cyan":
      return "contrast(1.14) saturate(1.12) hue-rotate(-6deg)";
    case "lut_teal_orange":
      return "contrast(1.12) saturate(1.18) hue-rotate(-8deg)";
    case "lut_warm_golden":
    case "lut_warm_cinema":
      return "contrast(1.08) sepia(0.20) saturate(1.22) brightness(1.02)";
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
  // Never flash the outro card during a tiny gap mid-timeline: pick the last scene whose start_sec <= sec
  for (let i = scenes.length - 1; i >= 0; i--) {
    if (sec >= (scenes[i]?.start_sec || 0)) {
      return { scene: scenes[i], index: i };
    }
  }
  return { scene: scenes[0], index: 0 };
}

/** Convert #RRGGBB hex to rgba() string safely (falls back to black). */
export function hexToRgba(hex?: string, alpha = 1): string {
  const clean = (hex || "").trim().replace("#", "");
  if (/^[0-9a-fA-F]{6}$/.test(clean)) {
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${alpha})`;
  }
  return `rgba(0,0,0,${alpha})`;
}

export function isVideoPath(url?: string): boolean {
  return /\.(mp4|mov|mkv|webm|avi)$/i.test(url || "");
}

/** Renders an image or frame-synced video clip inside a scene Sequence so OffthreadVideo seeks relative to scene start. */
const SceneMedia: React.FC<{
  url: string;
  isVideo: boolean;
  startFrame: number;
  durationInFrames: number;
  clipStartSec?: number;
  playbackRate?: number;
  muted?: boolean;
  seqKey: string;
  style: React.CSSProperties;
}> = ({ url, isVideo, startFrame, durationInFrames, clipStartSec = 0, playbackRate = 1, muted = false, seqKey, style }) => {
  const { fps } = useVideoConfig();
  if (isVideo) {
    const startFrom = Math.max(0, Math.round(Number(clipStartSec || 0) * fps));
    const rate = Math.max(0.25, Math.min(4, Number(playbackRate || 1)));
    return (
      <Sequence key={seqKey} from={startFrame} durationInFrames={Math.max(1, durationInFrames)} layout="none">
        <OffthreadVideo src={staticFile(url)} startFrom={startFrom} playbackRate={rate} muted={muted} style={style} />
      </Sequence>
    );
  }
  return <Img src={staticFile(url)} style={style} />;
};

/** Interpolate smoothed YOLO track_points ({t, x, y}) at current composition time `sec`. */
function sampleTrackPoint(trackPoints: any[] | undefined, sec: number): { x: number; y: number } | null {
  if (!Array.isArray(trackPoints) || trackPoints.length === 0) return null;
  if (trackPoints.length === 1 || sec <= Number(trackPoints[0].t || 0)) {
    return { x: Number(trackPoints[0].x ?? 0.5), y: Number(trackPoints[0].y ?? 0.5) };
  }
  const last = trackPoints[trackPoints.length - 1];
  if (sec >= Number(last.t || 0)) {
    return { x: Number(last.x ?? 0.5), y: Number(last.y ?? 0.5) };
  }
  for (let i = 0; i < trackPoints.length - 1; i++) {
    const a = trackPoints[i];
    const b = trackPoints[i + 1];
    const ta = Number(a.t || 0);
    const tb = Number(b.t || 0);
    if (sec >= ta && sec <= tb) {
      const f = tb > ta ? (sec - ta) / (tb - ta) : 0;
      return {
        x: Number(a.x ?? 0.5) + (Number(b.x ?? 0.5) - Number(a.x ?? 0.5)) * f,
        y: Number(a.y ?? 0.5) + (Number(b.y ?? 0.5) - Number(a.y ?? 0.5)) * f,
      };
    }
  }
  return null;
}

/** Single-pass global end-of-video shadow fade covering ALL layers (video + text + footer). */
export const GlobalEndShadowFade: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const endFadeSec = Number(plan?.end_shadow_fade_sec || 0);
  if (endFadeSec <= 0.05) return null;
  const totalSec = Number(plan?.duration_sec || 15);
  const totalF = Math.max(fps, Math.round(totalSec * fps));
  const fadeF = Math.max(8, Math.round(endFadeSec * fps));
  const rem = Math.max(0, totalF - frame);
  if (rem >= fadeF) return null;
  const shadowHex = plan?.shadow_hex || "#000000";
  const op = interpolate(rem, [0, fadeF], [0.96, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  return (
    <AbsoluteFill
      style={{
        pointerEvents: "none",
        background: `radial-gradient(ellipse at center, ${hexToRgba(shadowHex, +(op * 0.92).toFixed(3))} 25%, ${hexToRgba(shadowHex, +op.toFixed(3))} 100%)`,
      }}
    />
  );
};

/** Real plan-driven Pro kinetic typography supporting 10 text styles, 7 reveals, & YOLO motion tracking. */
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
  placement?: "center" | "lower" | "upper";
  textReveal?: "typewriter_bar" | "spring_pop" | "fade" | "instant" | "mask_wipe" | "word_bounce" | "letter_track";
  trackPoints?: { t: number; x: number; y: number }[];
  spatial?: {
    surface_type?: string;
    text_x_pct?: number;
    text_y_pct?: number;
    rotate_x_deg?: number;
    rotate_y_deg?: number;
    rotate_z_deg?: number;
    orbit_x_pct?: number;
    orbit_y_pct?: number;
    orbit_radius_pct?: number;
  };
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
  textReveal = "typewriter_bar",
  trackPoints,
  spatial,
  fontSize,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const rel = Math.max(0, frame - sceneStartFrame);
  const clean = (text || "").trim();
  if (!clean || styleMode === "none") return null;

  // Motion-tracked anchor wrapper (YOLO track_points take priority; otherwise Cloud Gemini surface negative-space anchor!)
  const tracked = sampleTrackPoint(trackPoints, sec);
  const hasSpatialAnchor =
    !tracked &&
    spatial &&
    typeof spatial.text_x_pct === "number" &&
    typeof spatial.text_y_pct === "number";
  const wrapTracked = (node: React.ReactNode): React.ReactNode => {
    if (tracked) {
      return (
        <div
          style={{
            position: "absolute",
            left: `${(tracked.x * 100).toFixed(2)}%`,
            top: `${(tracked.y * 100).toFixed(2)}%`,
            transform: "translate(-50%, -115%)",
            pointerEvents: "none",
          }}
        >
          {node}
        </div>
      );
    }
    if (hasSpatialAnchor && styleMode !== "circular_orbit") {
      // Keep behind-subject ghost_outline centered behind the hero cutout so it peeks past both edges cleanly.
      const sx = styleMode === "ghost_outline" ? 50 : Math.max(28, Math.min(72, spatial!.text_x_pct!));
      const sy = styleMode === "ghost_outline" ? 44 : Math.max(18, Math.min(78, spatial!.text_y_pct!));
      return (
        <div
          style={{
            position: "absolute",
            left: `${sx.toFixed(1)}%`,
            top: `${sy.toFixed(1)}%`,
            maxWidth: styleMode === "ghost_outline" ? "100%" : "68%",
            transform: "translate(-50%, -50%)",
            pointerEvents: "none",
          }}
        >
          {node}
        </div>
      );
    }
    return node;
  };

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

  // Shared reveal helpers for mask_wipe, word_bounce & letter_track
  const isMaskWipe = textReveal === "mask_wipe";
  const isLetterTrack = textReveal === "letter_track";
  const isWordBounce = textReveal === "word_bounce";
  const maskPct = isMaskWipe
    ? interpolate(rel, [0, 12], [100, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) })
    : 0;
  const trackEm = isLetterTrack
    ? interpolate(rel, [0, 14], [0.38, 0.03], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) })
    : 0.03;
  const trackBlur = isLetterTrack
    ? interpolate(rel, [0, 11], [8, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) })
    : 0;

  if (styleMode === "kinetic_tilt") {
    const enter = spring({ frame: rel, fps, config: { mass: 0.48, stiffness: 280, damping: 16, overshootClamping: false } });
    const smearPx = textReveal === "instant" ? 0 : interpolate(rel, [0, 8], [12, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
    const targetTilt = typeof spatial?.rotate_z_deg === "number" ? spatial.rotate_z_deg : -5;
    const tiltDeg = interpolate(enter, [0, 1], [targetTilt - 7, targetTilt], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    return wrapTracked(
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          transform: `rotate(${tiltDeg.toFixed(2)}deg) scale(${interpolate(enter, [0, 1], [1.28, 1])})`,
          filter: smearPx > 0.2 ? `blur(${smearPx.toFixed(1)}px)` : undefined,
          clipPath: isMaskWipe ? `inset(0 ${maskPct.toFixed(1)}% 0 0)` : undefined,
          padding: "0 42px",
          textAlign: "center",
        }}
      >
        {rawLines.map((line, li) => {
          const isAccentLine = li === rawLines.length - 1 && accentLastWord;
          const ws = line.split(/\s+/).filter(Boolean);
          return (
            <div
              key={li}
              style={{
                display: "flex",
                gap: 14,
                justifyContent: "center",
                fontFamily,
                fontSize: Math.round(baseSize * (isAccentLine ? 1.16 : 0.96)),
                fontWeight: 900,
                lineHeight: 0.92,
                letterSpacing: `${trackEm.toFixed(3)}em`,
                textTransform: "uppercase",
                color: isAccentLine ? accentColor : "#FFFFFF",
                textShadow: isAccentLine
                  ? `0 12px 34px ${accentColor}99, 0 6px 20px rgba(0,0,0,0.88)`
                  : "0 10px 28px rgba(0,0,0,0.9)",
              }}
            >
              {ws.map((wd, wi) => {
                const bSp = isWordBounce
                  ? spring({ frame: Math.max(0, rel - (li * 4 + wi * 3)), fps, config: { mass: 0.45, stiffness: 260, damping: 10 } })
                  : 1;
                return (
                  <span
                    key={wi}
                    style={{
                      display: "inline-block",
                      transform: isWordBounce ? `translateY(${interpolate(bSp, [0, 1], [-36, 0])}px) scale(${interpolate(bSp, [0, 1], [0.7, 1])})` : undefined,
                    }}
                  >
                    {wd}
                  </span>
                );
              })}
            </div>
          );
        })}
      </div>
    );
  }

  if (styleMode === "circular_orbit") {
    const ringText = `${rawLines.join(" ").toUpperCase()}  •  ${rawLines.join(" ").toUpperCase()}  •  `;
    const rotDeg = (frame * 1.15) % 360;
    const enter = spring({ frame: rel, fps, config: { mass: 0.65, stiffness: 170, damping: 18 } });
    const orbitRadiusPct = typeof spatial?.orbit_radius_pct === "number" ? spatial.orbit_radius_pct : 28;
    const ringSize = Math.round(Math.max(640, Math.min(860, (orbitRadiusPct / 100) * 1080 * 2.4)));
    const r = ringSize * 0.40;
    const cx = ringSize / 2;
    const ox = typeof spatial?.orbit_x_pct === "number" ? spatial.orbit_x_pct : 50;
    const oy = typeof spatial?.orbit_y_pct === "number" ? spatial.orbit_y_pct : 50;
    const pathId = `ezan-orbit-${sceneStartFrame}`;
    return (
      <div
        style={{
          position: "absolute",
          left: `${ox.toFixed(1)}%`,
          top: `${oy.toFixed(1)}%`,
          width: ringSize,
          height: ringSize,
          marginLeft: -ringSize / 2,
          marginTop: -ringSize / 2,
          opacity: textReveal === "instant" ? 1 : interpolate(rel, [0, 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
          transform: `scale(${interpolate(enter, [0, 1], [0.76, 1])}) rotate(${rotDeg.toFixed(2)}deg)`,
          pointerEvents: "none",
          filter: `drop-shadow(0 6px 22px rgba(0,0,0,0.85)) drop-shadow(0 0 18px ${accentColor}55)`,
        }}
      >
        <svg width={ringSize} height={ringSize} viewBox={`0 0 ${ringSize} ${ringSize}`}>
          <defs>
            <path id={pathId} d={`M ${cx},${cx - r} a ${r},${r} 0 1,1 -0.01,0`} />
          </defs>
          <text
            fill="#FFFFFF"
            fontFamily={fontFamily}
            fontSize={Math.round(baseSize * 0.56)}
            fontWeight={800}
            letterSpacing="0.16em"
          >
            <textPath href={`#${pathId}`} startOffset="0%">
              {ringText}
            </textPath>
          </text>
          <circle cx={cx} cy={cx} r={r * 0.80} fill="none" stroke={accentColor} strokeWidth="2.5" strokeDasharray="10 14" opacity="0.72" />
        </svg>
      </div>
    );
  }

  if (styleMode === "perspective_3d") {
    const sp = spring({ frame: rel, fps, config: { mass: 0.7, stiffness: 150, damping: 16 } });
    const targetRx = typeof spatial?.rotate_x_deg === "number" ? spatial.rotate_x_deg : 8;
    const targetRy = typeof spatial?.rotate_y_deg === "number" ? spatial.rotate_y_deg : 6;
    const targetRz = typeof spatial?.rotate_z_deg === "number" ? spatial.rotate_z_deg : 0;
    const rotX = interpolate(sp, [0, 1], [targetRx + 24, targetRx]);
    const rotY = interpolate(sp, [0, 1], [targetRy - 20, targetRy]) + Math.sin(frame / 18) * 2.5;
    const tz = interpolate(sp, [0, 1], [-80, 40]);
    return wrapTracked(
      <div
        style={{
          perspective: 920,
          padding: "0 46px",
          clipPath: isMaskWipe ? `inset(0 ${maskPct.toFixed(1)}% 0 0)` : undefined,
        }}
      >
        <div
          style={{
            transform: `rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) rotateZ(${targetRz.toFixed(2)}deg) translateZ(${tz.toFixed(1)}px)`,
            transformStyle: "preserve-3d",
            textAlign: "center",
            fontFamily,
            fontSize: Math.round(baseSize * 1.12),
            fontWeight: 900,
            lineHeight: 0.96,
            textTransform: "uppercase",
            letterSpacing: `${trackEm.toFixed(3)}em`,
            filter: trackBlur > 0.2 ? `blur(${trackBlur.toFixed(1)}px)` : undefined,
          }}
        >
          {rawLines.map((line, li) => {
            const isAcc = li === rawLines.length - 1 && accentLastWord;
            return (
              <div
                key={li}
                style={{
                  color: isAcc ? accentColor : "#FFFFFF",
                  textShadow: `0 6px 0 rgba(0,0,0,0.45), 0 14px 28px rgba(0,0,0,0.85), 0 0 28px ${isAcc ? accentColor : "#FFFFFF"}44`,
                }}
              >
                {line}
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  if (styleMode === "ghost_outline") {
    const slideX = interpolate(rel, [0, 90], [28, -28], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    return wrapTracked(
      <div
        style={{
          fontFamily,
          fontSize: Math.round(baseSize * 1.95),
          fontWeight: 900,
          lineHeight: 0.86,
          textAlign: "center",
          textTransform: "uppercase",
          letterSpacing: "0.04em",
          color: "transparent",
          WebkitTextStroke: `3.5px ${hexToRgba("#FFFFFF", 0.46)}`,
          transform: `translateX(${slideX.toFixed(1)}px)`,
          whiteSpace: "nowrap",
          pointerEvents: "none",
        }}
      >
        {rawLines.map((line, li) => (
          <div key={li}>{line}</div>
        ))}
      </div>
    );
  }

  if (styleMode === "neon_glow") {
    const flicker = 0.88 + 0.12 * Math.sin(frame * 0.7);
    return wrapTracked(
      <div
        style={{
          fontFamily,
          fontSize: Math.round(baseSize * 1.04),
          fontWeight: 900,
          lineHeight: 0.98,
          textAlign: "center",
          textTransform: "uppercase",
          color: "#FFFFFF",
          opacity: flicker,
          letterSpacing: `${trackEm.toFixed(3)}em`,
          textShadow: `0 0 8px #FFFFFF, 0 0 18px ${accentColor}, 0 0 38px ${accentColor}, 0 0 64px ${accentColor}aa`,
          padding: "0 48px",
        }}
      >
        {rawLines.map((line, li) => (
          <div key={li}>{line}</div>
        ))}
      </div>
    );
  }

  if (styleMode === "boxed_editorial") {
    let cursor = 2;
    return wrapTracked(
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
              opacity:
                textReveal === "instant"
                  ? 1
                  : interpolate(rel, [0, 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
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
          // Auto-scale long editorial lines cleanly so bars stay crisp on a single line inside 1080px
          const lineFontSize =
            line.length > 22
              ? Math.round(baseSize * 0.68)
              : line.length > 17
              ? Math.round(baseSize * 0.80)
              : line.length > 13
              ? Math.round(baseSize * 0.90)
              : baseSize;
          // Group lead words into one white bar on multi-word final line so punch word pops cleanly in red!
          const tokens: { text: string; isAccent: boolean }[] = [];
          if (isFinalLine && accentLastWord && words.length >= 2) {
            tokens.push({ text: words.slice(0, -1).join(" "), isAccent: false });
            tokens.push({ text: words[words.length - 1], isAccent: true });
          } else {
            tokens.push({ text: line, isAccent: isFinalLine && accentLastWord && words.length === 1 });
          }
          return (
            <div key={li} style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "nowrap", maxWidth: "100%" }}>
              {tokens.map((tok, ti) => {
                const start = cursor;
                cursor += textReveal === "instant" ? 0 : 11;
                const lr = rel - start;
                if (lr < 0 && textReveal !== "instant") return null;
                const isInstant = textReveal === "instant";
                const isFade = textReveal === "fade";
                const isSpringPop = textReveal === "spring_pop";
                const sp = spring({
                  frame: Math.max(0, lr),
                  fps,
                  config: { mass: 0.55, stiffness: 250, damping: 19, overshootClamping: true },
                });
                const revealPct =
                  textReveal === "typewriter_bar"
                    ? interpolate(lr, [0, 9], [0, 100], {
                        extrapolateLeft: "clamp",
                        extrapolateRight: "clamp",
                        easing: Easing.out(Easing.cubic),
                      })
                    : 100;
                const chars =
                  textReveal === "typewriter_bar"
                    ? Math.max(1, Math.ceil((tok.text.length * Math.min(lr + 1, 9)) / 9))
                    : tok.text.length;
                const tokOpacity = isInstant
                  ? 1
                  : isFade
                  ? interpolate(lr, [0, 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
                  : 1;
                const ty =
                  isInstant || isFade
                    ? 0
                    : interpolate(sp, [0, 1], [isSpringPop ? 20 : 14, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
                const sc =
                  isInstant || isFade
                    ? 1
                    : interpolate(sp, [0, 1], [isSpringPop ? 0.84 : 0.94, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
                return (
                  <span
                    key={ti}
                    style={{
                      display: "inline-block",
                      backgroundColor: tok.isAccent ? accentColor : barBgColor,
                      color: tok.isAccent ? "#FFFFFF" : barTextColor,
                      fontFamily,
                      fontSize: lineFontSize,
                      fontWeight: 900,
                      lineHeight: 1.0,
                      letterSpacing: "0.02em",
                      textTransform: "uppercase",
                      whiteSpace: "nowrap",
                      padding: "8px 18px 6px 18px",
                      opacity: tokOpacity,
                      clipPath: revealPct < 100 ? `inset(0 ${Math.max(0, 100 - revealPct)}% 0 0)` : undefined,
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
    const isInstant = textReveal === "instant";
    const isFade = textReveal === "fade";
    const enter = spring({ frame: rel, fps, config: { mass: 0.5, stiffness: 260, damping: 18, overshootClamping: true } });
    const glitchActive = !isInstant && !isFade && rel < 10;
    const dx = glitchActive ? Math.sin(rel * 4.5) * (10 - rel) * 1.1 : 0;
    const op = isInstant ? 1 : interpolate(rel, [0, isFade ? 10 : 6], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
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
          transform: isInstant || isFade ? undefined : `translateX(${dx}px) scale(${interpolate(enter, [0, 1], [1.14, 1])})`,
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
    const isInstant = textReveal === "instant";
    const isFade = textReveal === "fade";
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
          opacity: isInstant ? 1 : interpolate(rel, [0, isFade ? 12 : 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
          transform: isInstant || isFade ? undefined : `translateY(${interpolate(enter, [0, 1], [22, 0])}px)`,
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
  const isInstant = textReveal === "instant";
  const isFade = textReveal === "fade";
  const enter = spring({ frame: rel, fps, config: { mass: 0.65, stiffness: 170, damping: 18, overshootClamping: true } });
  return (
    <div
      style={{
        background: placement === "lower" ? "rgba(2, 8, 18, 0.72)" : placement === "upper" ? "rgba(2, 8, 18, 0.58)" : "rgba(2, 8, 18, 0.56)",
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
        opacity: isInstant ? 1 : interpolate(rel, [0, isFade ? 12 : 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
        transform: isInstant || isFade ? undefined : `translateY(${interpolate(enter, [0, 1], [14, 0])}px)`,
        textShadow: "0 2px 12px rgba(0,0,0,0.6)",
      }}
    >
      {rawLines.join(" ")}
    </div>
  );
};

export const SceneStage: React.FC<{ plan: any; behindTextNode?: React.ReactNode }> = ({ plan, behindTextNode }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const fontFamily = usePlanFont(plan?.media?.fontUrl);
  const sec = frame / fps;
  const media = plan?.media || {};
  const fxRefs: string[] = Array.isArray(plan?.community_template_refs) ? plan.community_template_refs : [];
  const hasZoomPulse = fxRefs.includes("zoom-pulse");
  const hasZoomThroughFx = fxRefs.includes("zoom-through");
  const hasVigPulse = fxRefs.includes("vignette-pulse");
  const hasShakeFx = fxRefs.includes("camera-shake");
  const hasFilmGrain = fxRefs.includes("film-grain");
  const hasDof = fxRefs.includes("depth-of-field");
  const hasChromaSplit = fxRefs.includes("chromatic-split");
  const cssGrade = lutToCssFilter(plan?.lut_asset_id);
  const accent = plan?.accent_color || "#00E5FF";

  const { scene: active, index: activeIdx } = getActiveScene(plan, sec);
  const musicVol = plan?.has_voiceover ? 0.24 : 0.86;
  const shadowHex = plan?.shadow_hex || "#000000";
  const muteVideo = Boolean(plan?.mute_internal_audio);

  // Beat-synced pulse driven by REAL OpenCV/audio boom_hits_sec (fallback 128 BPM metronome)
  const boomHits: number[] = Array.isArray(plan?.boom_hits_sec) ? plan.boom_hits_sec : [];
  let pulseKick = 0;
  if (boomHits.length > 0) {
    let bestDt = 99;
    for (const h of boomHits) {
      const dt = sec - h;
      if (dt >= 0 && dt < bestDt) bestDt = dt;
    }
    if (bestDt < 0.45) {
      pulseKick = Math.exp(-bestDt * 7.5);
    }
  } else {
    const beatPhase = (sec * (128 / 60)) % 1;
    pulseKick = Math.exp(-beatPhase * 6.5);
  }
  const beatScaleBoost = hasZoomThroughFx
    ? 1 + pulseKick * 0.055
    : hasZoomPulse
    ? 1 + pulseKick * 0.022
    : 1;
  const shakeX = hasShakeFx && pulseKick > 0.28 ? Math.sin(frame * 13.7) * pulseKick * 12 : 0;
  const shakeY = hasShakeFx && pulseKick > 0.28 ? Math.cos(frame * 17.3) * pulseKick * 8 : 0;
  const shakeRot = hasShakeFx && pulseKick > 0.28 ? Math.sin(frame * 11.1) * pulseKick * 1.1 : 0;

  let visualNode: React.ReactNode = null;
  let transitionOverlay: React.ReactNode = null;

  if (active) {
    const startF = Math.round((active.start_sec || 0) * fps);
    const endF = Math.max(startF + 1, Math.round((active.end_sec || 3) * fps));
    const sceneDurF = Math.max(1, endF - startF);
    const localF = Math.max(0, frame - startF);
    const remain = Math.max(0, endF - frame);
    const rawProgress = Math.max(0, Math.min(1, localF / (endF - startF)));
    const eased = Easing.inOut(Easing.cubic)(rawProgress);
    const transition: string = active.transition || "dissolve";
    const layout: string = active.layout || "full";
    const scenesList: any[] = Array.isArray(plan?.scenes) ? plan.scenes : [];
    const isFinalScene = scenesList.length > 0 && activeIdx === scenesList.length - 1;
    const hasGlobalEndFade = Number(plan?.end_shadow_fade_sec || 0) > 0.05;

    // Unified transition math (applied to scene wrapper so ALL 4 layouts respond identically)
    let sceneOpacity = 1;
    let sceneTx = 0;
    let sceneRot = 0;
    let zoomEntry = 1;
    let entryBlurPx = 0;
    let portalClip = "";
    const transitionOut: string = active.transition_out || "none";
    const sceneShadowFadeSec = Number(active.shadow_fade_sec || 0);
    const outFadeFrames = sceneShadowFadeSec > 0 ? Math.max(8, Math.round(sceneShadowFadeSec * fps)) : 18;
    let exitShadowOpacity = 0;
    let exitOverlay: React.ReactNode = null;

    if (transition === "dissolve") {
      sceneOpacity = interpolate(localF, [0, 7], [0.22, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    } else if (transition === "fade_from_black") {
      sceneOpacity = interpolate(localF, [0, 12], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    } else if (transition === "slide_left") {
      const sp = spring({ frame: localF, fps, config: { mass: 0.6, stiffness: 210, damping: 20, overshootClamping: true } });
      sceneTx = interpolate(sp, [0, 1], [14, 0]);
    } else if (transition === "whip_pan") {
      sceneTx = interpolate(localF, [0, 8], [26, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
      entryBlurPx = interpolate(localF, [0, 7], [14, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
    } else if (transition === "camera_shake_cut" && localF < 10) {
      const decay = 1 - localF / 10;
      sceneTx = Math.sin(localF * 11.3) * 2.2 * decay;
      sceneRot = Math.cos(localF * 9.7) * 1.9 * decay;
    } else if (transition === "circle_portal") {
      const pcx = typeof active?.spatial?.orbit_x_pct === "number" ? active.spatial.orbit_x_pct : 50;
      const pcy = typeof active?.spatial?.orbit_y_pct === "number" ? active.spatial.orbit_y_pct : 50;
      const rad = interpolate(localF, [0, 14], [10, 155], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
      if (rad < 154) portalClip = `circle(${rad.toFixed(1)}% at ${pcx.toFixed(1)}% ${pcy.toFixed(1)}%)`;
    } else if (transition === "zoom_through") {
      zoomEntry = interpolate(localF, [0, 10], [0.58, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
      entryBlurPx = interpolate(localF, [0, 9], [12, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
    } else if (transition === "zoom_blur") {
      zoomEntry = interpolate(localF, [0, 9], [1.18, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.out(Easing.cubic),
      });
      entryBlurPx = interpolate(localF, [0, 9], [10, 0], {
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

    // Per-scene transition OUT (all schema values handled; skip shadow fade on final scene when GlobalEndShadowFade runs)
    if (transitionOut === "dissolve" && remain < 8) {
      const fout = interpolate(remain, [0, 8], [0.18, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
      sceneOpacity = Math.min(sceneOpacity, fout);
    } else if (transitionOut === "flash_white" && remain < 6) {
      exitOverlay = (
        <AbsoluteFill
          style={{
            backgroundColor: "#FFFFFF",
            opacity: interpolate(remain, [0, 6], [0.78, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
            pointerEvents: "none",
          }}
        />
      );
    } else if (transitionOut === "flash_cream" && remain < 10) {
      const slidePct = interpolate(remain, [0, 10], [0, 100], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.out(Easing.cubic),
      });
      exitOverlay = (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: `-${slidePct}%`,
            height: "100%",
            backgroundColor: "#EFECE1",
            opacity: interpolate(remain, [0, 10], [0.92, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
            pointerEvents: "none",
          }}
        />
      );
    } else if (transitionOut === "circle_portal" && remain < 12) {
      const pcx = typeof active?.spatial?.orbit_x_pct === "number" ? active.spatial.orbit_x_pct : 50;
      const pcy = typeof active?.spatial?.orbit_y_pct === "number" ? active.spatial.orbit_y_pct : 50;
      const rad = interpolate(remain, [0, 12], [0, 155], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.in(Easing.cubic) });
      portalClip = `circle(${rad.toFixed(1)}% at ${pcx.toFixed(1)}% ${pcy.toFixed(1)}%)`;
    } else if (transitionOut === "zoom_through" && remain < 10) {
      zoomEntry *= interpolate(remain, [0, 10], [2.1, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.in(Easing.cubic) });
      entryBlurPx = Math.max(entryBlurPx, interpolate(remain, [0, 10], [10, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
    } else if (transitionOut === "whip_pan" && remain < 8) {
      sceneTx += interpolate(remain, [0, 8], [-28, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.in(Easing.cubic) });
      entryBlurPx = Math.max(entryBlurPx, interpolate(remain, [0, 8], [14, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
    } else if ((transitionOut === "fade_to_black" || transitionOut === "shadow_fade") && !(isFinalScene && hasGlobalEndFade)) {
      if (remain < outFadeFrames) {
        exitShadowOpacity = interpolate(remain, [0, outFadeFrames], [transitionOut === "shadow_fade" ? 0.96 : 1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
          easing: Easing.out(Easing.cubic),
        });
      }
    }

    const sceneBg = active.bg_color || plan?.background_hex || "#000000";
    const sceneGlow = active.glow_color || plan?.glow_hex || "#0E3E4A";
    const showGhost = Boolean(active.ghost_echo);
    const vigAmt = Number(active.vignette_strength ?? plan?.global_vignette ?? 0.55);
    const useCssVignette = vigAmt > 0.05 && plan?.overlay_asset_id !== "overlay_vignette";
    const vigBase = Math.min(0.88, vigAmt * 0.92);
    const vigAlpha = hasVigPulse ? Math.min(0.95, vigBase + pulseKick * 0.14) : vigBase;
    const effectiveFilter = cssGrade;
    const baseRate = Math.max(0.25, Math.min(4, Number(active.playback_rate || 1)));
    const rampMode: string = active.speed_ramp || "none";
    const effectivePlaybackRate =
      rampMode === "fast_to_slow"
        ? baseRate * interpolate(rawProgress, [0, 1], [1.8, 0.45])
        : rampMode === "slow_to_fast"
        ? baseRate * interpolate(rawProgress, [0, 1], [0.45, 1.8])
        : rampMode === "beat_punch"
        ? baseRate * (1 + pulseKick * 0.85)
        : baseRate;
    const objPos = `${(Number(active.focal_x ?? 0.5) * 100).toFixed(1)}% ${(Number(active.focal_y ?? 0.5) * 100).toFixed(1)}%`;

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
        <AbsoluteFill style={{ backgroundColor: "#000000" }}>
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
                  <SceneMedia
                    url={pUrl}
                    isVideo={isVideoPath(pUrl)}
                    startFrame={startF}
                    durationInFrames={sceneDurF}
                    clipStartSec={active.clip_start_sec}
                    muted={muteVideo}
                    seqKey={`split-${activeIdx}-${pi}-${pUrl}`}
                    style={{
                      width: "100%",
                      height: "100%",
                      objectFit: "cover",
                      transform: `scale(${kbScale * beatScaleBoost})`,
                      filter: effectiveFilter,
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
              opacity: Boolean((active?.caption || "").trim()) && active?.text_style !== "none" ? 0.30 : 0.48,
              boxShadow: "0 30px 90px rgba(0,0,0,0.85)",
            }}
          >
            <SceneMedia
              url={active.publicUrl}
              isVideo={isVideoPath(active.publicUrl)}
              startFrame={startF}
              durationInFrames={sceneDurF}
              clipStartSec={active.clip_start_sec}
              muted={muteVideo}
              seqKey={`phone-${activeIdx}-${active.publicUrl}`}
              style={{ width: "100%", height: "100%", objectFit: "cover", filter: effectiveFilter }}
            />
          </div>
        </AbsoluteFill>
      );
    } else if (active.publicUrl) {
      const bgMode: string = active.bg_mode || "original";
      const bgFilter =
        bgMode === "dimmed_blur"
          ? `${effectiveFilter} blur(14px) brightness(0.45) saturate(0.75)`
          : effectiveFilter;
      const mStyle: React.CSSProperties = {
        width: "100%",
        height: "100%",
        objectFit: "cover",
        objectPosition: objPos,
        transform: `scale(${kbScale * beatScaleBoost}) translateX(${kbTx}%)`,
        filter: bgFilter,
      };
      visualNode = (
        <AbsoluteFill style={{ overflow: "hidden", backgroundColor: sceneBg || "#040912" }}>
          {bgMode === "dark_studio" ? (
            <AbsoluteFill
              style={{
                background: `radial-gradient(ellipse at 50% 42%, ${hexToRgba(sceneGlow || "#162436", 0.9)} 0%, #05070B 78%)`,
              }}
            />
          ) : bgMode === "solid_color" ? (
            <AbsoluteFill style={{ backgroundColor: sceneBg || "#05070B" }} />
          ) : (
            <SceneMedia
              url={active.publicUrl}
              isVideo={active.kind === "video" || isVideoPath(active.publicUrl)}
              startFrame={startF}
              durationInFrames={sceneDurF}
              clipStartSec={active.clip_start_sec}
              playbackRate={effectivePlaybackRate}
              muted={muteVideo}
              seqKey={`full-${activeIdx}-${active.publicUrl}`}
              style={mStyle}
            />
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

    // Wrap visualNode uniformly so all transitions + camera shake + depth text + 2.5D car parallax + extracted components + anchor-locked orbit work cleanly!
    if (visualNode) {
      const transforms: string[] = [];
      if (Math.abs(zoomEntry - 1) > 0.001) transforms.push(`scale(${zoomEntry.toFixed(4)})`);
      if (Math.abs(sceneTx) > 0.01) transforms.push(`translateX(${sceneTx.toFixed(2)}%)`);
      if (Math.abs(shakeX) > 0.1 || Math.abs(shakeY) > 0.1) transforms.push(`translate(${shakeX.toFixed(1)}px, ${shakeY.toFixed(1)}px)`);
      if (Math.abs(sceneRot + shakeRot) > 0.05) transforms.push(`rotate(${(sceneRot + shakeRot).toFixed(2)}deg)`);

      const pDepth = Math.max(0, Math.min(1, Number(active.parallax_depth || 0)));
      const fg3d: string = active.fg_3d_mode || "none";
      const has3dFg = fg3d !== "none" || pDepth > 0.01;
      const fgPopSp = spring({ frame: localF, fps, config: { mass: 0.85, stiffness: 120, damping: 16 } });
      const fgScaleExtra =
        fg3d === "pop_float"
          ? 1 + pDepth * 0.08 * fgPopSp
          : fg3d === "camera_orbit"
          ? 1 + pDepth * 0.07
          : fg3d === "tilt_card"
          ? 1 + pDepth * 0.06
          : 1 + pDepth * 0.05;
      const fgRotY =
        fg3d === "camera_orbit"
          ? interpolate(rawProgress, [0, 1], [-10 * (0.4 + pDepth), 10 * (0.4 + pDepth)])
          : fg3d === "tilt_card"
          ? interpolate(fgPopSp, [0, 1], [-14, -5])
          : 0;
      const fgRotX =
        fg3d === "camera_orbit"
          ? Math.sin(rawProgress * Math.PI * 2) * 3.5 * (0.4 + pDepth)
          : fg3d === "tilt_card"
          ? interpolate(fgPopSp, [0, 1], [10, 4])
          : 0;
      const fgFloatY = fg3d === "pop_float" ? Math.sin(localF / 16) * 8 * (0.5 + pDepth) : 0;
      const fgParallaxTx = kbTx * (1 + pDepth * 0.9);
      const compLayers: any[] = Array.isArray(active.component_layers) ? active.component_layers : [];
      const hasAnchorOrbit = Boolean(active.anchor_orbit && active.anchor_orbit.enabled === true);

      // Shared transform for exact 1:1 registration between base scene, fg cutout, component layers, and anchor-locked orbit!
      const sharedMediaTransform = `scale(${(kbScale * beatScaleBoost).toFixed(4)}) translateX(${kbTx.toFixed(3)}%)`;
      const fgTransform = has3dFg
        ? `perspective(1100px) scale(${(kbScale * beatScaleBoost * fgScaleExtra).toFixed(4)}) translateX(${fgParallaxTx.toFixed(3)}%) translateY(${fgFloatY.toFixed(1)}px) rotateX(${fgRotX.toFixed(2)}deg) rotateY(${fgRotY.toFixed(2)}deg)`
        : sharedMediaTransform;

      visualNode = (
        <AbsoluteFill
          style={{
            overflow: "hidden",
            opacity: sceneOpacity,
            clipPath: portalClip || undefined,
            transform: transforms.length ? transforms.join(" ") : undefined,
            filter: entryBlurPx > 0.2 ? `blur(${entryBlurPx.toFixed(1)}px)` : undefined,
          }}
        >
          {visualNode}
          {active.fgPublicUrl && behindTextNode && (
            <AbsoluteFill style={{ pointerEvents: "none" }}>{behindTextNode}</AbsoluteFill>
          )}
          {active.fgPublicUrl && (
            <Img
              src={staticFile(active.fgPublicUrl)}
              style={{
                position: "absolute",
                inset: 0,
                width: "100%",
                height: "100%",
                objectFit: "cover",
                objectPosition: objPos,
                transform: fgTransform,
                filter: has3dFg
                  ? `${effectiveFilter} drop-shadow(0 28px 46px rgba(0,0,0,0.68))`
                  : effectiveFilter,
                pointerEvents: "none",
              }}
            />
          )}

          {/* Independent extracted component layers (e.g. headlight glow pop, spinning wheel, floating logo) */}
          {compLayers.length > 0 && (
            <AbsoluteFill
              style={{
                transform: has3dFg ? fgTransform : sharedMediaTransform,
                transformOrigin: "50% 50%",
                pointerEvents: "none",
              }}
            >
              {compLayers.map((comp: any, ci: number) => {
                if (!comp?.publicUrl) return null;
                const pt = mapNormToCoverPx(
                  Number(comp.anchor_x_pct ?? 50) / 100,
                  Number(comp.anchor_y_pct ?? 50) / 100,
                  active.mediaWidth,
                  active.mediaHeight,
                  width,
                  height,
                  Number(active.focal_x ?? 0.5),
                  Number(active.focal_y ?? 0.5)
                );
                const cMode = String(comp.mode || "pop_3d").toLowerCase();
                const cSp = spring({ frame: Math.max(0, localF - ci * 5), fps, config: { mass: 0.6, stiffness: 180, damping: 14 } });
                const popSc = interpolate(cSp, [0, 1], [1, Number(comp.pop_scale ?? 1.18)]);
                const spinDeg = cMode === "spin" ? localF * Number(comp.speed_dps ?? 3.5) : 0;
                const floatY = cMode === "float" ? Math.sin(localF / 12 + ci) * 10 : 0;
                const glowCol = String(comp.glow_color || accent);
                const glowAmt = cMode === "glow_pulse" ? 18 + 18 * Math.abs(Math.sin(localF * 0.18)) : 20;
                return (
                  <Img
                    key={ci}
                    src={staticFile(comp.publicUrl)}
                    style={{
                      position: "absolute",
                      inset: 0,
                      width: "100%",
                      height: "100%",
                      objectFit: "cover",
                      objectPosition: objPos,
                      transformOrigin: `${pt.x.toFixed(1)}px ${pt.y.toFixed(1)}px`,
                      transform: `perspective(900px) translateY(${floatY.toFixed(1)}px) scale(${popSc.toFixed(3)}) rotate(${spinDeg.toFixed(2)}deg) rotateX(${Number(comp.rotate_x_deg ?? 0).toFixed(1)}deg) rotateY(${Number(comp.rotate_y_deg ?? 0).toFixed(1)}deg)`,
                      filter: `drop-shadow(0 0 ${glowAmt.toFixed(0)}px ${hexToRgba(glowCol, 0.72)}) drop-shadow(0 12px 24px rgba(0,0,0,0.65))`,
                      pointerEvents: "none",
                    }}
                  />
                );
              })}
            </AbsoluteFill>
          )}

          {/* Anchor-locked, object-centered 3D circular typography & reticle (rotates around EXACT headlight/wheel pivot with zero drift!) */}
          {hasAnchorOrbit && (
            <AbsoluteFill
              style={{
                transform: has3dFg ? fgTransform : sharedMediaTransform,
                transformOrigin: "50% 50%",
                pointerEvents: "none",
              }}
            >
              <AnchorOrbitRing
                anchorOrbit={active.anchor_orbit}
                mediaWidth={active.mediaWidth}
                mediaHeight={active.mediaHeight}
                focalX={Number(active.focal_x ?? 0.5)}
                focalY={Number(active.focal_y ?? 0.5)}
                trackPoints={active.track_points}
                sceneStartFrame={startF}
                fontFamily={fontFamily}
                accentColor={accent}
              />
            </AbsoluteFill>
          )}
        </AbsoluteFill>
      );
    }

    // Per-scene OpenCV-measured radial vignette shadow (skipped when overlay_vignette PNG is active) + transition-out fade
    const shadowOverlay = (
      <>
        {useCssVignette && (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              background: `radial-gradient(ellipse at center, ${hexToRgba(shadowHex, 0)} 42%, ${hexToRgba(shadowHex, +vigAlpha.toFixed(3))} 100%)`,
            }}
          />
        )}
        {exitShadowOpacity > 0.01 && (
          <AbsoluteFill
            style={{
              pointerEvents: "none",
              background: `radial-gradient(ellipse at center, ${hexToRgba(shadowHex, +(exitShadowOpacity * 0.92).toFixed(3))} 25%, ${hexToRgba(shadowHex, +exitShadowOpacity.toFixed(3))} 100%)`,
            }}
          />
        )}
      </>
    );
    transitionOverlay = (
      <>
        {transitionOverlay}
        {exitOverlay}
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

      {/* Shallow Depth-of-Field edge blur ring (when FX includes depth-of-field) */}
      {hasDof && (
        <AbsoluteFill
          style={{
            pointerEvents: "none",
            backdropFilter: "blur(5px)",
            WebkitMaskImage: "radial-gradient(ellipse at center, transparent 42%, black 100%)",
            maskImage: "radial-gradient(ellipse at center, transparent 42%, black 100%)",
          }}
        />
      )}

      {/* Beat-synced RGB Chromatic Split flash (when FX includes chromatic-split) */}
      {hasChromaSplit && pulseKick > 0.42 && (
        <AbsoluteFill
          style={{
            pointerEvents: "none",
            mixBlendMode: "screen",
            opacity: Math.min(0.28, pulseKick * 0.28),
            background: `linear-gradient(90deg, ${hexToRgba(accent, 0.55)} 0%, transparent 18%, transparent 82%, rgba(0,229,255,0.55) 100%)`,
          }}
        />
      )}

      {/* Procedural 35mm Cinema Film Grain (when FX includes film-grain — zero external file needed!) */}
      {hasFilmGrain && (
        <AbsoluteFill style={{ pointerEvents: "none", opacity: 0.14, mixBlendMode: "overlay" }}>
          <svg width="100%" height="100%" viewBox="0 0 360 640" preserveAspectRatio="none">
            <filter id="ezan-grain">
              <feTurbulence type="fractalNoise" baseFrequency="0.82" numOctaves="1" seed={frame % 60} stitchTiles="stitch" />
            </filter>
            <rect width="100%" height="100%" filter="url(#ezan-grain)" />
          </svg>
        </AbsoluteFill>
      )}

      {/* Background music & SFX (muted automatically when merging extracted original soundtrack via FFmpeg) */}
      {!plan?.mute_internal_audio && media.musicUrl && <Audio src={staticFile(media.musicUrl)} volume={musicVol} loop />}

      {!plan?.mute_sfx &&
        (() => {
          const totalF = Math.max(fps, Math.round(Number(plan?.duration_sec || 15) * fps));
          return (media.sfx || []).map((cue: any, idx: number) => {
            const cueVol = Number(cue.volume ?? 0.55);
            const cueStartF = Math.max(0, Math.round((cue.at_sec || 0) * fps));
            const rawDurF = Math.max(4, Math.round(Number(cue.duration_sec || 0.6) * fps));
            const cueDurF = Math.max(1, Math.min(rawDurF, Math.max(1, totalF - cueStartF)));
            const fadeOutF = Math.min(6, Math.max(1, Math.floor(cueDurF * 0.25)));
            return (
              <Sequence key={idx} from={cueStartF} durationInFrames={cueDurF}>
                <Audio
                  src={staticFile(cue.url)}
                  volume={(f) =>
                    cueVol *
                    interpolate(f, [Math.max(0, cueDurF - fadeOutF), cueDurF], [1, 0], {
                      extrapolateLeft: "clamp",
                      extrapolateRight: "clamp",
                    })
                  }
                />
              </Sequence>
            );
          });
        })()}
    </>
  );
};
