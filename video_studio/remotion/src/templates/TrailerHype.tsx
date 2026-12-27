import React from "react";
import {
  AbsoluteFill,
  Audio,
  Easing,
  Img,
  Sequence,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface TrailerBoxLine {
  words: string[];
  accentLast?: boolean;
}

export interface TrailerHypeProps {
  plan?: any;
  config?: {
    brandName?: string;
    handle?: string;
    dateLabel?: string;
    sideWordmark?: string;
    accentColor?: string;
    tealBg?: string;
    logoUrl?: string;
    showcaseImgUrl?: string;
    endCardImgUrl?: string;
    splitImages?: string[];
    brollSkyUrl?: string;
    musicUrl?: string;
    fontUrl?: string;
    fontFamily?: string;
  };
}

const FONT_NAME = "TrailerAnton";

const useTrailerFont = (fontUrl?: string) => {
  React.useEffect(() => {
    if (!fontUrl) return;
    const styleId = "ezan-trailer-font";
    let el = document.getElementById(styleId) as HTMLStyleElement | null;
    if (!el) {
      el = document.createElement("style");
      el.id = styleId;
      document.head.appendChild(el);
    }
    el.textContent = `@font-face { font-family: '${FONT_NAME}'; src: url('${staticFile(fontUrl)}'); font-weight: 400 900; font-display: swap; }`;
  }, [fontUrl]);
  return fontUrl ? `'${FONT_NAME}', 'Anton', Impact, 'Arial Black', sans-serif` : `'Anton', 'Bebas Neue', Impact, 'Arial Black', sans-serif`;
};

const BoxedWord: React.FC<{
  text: string;
  isAccent?: boolean;
  accentColor: string;
  fontFamily: string;
  startFrame: number;
  fontSize?: number;
}> = ({ text, isAccent, accentColor, fontFamily, startFrame, fontSize = 86 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rel = frame - startFrame;
  if (rel < 0) return null;

  const progress = spring({
    frame: rel,
    fps,
    config: { mass: 0.55, stiffness: 260, damping: 19, overshootClamping: true },
  });
  const revealPct = interpolate(rel, [0, 9], [0, 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const y = interpolate(progress, [0, 1], [16, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const sc = interpolate(progress, [0, 1], [0.94, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  // crisp left-to-right typewriter mask reveal
  const charCount = Math.max(1, Math.ceil((text.length * Math.min(rel + 1, 10)) / 10));
  const shownText = text.slice(0, charCount);

  return (
    <span
      style={{
        display: "inline-block",
        backgroundColor: isAccent ? accentColor : "#FFFFFF",
        color: isAccent ? "#FFFFFF" : "#060606",
        fontFamily,
        fontSize,
        fontWeight: 900,
        lineHeight: 1.0,
        letterSpacing: "0.02em",
        textTransform: "uppercase",
        padding: "8px 18px 6px 18px",
        clipPath: `inset(0 ${Math.max(0, 100 - revealPct)}% 0 0)`,
        transform: `translateY(${y}px) scale(${sc})`,
        boxShadow: isAccent
          ? `0 12px 32px rgba(185, 28, 28, 0.5), 0 4px 12px rgba(0,0,0,0.6)`
          : "0 10px 26px rgba(0,0,0,0.65)",
      }}
    >
      {shownText}
    </span>
  );
};

const BoxedStack: React.FC<{
  lines: TrailerBoxLine[];
  accentColor: string;
  fontFamily: string;
  fontSize?: number;
  baseDelay?: number;
  stepFrames?: number;
  topHeader?: string;
}> = ({ lines, accentColor, fontFamily, fontSize = 82, baseDelay = 0, stepFrames = 11, topHeader }) => {
  const frame = useCurrentFrame();
  let cursor = baseDelay;

  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
      {topHeader && (
        <div
          style={{
            fontFamily,
            fontSize: Math.round(fontSize * 0.92),
            letterSpacing: "0.04em",
            color: "#FFFFFF",
            marginBottom: 4,
            opacity: interpolate(frame, [baseDelay, baseDelay + 12], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
            }),
            textShadow: "0 8px 24px rgba(0,0,0,0.85)",
          }}
        >
          {topHeader}
        </div>
      )}
      {lines.map((line, li) => (
        <div key={li} style={{ display: "flex", flexWrap: "nowrap", gap: 10, justifyContent: "center" }}>
          {line.words.map((w, wi) => {
            const start = cursor;
            cursor += stepFrames;
            const isLastAccent = Boolean(line.accentLast && wi === line.words.length - 1);
            return (
              <BoxedWord
                key={`${li}_${wi}`}
                text={w}
                isAccent={isLastAccent}
                accentColor={accentColor}
                fontFamily={fontFamily}
                startFrame={start}
                fontSize={fontSize}
              />
            );
          })}
        </div>
      ))}
    </div>
  );
};

const VignetteGrain: React.FC = () => (
  <AbsoluteFill
    style={{
      pointerEvents: "none",
      background: "radial-gradient(ellipse at center, rgba(0,0,0,0) 50%, rgba(0,0,0,0.58) 100%)",
    }}
  />
);

export const TrailerHype: React.FC<TrailerHypeProps> = ({ plan, config }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const media = plan?.media || {};
  const cfg = {
    brandName: config?.brandName || "Astu Connect",
    handle: config?.handle || "@astu.connect",
    dateLabel: config?.dateLabel || "OCT 01 2026",
    sideWordmark: config?.sideWordmark || "ASTU CONNECT",
    accentColor: config?.accentColor || "#A61B1B",
    tealBg: config?.tealBg || "#0E3E4A",
    logoUrl: config?.logoUrl || media.logoUrl || "trailer_hype/logo.png",
    showcaseImgUrl: config?.showcaseImgUrl || media.showcaseImgUrl || "trailer_hype/phone_feed.png",
    endCardImgUrl: config?.endCardImgUrl || media.endCardImgUrl || "trailer_hype/phone_end.png",
    splitImages: config?.splitImages || media.splitImages || [
      "trailer_hype/split_1.jpg",
      "trailer_hype/split_2.jpg",
      "trailer_hype/split_3.jpg",
    ],
    brollSkyUrl: config?.brollSkyUrl || media.brollSkyUrl || "trailer_hype/sky_broll.png",
    musicUrl: config?.musicUrl || media.musicUrl || "trailer_hype/trailer_hype_128bpm.wav",
    fontUrl: config?.fontUrl || media.fontUrl || "trailer_hype/Anton-Regular.ttf",
  };

  const fontFamily = useTrailerFont(cfg.fontUrl);

  // Beat-synced subtle micro flash helper at major cuts
  const flashAt = (cutFrame: number, color = "rgba(255,255,255,0.85)", dur = 5) => {
    const d = frame - cutFrame;
    if (d < 0 || d > dur) return 0;
    return interpolate(d, [0, dur], [0.7, 0], { extrapolateRight: "clamp" });
  };

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000", overflow: "hidden" }}>
      {/* Soundtrack */}
      {cfg.musicUrl && <Audio src={staticFile(cfg.musicUrl)} volume={0.92} />}

      {/* SCENE 1 (0.0s - 2.4s | f0-72): Hook — COMING SOON */}
      <Sequence from={0} durationInFrames={72}>
        <AbsoluteFill style={{ backgroundColor: "#000", justifyContent: "center", alignItems: "center" }}>
          <BoxedStack
            lines={[{ words: ["COMING", "SOON"], accentLast: true }]}
            accentColor={cfg.accentColor}
            fontFamily={fontFamily}
            fontSize={106}
            baseDelay={4}
            stepFrames={26}
          />
          <VignetteGrain />
        </AbsoluteFill>
      </Sequence>

      {/* SCENE 2 (2.4s - 4.6s | f72-138): THE COUNTDOWN HAS STARTED */}
      <Sequence from={72} durationInFrames={66}>
        <AbsoluteFill style={{ backgroundColor: "#000", justifyContent: "center", alignItems: "center" }}>
          <BoxedStack
            lines={[
              { words: ["THE COUNTDOWN"] },
              { words: ["HAS", "STARTED"], accentLast: true },
            ]}
            accentColor={cfg.accentColor}
            fontFamily={fontFamily}
            fontSize={86}
            baseDelay={2}
            stepFrames={16}
          />
          <VignetteGrain />
        </AbsoluteFill>
      </Sequence>

      {/* SCENE 3 (4.6s - 6.8s | f138-204): 3-Panel Horizontal Split-Screen Stack */}
      <Sequence from={138} durationInFrames={66}>
        <AbsoluteFill style={{ backgroundColor: "#000" }}>
          {[0, 1, 2].map((panelIdx) => {
            const delay = panelIdx * 10;
            const localF = Math.max(0, frame - 138 - delay);
            const slideIn = spring({
              frame: localF,
              fps,
              config: { mass: 0.7, stiffness: 190, damping: 20, overshootClamping: true },
            });
            const tx = interpolate(slideIn, [0, 1], [panelIdx % 2 === 0 ? -120 : 120, 0]);
            const op = interpolate(localF, [0, 8], [0, 1], { extrapolateRight: "clamp" });
            const kb = interpolate(frame - 138, [0, 66], [1.02, 1.12], { extrapolateRight: "clamp" });
            const src = cfg.splitImages[panelIdx];
            return (
              <div
                key={panelIdx}
                style={{
                  position: "absolute",
                  left: 0,
                  right: 0,
                  top: `${panelIdx * 33.333}%`,
                  height: "33.5%",
                  overflow: "hidden",
                  opacity: op,
                  transform: `translateX(${tx}px)`,
                  borderTop: panelIdx > 0 ? "3px solid rgba(0,0,0,0.85)" : "none",
                }}
              >
                {src && (
                  <Img
                    src={staticFile(src)}
                    style={{
                      width: "100%",
                      height: "100%",
                      objectFit: "cover",
                      transform: `scale(${kb})`,
                      filter: "contrast(1.12) saturate(0.88) brightness(0.76)",
                    }}
                  />
                )}
              </div>
            );
          })}
          {/* Locked high-contrast boxed title across middle seam */}
          <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
            <div style={{ transform: `scale(${interpolate(frame - 138, [0, 66], [1.0, 1.05], { extrapolateRight: "clamp" })})` }}>
              <BoxedStack
                lines={[
                  { words: ["THE COUNTDOWN"] },
                  { words: ["HAS", "STARTED"], accentLast: true },
                ]}
                accentColor={cfg.accentColor}
                fontFamily={fontFamily}
                fontSize={82}
                baseDelay={-999}
                stepFrames={0}
              />
            </div>
          </AbsoluteFill>
          <VignetteGrain />
        </AbsoluteFill>
      </Sequence>

      {/* SCENE 4 (6.8s - 9.8s | f204-294): Teal Phone Showcase + Rotated Brand Wordmark */}
      <Sequence from={204} durationInFrames={90}>
        {(() => {
          const lf = frame - 204;
          const zoom = interpolate(lf, [0, 90], [1.0, 1.07], {
            extrapolateRight: "clamp",
            easing: Easing.inOut(Easing.cubic),
          });
          return (
            <AbsoluteFill
              style={{
                background: `radial-gradient(circle at 25% 15%, #165D6F 0%, ${cfg.tealBg} 45%, #071F26 100%)`,
                overflow: "hidden",
              }}
            >
              {/* Full real ASTU Connect phone showcase graphic cleanly framed */}
              {cfg.showcaseImgUrl && (
                <Img
                  src={staticFile(cfg.showcaseImgUrl)}
                  style={{
                    position: "absolute",
                    inset: 0,
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    transform: `scale(${zoom})`,
                    filter: "contrast(1.06) brightness(0.9)",
                  }}
                />
              )}
              {/* Top-left crisp logo badge */}
              {cfg.logoUrl && (
                <div
                  style={{
                    position: "absolute",
                    zIndex: 10,
                    top: 44,
                    left: 44,
                    width: 104,
                    height: 104,
                    borderRadius: "50%",
                    overflow: "hidden",
                    backgroundColor: "#000",
                    border: "2px solid rgba(56,189,248,0.55)",
                    boxShadow: "0 12px 30px rgba(0,0,0,0.7)",
                  }}
                >
                  <Img src={staticFile(cfg.logoUrl)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                </div>
              )}
              {/* Punchy boxed title slammed over showcase */}
              <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", paddingTop: 220, paddingRight: 110 }}>
                <BoxedStack
                  lines={[
                    { words: ["SOMETHING"] },
                    { words: ["EXCITING"] },
                    { words: ["IS", "COMING"], accentLast: true },
                  ]}
                  accentColor={cfg.accentColor}
                  fontFamily={fontFamily}
                  fontSize={74}
                  baseDelay={14}
                  stepFrames={12}
                />
              </AbsoluteFill>
              <VignetteGrain />
            </AbsoluteFill>
          );
        })()}
      </Sequence>

      {/* SCENE 5 (9.8s - 11.8s | f294-354): Cream Flash Wipe -> Moody Sky B-Roll */}
      <Sequence from={294} durationInFrames={60}>
        {(() => {
          const lf = frame - 294;
          const kb = interpolate(lf, [0, 60], [1.0, 1.11], { extrapolateRight: "clamp" });
          const creamSlide = interpolate(lf, [0, 10], [0, 100], {
            extrapolateRight: "clamp",
            easing: Easing.out(Easing.cubic),
          });
          const blackCut = lf >= 48 ? 1 : 0;
          return (
            <AbsoluteFill style={{ backgroundColor: "#000" }}>
              {cfg.brollSkyUrl && (
                <Img
                  src={staticFile(cfg.brollSkyUrl)}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    transform: `scale(${kb})`,
                    filter: "contrast(1.16) brightness(0.92)",
                  }}
                />
              )}
              {/* Warm cream flash bar wipe matching reference clip */}
              {lf < 12 && (
                <div
                  style={{
                    position: "absolute",
                    left: 0,
                    right: 0,
                    top: `${creamSlide}%`,
                    height: "100%",
                    backgroundColor: "#EFECE1",
                    opacity: interpolate(lf, [0, 12], [0.95, 0], { extrapolateRight: "clamp" }),
                  }}
                />
              )}
              {blackCut === 1 && <AbsoluteFill style={{ backgroundColor: "#000" }} />}
              <VignetteGrain />
            </AbsoluteFill>
          );
        })()}
      </Sequence>

      {/* SCENE 6 (11.8s - 13.8s | f354-414): Final Tension Card — THE MOMENT IS GETTING CLOSER */}
      <Sequence from={354} durationInFrames={60}>
        <AbsoluteFill style={{ backgroundColor: "#000", justifyContent: "center", alignItems: "center" }}>
          <BoxedStack
            lines={[
              { words: ["THE MOMENT"] },
              { words: ["IS GETTING"] },
              { words: ["CLOSER"], accentLast: true },
            ]}
            accentColor={cfg.accentColor}
            fontFamily={fontFamily}
            fontSize={86}
            baseDelay={2}
            stepFrames={12}
          />
          <VignetteGrain />
        </AbsoluteFill>
      </Sequence>

      {/* SCENE 7 (13.8s - 18.9s | f414-567): End Card — Date Echo + Phone + Stay Tuned */}
      <Sequence from={414} durationInFrames={153}>
        {(() => {
          const lf = frame - 414;
          const phoneIn = spring({
            frame: lf,
            fps,
            config: { mass: 1.1, stiffness: 100, damping: 18, overshootClamping: true },
          });
          const phoneY = interpolate(phoneIn, [0, 1], [65, 0]);
          const ghostDrift = interpolate(lf, [0, 153], [0, -28]);
          const footerOp = interpolate(lf, [22, 42], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
          const glowPulse = 0.8 + 0.2 * Math.sin((lf / 30) * Math.PI);
          return (
            <AbsoluteFill style={{ backgroundColor: "#020608", overflow: "hidden" }}>
              {/* Atmospheric teal corner glows */}
              <AbsoluteFill
                style={{
                  background: `radial-gradient(circle at 12% 88%, rgba(20, 118, 140, ${0.42 * glowPulse}) 0%, rgba(0,0,0,0) 48%), radial-gradient(circle at 88% 14%, rgba(20, 118, 140, ${0.32 * glowPulse}) 0%, rgba(0,0,0,0) 45%)`,
                }}
              />
              {/* Oversized ghosted background date echo */}
              <div
                style={{
                  position: "absolute",
                  inset: 0,
                  display: "flex",
                  flexDirection: "column",
                  justifyContent: "center",
                  alignItems: "center",
                  transform: `translateY(${ghostDrift}px)`,
                  opacity: 0.14,
                  fontFamily,
                  fontSize: 195,
                  lineHeight: 0.9,
                  color: "#FFFFFF",
                  whiteSpace: "nowrap",
                  letterSpacing: "0.03em",
                  pointerEvents: "none",
                }}
              >
                <div>{cfg.dateLabel}</div>
                <div>STAY</div>
                <div>TUNED</div>
              </div>

              {/* Phone End-Card artwork gently revealed behind headline */}
              {cfg.endCardImgUrl && (
                <div
                  style={{
                    position: "absolute",
                    left: "50%",
                    top: "49%",
                    width: 660,
                    height: 1170,
                    transform: `translate(-50%, -50%) translateY(${phoneY}px)`,
                    opacity: interpolate(lf, [0, 18, 110, 145], [0, 0.38, 0.38, 0.18], {
                      extrapolateLeft: "clamp",
                      extrapolateRight: "clamp",
                    }),
                    borderRadius: 42,
                    overflow: "hidden",
                    boxShadow: "0 30px 90px rgba(0,0,0,0.85)",
                  }}
                >
                  <Img src={staticFile(cfg.endCardImgUrl)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                </div>
              )}

              {/* Top-left logo icon */}
              {cfg.logoUrl && (
                <div
                  style={{
                    position: "absolute",
                    top: 48,
                    left: 48,
                    width: 96,
                    height: 96,
                    borderRadius: "50%",
                    overflow: "hidden",
                    border: "2px solid rgba(56,189,248,0.45)",
                    opacity: interpolate(lf, [0, 16], [0, 1], { extrapolateRight: "clamp" }),
                  }}
                >
                  <Img src={staticFile(cfg.logoUrl)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                </div>
              )}

              {/* Crisp center launch date + STAY TUNED boxed punch */}
              <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
                <BoxedStack
                  topHeader={cfg.dateLabel}
                  lines={[{ words: ["STAY", "TUNED"], accentLast: true }]}
                  accentColor={cfg.accentColor}
                  fontFamily={fontFamily}
                  fontSize={96}
                  baseDelay={14}
                  stepFrames={16}
                />
              </AbsoluteFill>

              {/* Clean minimalist footer (NO watermark!) */}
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
                  {cfg.brandName}
                </div>
                <div style={{ fontSize: 28, color: "rgba(255,255,255,0.82)", marginTop: 10 }}>
                  {cfg.handle}
                </div>
              </div>
              <VignetteGrain />
            </AbsoluteFill>
          );
        })()}
      </Sequence>

      {/* Subtle impact flash overlays on big cuts */}
      <AbsoluteFill style={{ backgroundColor: "#FFFFFF", opacity: Math.max(flashAt(204), flashAt(414)), pointerEvents: "none" }} />
    </AbsoluteFill>
  );
};
