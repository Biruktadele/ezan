import React, { useState } from "react";

/**
 * 4K Futuristic AI Command Center Environment + Layered Spatial Depth:
 * - Optimized WebP runtime asset (3840x2160) with 4K PNG & CSS fallback
 * - Overhead skylight volumetric glow matching the 4K facility architecture
 * - Foreground/midground vignette & edge darkening for HUD panel legibility
 * - Slow, non-distracting atmospheric illumination & occasional scanline sweep
 */
export default function HudBackground({ showEffects = true }) {
  const [imgFailed, setImgFailed] = useState(false);

  return (
    <div className="pointer-events-none fixed inset-0 overflow-hidden z-0 bg-[#030811]" aria-hidden="true">
      {/* Base Deep Midnight-to-Navy Gradient Fallback */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "linear-gradient(180deg, #030811 0%, #071321 48%, #030811 100%)",
        }}
      />

      {/* 4K Futuristic Command Center Image (WebP runtime + PNG fallback) */}
      {!imgFailed && (
        <picture className="absolute inset-0 w-full h-full">
          <source srcSet="./assets/jarvis_environment_4k.webp" type="image/webp" />
          <img
            src="./assets/jarvis_environment_4k.png"
            alt=""
            decoding="async"
            onError={() => setImgFailed(true)}
            className="w-full h-full object-cover object-center opacity-82 select-none"
          />
        </picture>
      )}

      {/* Architectural Vignette & Wing Depth Separation */}
      <div
        className="absolute inset-0"
        style={{
          background: [
            "radial-gradient(ellipse 66% 64% at 50% 45%, rgba(3, 8, 17, 0.14) 0%, rgba(3, 8, 17, 0.46) 56%, rgba(3, 8, 17, 0.8) 100%)",
            "linear-gradient(90deg, rgba(3, 8, 17, 0.58) 0%, transparent 25%, transparent 75%, rgba(3, 8, 17, 0.58) 100%)",
            "linear-gradient(180deg, rgba(3, 8, 17, 0.45) 0%, transparent 16%, transparent 82%, rgba(3, 8, 17, 0.65) 100%)",
          ].join(", "),
        }}
      />

      {/* Subtle Overhead Skylight & Central Atmospheric Haze (matches 4K corridor) */}
      {showEffects && (
        <div
          className="hud-ambient-glow absolute inset-0"
          style={{
            background: [
              "radial-gradient(ellipse 44% 34% at 50% 14%, rgba(165, 228, 255, 0.08) 0%, transparent 72%)",
              "radial-gradient(circle at 50% 46%, rgba(0, 229, 255, 0.11) 0%, rgba(22, 139, 255, 0.05) 36%, transparent 66%)",
            ].join(", "),
          }}
        />
      )}

      {/* Occasional Subtle Horizontal Scanning Line */}
      {showEffects && (
        <div
          className="hud-scanline-sweep absolute inset-x-0 h-[2px]"
          style={{
            background:
              "linear-gradient(90deg, transparent 5%, rgba(0, 229, 255, 0.12) 25%, rgba(22, 139, 255, 0.18) 50%, rgba(0, 229, 255, 0.12) 75%, transparent 95%)",
            boxShadow: "0 0 10px rgba(0, 229, 255, 0.08)",
          }}
        />
      )}
    </div>
  );
}
