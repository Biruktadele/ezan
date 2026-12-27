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

export const SceneStage: React.FC<{ plan: any }> = ({ plan }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sec = frame / fps;
  const scenes: any[] = plan.scenes || [];
  const media = plan.media || {};

  const active = scenes.find((s) => sec >= s.start_sec && sec < s.end_sec) || scenes[0];

  let sceneEl: React.ReactNode = null;
  if (active && active.publicUrl) {
    const startF = Math.round((active.start_sec || 0) * fps);
    const endF = Math.max(startF + 1, Math.round((active.end_sec || 3) * fps));
    const rawProgress = Math.max(0, Math.min(1, (frame - startF) / (endF - startF)));
    const eased = Easing.inOut(Easing.cubic)(rawProgress);

    let scale = 1;
    let tx = 0;
    if (active.motion === "ken_burns_in") {
      scale = interpolate(eased, [0, 1], [1.0, 1.09]);
    } else if (active.motion === "ken_burns_out") {
      scale = interpolate(eased, [0, 1], [1.09, 1.0]);
    } else if (active.motion === "pan_left") {
      scale = 1.09;
      tx = interpolate(eased, [0, 1], [2.4, -2.4]);
    } else if (active.motion === "pan_right") {
      scale = 1.09;
      tx = interpolate(eased, [0, 1], [-2.4, 2.4]);
    }

    // Gentle filmic dissolve at scene boundaries
    const fadeIn = interpolate(frame - startF, [0, 7], [0.25, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    const fadeOut = interpolate(endF - frame, [0, 7], [0.35, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    const opacity = Math.min(fadeIn, fadeOut);

    const style: React.CSSProperties = {
      width: "100%",
      height: "100%",
      objectFit: "cover",
      transform: `scale(${scale}) translateX(${tx}%)`,
      opacity,
    };

    if (active.kind === "video") {
      sceneEl = <OffthreadVideo src={staticFile(active.publicUrl)} style={style} />;
    } else if (active.kind === "image") {
      sceneEl = <Img src={staticFile(active.publicUrl)} style={style} />;
    }
  }

  return (
    <>
      {sceneEl && (
        <AbsoluteFill style={{ overflow: "hidden", backgroundColor: "#040912" }}>
          {sceneEl}
          {/* Subtle cinema edge vignette for contrast without crushing midtones */}
          <AbsoluteFill
            style={{
              background:
                "linear-gradient(180deg, rgba(2,6,14,0.42) 0%, rgba(2,6,14,0.06) 38%, rgba(2,6,14,0.08) 66%, rgba(2,6,14,0.68) 100%)",
            }}
          />
        </AbsoluteFill>
      )}

      {/* Optional transparent overlay PNG (only when explicitly chosen by planner) */}
      {media.overlayUrl && (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          <Img
            src={staticFile(media.overlayUrl)}
            style={{ width: "100%", height: "100%", objectFit: "cover", opacity: 0.78 }}
          />
        </AbsoluteFill>
      )}

      {/* Background music ducked cleanly beneath visuals/voice */}
      {media.musicUrl && <Audio src={staticFile(media.musicUrl)} volume={0.24} loop />}

      {/* Sparse beat-locked SFX cues */}
      {(media.sfx || []).map((cue: any, idx: number) => (
        <Sequence key={idx} from={Math.max(0, Math.round((cue.at_sec || 0) * fps))}>
          <Audio src={staticFile(cue.url)} volume={0.55} />
        </Sequence>
      ))}
    </>
  );
};
