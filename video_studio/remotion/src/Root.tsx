import React from "react";
import { Composition } from "remotion";
import plan from "./active_plan.json";
import { ViralReel } from "./templates/ViralReel";
import { TechExplainer } from "./templates/TechExplainer";
import { PromoCard } from "./templates/PromoCard";
import { TrailerHype } from "./templates/TrailerHype";

const FPS = 30;
const durationInFrames = Math.max(FPS * 3, Math.round((plan.duration_sec || 10) * FPS));

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ViralReel"
        component={ViralReel}
        durationInFrames={durationInFrames}
        fps={FPS}
        width={1080}
        height={1920}
        defaultProps={{ plan }}
      />
      <Composition
        id="TechExplainer"
        component={TechExplainer}
        durationInFrames={durationInFrames}
        fps={FPS}
        width={1920}
        height={1080}
        defaultProps={{ plan }}
      />
      <Composition
        id="PromoCard"
        component={PromoCard}
        durationInFrames={durationInFrames}
        fps={FPS}
        width={1080}
        height={1920}
        defaultProps={{ plan }}
      />
      <Composition
        id="TrailerHype"
        component={TrailerHype}
        durationInFrames={durationInFrames}
        fps={FPS}
        width={1080}
        height={1920}
        defaultProps={{ plan }}
      />
    </>
  );
};
