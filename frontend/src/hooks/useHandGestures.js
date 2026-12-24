import { useCallback, useEffect, useRef, useState } from "react";
import { FilesetResolver, HandLandmarker } from "@mediapipe/tasks-vision";
import {
  analyzeHandLandmarks,
  createGestureClassifier,
  mapActiveZone,
} from "../gestures/gestureEngine";

/**
 * Real-time MediaPipe Hand Landmarker hook running locally in Chromium WebGL/WASM.
 * Uses local bundled assets in public/mediapipe/ (works 100% offline in Electron app://).
 */
export function useHandGestures({ enabled = false, config, onGestureFrame }) {
  const [status, setStatus] = useState("OFF"); // OFF | LOADING | ACTIVE | LOST | ERROR
  const [error, setError] = useState(null);
  const [fps, setFps] = useState(0);
  const [delegate, setDelegate] = useState("GPU");
  const [activeGesture, setActiveGesture] = useState("NONE");
  const [handInfo, setHandInfo] = useState(null); // { handedness, orientation, fingers, cursor }
  const [cursor, setCursor] = useState(null); // { x, y, gesture, visible }

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const landmarkerRef = useRef(null);
  const rafRef = useRef(0);
  const classifierRef = useRef(createGestureClassifier());
  const smoothPosRef = useRef({ x: 0.5, y: 0.5, initialized: false });
  const cursorElRef = useRef(null);
  const latestLandmarksRef = useRef(null);
  const configRef = useRef(config);
  const onFrameRef = useRef(onGestureFrame);
  const lostSinceRef = useRef(0);
  const lastUiSyncRef = useRef(0);

  useEffect(() => {
    configRef.current = config;
  }, [config]);

  useEffect(() => {
    onFrameRef.current = onGestureFrame;
  }, [onGestureFrame]);

  const cleanup = useCallback(() => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = 0;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    if (landmarkerRef.current) {
      try {
        landmarkerRef.current.close();
      } catch {
        // ignore close errors
      }
      landmarkerRef.current = null;
    }
    latestLandmarksRef.current = null;
    smoothPosRef.current.initialized = false;
    classifierRef.current.reset();
    setCursor(null);
    setHandInfo(null);
    setActiveGesture("NONE");
    setFps(0);
  }, []);

  useEffect(() => {
    if (!enabled) {
      cleanup();
      setStatus("OFF");
      setError(null);
      return undefined;
    }

    let cancelled = false;

    const init = async () => {
      setStatus("LOADING");
      setError(null);

      try {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error("Camera API unavailable in this environment.");
        }

        // High-quality 720p @ 60fps webcam capture for crisp, full-frame hand tracking
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            width: { ideal: 1280, min: 640 },
            height: { ideal: 720, min: 480 },
            frameRate: { ideal: 60, min: 24 },
            facingMode: "user",
          },
          audio: false,
        });
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;

        const videoEl = videoRef.current;
        if (!videoEl) throw new Error("Video element missing.");
        videoEl.srcObject = stream;
        await videoEl.play();

        // Load local WASM + float16 HandLandmarker model (zero internet needed at runtime)
        const vision = await FilesetResolver.forVisionTasks("./mediapipe/wasm");
        let lm = null;
        let usedDelegate = "GPU";
        try {
          lm = await HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: "./mediapipe/hand_landmarker.task",
              delegate: "GPU",
            },
            runningMode: "VIDEO",
            numHands: 1,
            minHandDetectionConfidence: 0.38,
            minHandPresenceConfidence: 0.35,
            minTrackingConfidence: 0.35,
          });
        } catch {
          usedDelegate = "CPU";
          lm = await HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: "./mediapipe/hand_landmarker.task",
              delegate: "CPU",
            },
            runningMode: "VIDEO",
            numHands: 1,
            minHandDetectionConfidence: 0.38,
            minHandPresenceConfidence: 0.35,
            minTrackingConfidence: 0.35,
          });
        }

        if (cancelled) {
          lm.close();
          return;
        }
        landmarkerRef.current = lm;
        setDelegate(usedDelegate);
        setStatus("ACTIVE");

        let lastVideoTime = -1;
        let frameCount = 0;
        let fpsWindowStart = performance.now();
        let lastTargetPt = { x: 0.5, y: 0.5, valid: false };
        let lastFrameTime = performance.now();

        const loop = () => {
          if (cancelled) return;
          rafRef.current = requestAnimationFrame(loop);

          const v = videoRef.current;
          const detector = landmarkerRef.current;
          if (!v || !detector || v.readyState < 2) return;

          const nowMs = performance.now();
          const dt = Math.min(0.05, Math.max(0.004, (nowMs - lastFrameTime) / 1000));
          lastFrameTime = nowMs;
          const cfg = configRef.current;

          // Smoothly interpolate cursor on EVERY display frame (60–120Hz) even between camera frames
          if (lastTargetPt.valid && smoothPosRef.current.initialized) {
            const dx = lastTargetPt.x - smoothPosRef.current.x;
            const dy = lastTargetPt.y - smoothPosRef.current.y;
            const speed = Math.hypot(dx, dy) / dt; // normalized units/sec
            const baseSmooth = Math.min(0.85, Math.max(0.18, cfg?.smoothing ?? 0.42));
            // One-Euro-style adaptive cutoff: ultra-steady when still, fast on sweeps
            const cutoff = Math.min(0.88, Math.max(0.14, baseSmooth * (0.45 + Math.min(1.6, speed * 0.65))));
            const alpha = 1 - Math.exp(-cutoff * dt * 60 * 0.35);
            smoothPosRef.current.x += dx * alpha;
            smoothPosRef.current.y += dy * alpha;
            if (cursorElRef.current) {
              const px = smoothPosRef.current.x * window.innerWidth;
              const py = smoothPosRef.current.y * window.innerHeight;
              cursorElRef.current.style.transform = `translate3d(${px}px, ${py}px, 0) translate(-50%, -50%)`;
            }
          }

          if (v.currentTime === lastVideoTime) return;
          lastVideoTime = v.currentTime;

          frameCount++;
          if (nowMs - fpsWindowStart >= 1000) {
            setFps(Math.round((frameCount * 1000) / (nowMs - fpsWindowStart)));
            frameCount = 0;
            fpsWindowStart = nowMs;
          }

          let results;
          try {
            results = detector.detectForVideo(v, nowMs);
          } catch {
            return;
          }

          const rawHand = results?.landmarks?.[0];
          const handedRaw = results?.handednesses?.[0]?.[0]?.categoryName || "Right";

          if (!rawHand) {
            latestLandmarksRef.current = null;
            if (!lostSinceRef.current) lostSinceRef.current = nowMs;
            if (nowMs - lostSinceRef.current > 500) {
              lastTargetPt.valid = false;
              setStatus("LOST");
              setCursor(null);
              setHandInfo(null);
              setActiveGesture("NONE");
              const res = classifierRef.current.classify(null, cfg, nowMs);
              onFrameRef.current?.({ hand: null, cursorPx: null, ...res });
            }
            return;
          }

          lostSinceRef.current = 0;
          setStatus("ACTIVE");
          latestLandmarksRef.current = rawHand;

          const hand = analyzeHandLandmarks(rawHand, handedRaw);
          const { gesture, prevGesture, isPinching, triggeredAction } =
            classifierRef.current.classify(hand, cfg, nowMs);

          // Full-frame mapping (default edgePadding=0.04 uses ~92% of the entire webcam frame)
          const pad = cfg?.edgePadding ?? 0.04;
          const rawPt = isPinching ? hand.pinchMid : hand.indexTip;
          const targetPt = {
            x: mapActiveZone(rawPt.x, pad),
            y: mapActiveZone(rawPt.y, pad),
          };
          lastTargetPt = { x: targetPt.x, y: targetPt.y, valid: true };

          if (!smoothPosRef.current.initialized) {
            smoothPosRef.current = { x: targetPt.x, y: targetPt.y, initialized: true };
          }

          const cursorNorm = { x: smoothPosRef.current.x, y: smoothPosRef.current.y };
          const cursorPx = {
            x: cursorNorm.x * window.innerWidth,
            y: cursorNorm.y * window.innerHeight,
          };

          // Throttle React badge/info updates to ~20 Hz so tracking stays locked at full camera FPS
          if (gesture !== activeGesture || nowMs - lastUiSyncRef.current >= 50) {
            lastUiSyncRef.current = nowMs;
            setActiveGesture(gesture);
            setCursor({ x: cursorPx.x, y: cursorPx.y, gesture, isPinching });
            setHandInfo({
              handedness: hand.handedness,
              orientation: hand.orientation,
              angleDeg: hand.angleDeg,
              fingers: hand.fingers,
              pinchDistance: hand.pinchDistance,
            });
          }

          onFrameRef.current?.({
            hand,
            cursorNorm,
            cursorPx,
            gesture,
            prevGesture,
            isPinching,
            triggeredAction,
          });
        };

        loop();
      } catch (err) {
        if (cancelled) return;
        cleanup();
        const msg = err?.name === "NotReadableError"
          ? "Camera is busy (switch World Access from CAM to NET first)."
          : err?.name === "NotAllowedError"
          ? "Camera permission denied. Allow webcam access in system settings."
          : err?.message || "Failed to start hand tracking.";
        setError(msg);
        setStatus("ERROR");
      }
    };

    init();

    return () => {
      cancelled = true;
      cleanup();
    };
  }, [enabled, cleanup]);

  return {
    status,
    error,
    fps,
    delegate,
    activeGesture,
    handInfo,
    cursor,
    cursorElRef,
    videoRef,
    latestLandmarksRef,
  };
}
