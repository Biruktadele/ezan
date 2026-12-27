import React, { useEffect, useState } from "react";
import {
  AbsoluteFill,
  Audio,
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
  const [family, setFamily] = useState("system-ui, sans-serif");
  useEffect(() => {
    if (!fontUrl) return;
    const handle = delayRender("Loading EZAN custom font");
    const fontName = "EZANPlanFont";
    const face = new FontFace(fontName, `url(${staticFile(fontUrl)})`);
    face
      .load()
      .then((loaded) => {
        document.fonts.add(loaded);
        setFamily(`"${fontName}", system-ui, sans-serif`);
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
    const localProgress = Math.max(0, Math.min(1, (frame - startF) / (endF - startF)));

    let scale = 1;
    let tx = 0;
    if (active.motion === "ken_burns_in") {
      scale = interpolate(localProgress, [0, 1], [1.0, 1.14]);
    } else if (active.motion === "ken_burns_out") {
      scale = interpolate(localProgress, [0, 1], [1.14, 1.0]);
    } else if (active.motion === "pan_left") {
      scale = 1.12;
      tx = interpolate(localProgress, [0, 1], [3, -3]);
    } else if (active.motion === "pan_right") {
      scale = 1.12;
      tx = interpolate(localProgress, [0, 1], [-3, 3]);
    }

    const fade = interpolate(localProgress, [0, 0.08, 0.92, 1], [0.2, 1, 1, 0.3]);
    const style: React.CSSProperties = {
      width: "100%",
      height: "100%",
      objectFit: "cover",
      transform: `scale(${scale}) translateX(${tx}%)`,
      opacity: fade,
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
        <AbsoluteFill style={{ overflow: "hidden" }}>
          {sceneEl}
          {/* Subtle readability vignette over media */}
          <AbsoluteFill
            style={{
              background:
                "linear-gradient(180deg, rgba(2,6,14,0.58) 0%, rgba(2,6,14,0.22) 45%, rgba(2,6,14,0.72) 100%)",
            }}
          />
        </AbsoluteFill>
      )}

      {/* Registered Transparent Overlay PNG */}
      {media.overlayUrl && (
        <AbsoluteFill style={{ pointerEvents: "none" }}>
          <Img
            src={staticFile(media.overlayUrl)}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        </AbsoluteFill>
      )}

      {/* Background Music Loop */}
      {media.musicUrl && <Audio src={staticFile(media.musicUrl)} volume={0.28} loop />}

      {/* Timed SFX Cues */}
      {(media.sfx || []).map((cue: any, idx: number) => (
        <Sequence key={idx} from={Math.max(0, Math.round((cue.at_sec || 0) * fps))}>
          <Audio src={staticFile(cue.url)} volume={0.65} />
        </Sequence>
      ))}
    </>
  );
};
