import React, { useEffect, useRef } from "react";
import { Hand, Maximize2, Minimize2, Pause, X } from "lucide-react";
import { HAND_CONNECTIONS } from "../gestures/gestureEngine";

const GESTURE_META = {
  POINT: { label: "POINT · MOVE", color: "#00E5FF", ring: "rgba(0, 229, 255, 0.55)" },
  PINCH: { label: "PINCH · TOUCH/GRAB", color: "#10B981", ring: "rgba(16, 185, 129, 0.72)" },
  PINCH_RELEASE: { label: "RELEASE", color: "#38BDF8", ring: "rgba(56, 189, 248, 0.6)" },
  OPEN_PALM: { label: "PALM · PAUSED", color: "#F59E0B", ring: "rgba(245, 158, 11, 0.65)" },
  CLOSED_FIST: { label: "FIST · STOP", color: "#EF4444", ring: "rgba(239, 68, 68, 0.72)" },
  VICTORY: { label: "VICTORY", color: "#A78BFA", ring: "rgba(167, 139, 250, 0.65)" },
  IDLE: { label: "TRACKING", color: "#79DDF2", ring: "rgba(121, 221, 242, 0.35)" },
  NONE: { label: "SHOW HAND", color: "#64748B", ring: "rgba(100, 116, 139, 0.25)" },
};

const PIP_SIZES = {
  S: { cls: "fixed bottom-20 right-5 w-60 h-[168px]" },
  M: { cls: "fixed bottom-20 right-5 w-80 h-[220px]" },
  L: { cls: "fixed bottom-20 right-5 w-[440px] h-[300px]" },
  FULL: { cls: "fixed inset-0 w-screen h-screen" },
};

/**
 * Renders:
 * 1. Direct-DOM GPU-accelerated holographic finger cursor (60-120 Hz interpolated)
 * 2. Full-screen OR resizable S/M/L HiDPI camera + 21-point hand skeleton overlay
 */
export default function GestureOverlay({
  enabled,
  status,
  error,
  fps,
  delegate,
  activeGesture,
  handInfo,
  cursor,
  cursorElRef,
  paused,
  grabbedCardId,
  config,
  videoRef,
  latestLandmarksRef,
  onCyclePipSize,
  onDisable,
}) {
  const skeletonCanvasRef = useRef(null);
  const fullSkeletonRef = useRef(null);
  const sizeKey = PIP_SIZES[config?.pipSize] ? config.pipSize : "M";
  const isFull = sizeKey === "FULL";
  const pip = PIP_SIZES[sizeKey];

  // Draw HiDPI skeleton smoothly across the active canvas (full-screen OR PiP)
  useEffect(() => {
    if (!enabled) return undefined;
    let raf = 0;

    // Smoothly interpolate drawn landmarks for butter-smooth skeleton rendering
    const smoothLms = Array.from({ length: 21 }, () => ({ x: 0.5, y: 0.5, init: false }));

    const drawToCanvas = (canvas, rawLms, meta, alphaScale = 1) => {
      if (!canvas) return;
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const targetW = Math.max(1, Math.round(rect.width * dpr));
      const targetH = Math.max(1, Math.round(rect.height * dpr));
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
      const ctx = canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const w = rect.width;
      const h = rect.height;
      ctx.clearRect(0, 0, w, h);

      if (!config?.showSkeleton || !rawLms) return;

      // Update smoothed skeleton joints
      for (let i = 0; i < 21; i++) {
        const pt = rawLms[i];
        if (!pt) continue;
        if (!smoothLms[i].init) {
          smoothLms[i] = { x: pt.x, y: pt.y, init: true };
        } else {
          smoothLms[i].x += (pt.x - smoothLms[i].x) * 0.48;
          smoothLms[i].y += (pt.y - smoothLms[i].y) * 0.48;
        }
      }

      ctx.save();
      ctx.globalAlpha = alphaScale;
      ctx.strokeStyle = meta.color;
      ctx.lineWidth = isFull ? 2.6 : 2.1;
      ctx.lineCap = "round";
      ctx.shadowColor = meta.color;
      ctx.shadowBlur = isFull ? 12 : 7;

      for (const [a, b] of HAND_CONNECTIONS) {
        const pa = smoothLms[a];
        const pb = smoothLms[b];
        if (!pa?.init || !pb?.init) continue;
        ctx.beginPath();
        ctx.moveTo((1 - pa.x) * w, pa.y * h);
        ctx.lineTo((1 - pb.x) * w, pb.y * h);
        ctx.stroke();
      }

      const tips = new Set([4, 8, 12, 16, 20]);
      for (let i = 0; i < 21; i++) {
        const p = smoothLms[i];
        if (!p?.init) continue;
        const isPinchTip = i === 4 || i === 8;
        ctx.fillStyle = isPinchTip ? "#10B981" : tips.has(i) ? "#FFFFFF" : meta.color;
        ctx.beginPath();
        ctx.arc(
          (1 - p.x) * w,
          p.y * h,
          isPinchTip ? (isFull ? 6.5 : 4.2) : tips.has(i) ? (isFull ? 4.8 : 3.2) : isFull ? 3.0 : 2.1,
          0,
          Math.PI * 2
        );
        ctx.fill();
      }
      ctx.restore();
    };

    const draw = () => {
      raf = requestAnimationFrame(draw);
      const lms = latestLandmarksRef?.current;
      const meta = GESTURE_META[paused ? "OPEN_PALM" : activeGesture] || GESTURE_META.IDLE;
      if (isFull) {
        drawToCanvas(fullSkeletonRef.current, lms, meta, 0.72);
      } else if (config?.showPip) {
        drawToCanvas(skeletonCanvasRef.current, lms, meta, 1.0);
      }
      // Subtle translucent full-screen hand skeleton ghost even in PiP mode
      if (!isFull && config?.showSkeleton) {
        drawToCanvas(fullSkeletonRef.current, lms, meta, 0.22);
      }
    };

    draw();
    return () => cancelAnimationFrame(raf);
  }, [enabled, config?.showPip, config?.showSkeleton, activeGesture, paused, isFull, latestLandmarksRef]);

  if (!enabled) return null;

  const meta = GESTURE_META[paused ? "OPEN_PALM" : activeGesture] || GESTURE_META.IDLE;
  const nextLabel = sizeKey === "S" ? "M" : sizeKey === "M" ? "L" : sizeKey === "L" ? "FULL" : "S";

  return (
    <>
      {/* Full-viewport translucent hand-skeleton tracking layer (never blocks mouse clicks!) */}
      <canvas
        ref={fullSkeletonRef}
        className="fixed inset-0 w-screen h-screen z-30 pointer-events-none"
      />

      {/* Video element (full-screen subtle backdrop in FULL mode, or PiP in S/M/L mode) */}
      <video
        ref={videoRef}
        playsInline
        muted
        className={
          isFull
            ? "fixed inset-0 w-screen h-screen z-20 object-cover scale-x-[-1] opacity-[0.18] pointer-events-none transition-opacity duration-200"
            : config?.showPip
            ? `${pip.cls} z-40 rounded-xl object-cover scale-x-[-1] opacity-95 shadow-[0_16px_40px_rgba(0,0,0,0.72)] pointer-events-none transition-all duration-200`
            : "fixed w-px h-px opacity-0 pointer-events-none"
        }
      />

      {/* Floating controls HUD (compact corner pill in FULL mode, full PiP frame in S/M/L) */}
      {isFull ? (
        <div className="fixed bottom-20 right-5 z-50 flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#020710]/85 backdrop-blur-md ring-1 ring-[#00E5FF]/35 text-[9.5px] font-mono-hud shadow-xl">
          <Hand className="w-3 h-3" style={{ color: meta.color }} />
          <span style={{ color: status === "ERROR" ? "#FCA5A5" : meta.color }}>
            {status === "ERROR" ? error : `${meta.label} · ${fps} FPS · ${delegate}`}
          </span>
          <button
            type="button"
            onClick={onCyclePipSize}
            title={`Switch view (${sizeKey} → ${nextLabel})`}
            className="ml-1 px-2 py-0.5 rounded-full bg-[#00E5FF]/15 text-[#E5F7FF] hover:bg-[#00E5FF]/30 inline-flex items-center gap-0.5 cursor-pointer"
          >
            <Minimize2 className="w-2.5 h-2.5" />
            FULL
          </button>
          <button
            type="button"
            onClick={onDisable}
            title="Disable Gesture Control"
            className="p-0.5 rounded-full text-[#91A9B8] hover:text-rose-300 cursor-pointer"
          >
            <X className="w-3 h-3" />
          </button>
        </div>
      ) : (
        config?.showPip && (
          <div
            className={`${pip.cls} z-50 rounded-xl overflow-hidden bg-[#020710]/20 ring-1 ring-[#00E5FF]/30 shadow-[0_16px_40px_rgba(0,0,0,0.5)] transition-all duration-200`}
          >
            <canvas
              ref={skeletonCanvasRef}
              className="w-full h-full pointer-events-none"
            />

            <div className="absolute top-1.5 left-2 right-2 flex items-center justify-between text-[9px] font-mono-hud">
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#020710]/80 text-[#E5F7FF]">
                <Hand className="w-2.5 h-2.5" style={{ color: meta.color }} />
                {status === "LOADING" ? "LOADING..." : status === "ERROR" ? "ERROR" : `${fps} FPS · ${delegate}`}
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={onCyclePipSize}
                  title={`Resize Camera (${sizeKey} → ${nextLabel})`}
                  className="px-2 py-0.5 rounded-full bg-[#020710]/80 text-[#79DDF2] hover:text-white inline-flex items-center gap-0.5 cursor-pointer"
                >
                  <Maximize2 className="w-2.5 h-2.5" />
                  {sizeKey}
                </button>
                <button
                  type="button"
                  onClick={onDisable}
                  title="Disable Gesture Control"
                  className="p-0.5 rounded-full bg-[#020710]/80 text-[#91A9B8] hover:text-rose-300 cursor-pointer"
                >
                  <X className="w-2.5 h-2.5" />
                </button>
              </div>
            </div>

            <div className="absolute bottom-1.5 left-2 right-2 flex items-center justify-between gap-1 text-[8.5px] font-mono-hud">
              <span
                className="px-2 py-0.5 rounded-full bg-[#020710]/85 truncate"
                style={{ color: status === "ERROR" ? "#FCA5A5" : meta.color }}
              >
                {status === "ERROR"
                  ? error
                  : paused
                  ? "PAUSED · POINT TO RESUME"
                  : `${meta.label}${handInfo ? ` · ${handInfo.handedness[0]}` : ""}`}
              </span>
              <span className="px-1.5 py-0.5 rounded-full bg-[#020710]/75 text-[#91A9B8] shrink-0">
                Pinch = Touch
              </span>
            </div>
          </div>
        )
      )}

      {/* Zero-lag GPU-accelerated Holographic Finger Cursor */}
      {cursor && (
        <div
          ref={cursorElRef}
          style={{
            transform: `translate3d(${cursor.x}px, ${cursor.y}px, 0) translate(-50%, -50%)`,
            willChange: "transform",
          }}
          className="fixed top-0 left-0 z-[100] pointer-events-none flex flex-col items-center"
        >
          <div
            style={{
              borderColor: meta.color,
              boxShadow: `0 0 22px ${meta.ring}, inset 0 0 10px ${meta.ring}`,
            }}
            className={`rounded-full border-2 flex items-center justify-center transition-[width,height] duration-75 ${
              cursor.isPinching ? "w-9 h-9" : paused ? "w-10 h-10" : "w-6 h-6"
            }`}
          >
            {paused ? (
              <Pause className="w-3.5 h-3.5 text-amber-300" />
            ) : (
              <span
                style={{ backgroundColor: meta.color }}
                className="w-2.5 h-2.5 rounded-full"
              />
            )}
          </div>
          {grabbedCardId && (
            <span className="mt-1.5 px-2 py-0.5 rounded-full bg-[#020710]/90 border border-emerald-400/60 text-[9px] font-mono-hud text-emerald-300 uppercase tracking-wider shadow-lg">
              MOVING: {grabbedCardId}
            </span>
          )}
        </div>
      )}
    </>
  );
}
