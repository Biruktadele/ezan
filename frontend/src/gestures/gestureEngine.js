/**
 * Dedicated Multi-Landmark Gesture Recognition Engine for JARVIS.
 * Classifies hand pose, finger extension states, orientation, and debounced
 * interaction gestures with pinch hysteresis to minimize false triggers.
 */

export const GESTURE_CONFIG_KEY = "jarvis_gesture_config_v1";

export const DEFAULT_GESTURE_CONFIG = {
  pinchEnter: 0.064,       // Normalized tip distance to START pinch
  pinchRelease: 0.092,     // Larger distance to RELEASE pinch (hysteresis)
  smoothing: 0.42,         // Base responsiveness (adaptive One-Euro velocity filter)
  edgePadding: 0.04,       // 0.04 = full-frame tracking (~92% width/height usable)
  confirmFrames: 2,        // Fast, responsive gesture confirmation
  actionCooldownMs: 900,   // Cooldown for discrete actions (fist/palm/victory)
  showPip: true,           // Show live camera + skeleton overlay
  pipSize: "M",            // "S" | "M" | "L" | "FULL"
  showSkeleton: true,      // Draw 21 landmarks & bones
  actions: {
    OPEN_PALM: "pause",        // "pause" | "stop_voice" | "none"
    CLOSED_FIST: "stop_all",   // "stop_all" | "cancel_stream" | "stop_voice" | "none"
    VICTORY: "toggle_console", // "toggle_console" | "toggle_mic" | "none"
  },
};

export function loadGestureConfig() {
  try {
    const raw = localStorage.getItem(GESTURE_CONFIG_KEY);
    if (!raw) return { ...DEFAULT_GESTURE_CONFIG, actions: { ...DEFAULT_GESTURE_CONFIG.actions } };
    const parsed = JSON.parse(raw);
    return {
      ...DEFAULT_GESTURE_CONFIG,
      ...parsed,
      actions: {
        ...DEFAULT_GESTURE_CONFIG.actions,
        ...(parsed.actions || {}),
      },
    };
  } catch {
    return { ...DEFAULT_GESTURE_CONFIG, actions: { ...DEFAULT_GESTURE_CONFIG.actions } };
  }
}

export function saveGestureConfig(cfg) {
  try {
    localStorage.setItem(GESTURE_CONFIG_KEY, JSON.stringify(cfg));
  } catch {
    // ignore storage errors
  }
}

// MediaPipe 21-landmark hand bone connections for skeleton rendering
export const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],       // Thumb
  [0, 5], [5, 6], [6, 7], [7, 8],       // Index
  [0, 9], [9, 10], [10, 11], [11, 12],  // Middle
  [0, 13], [13, 14], [14, 15], [15, 16],// Ring
  [0, 17], [17, 18], [18, 19], [19, 20],// Pinky
  [5, 9], [9, 13], [13, 17],            // Palm arch
];

function dist2D(a, b) {
  return Math.hypot((a?.x ?? 0) - (b?.x ?? 0), (a?.y ?? 0) - (b?.y ?? 0));
}

function classifyFingerState(landmarks, mcpIdx, pipIdx, tipIdx, wrist) {
  const dTip = dist2D(landmarks[tipIdx], wrist);
  const dPip = dist2D(landmarks[pipIdx], wrist);
  const dMcp = dist2D(landmarks[mcpIdx], wrist);
  const ref = Math.max(0.04, dMcp);
  // Relaxed tilt-tolerant ratios so fingers track cleanly even angled toward camera
  if (dTip > dPip * 1.04 && dTip > ref * 1.32) return "open";
  if (dTip < dPip * 0.98 || dTip < ref * 1.12) return "closed";
  return "partial";
}

function classifyThumbState(landmarks) {
  const tip = landmarks[4];
  const ip = landmarks[3];
  const indexMcp = landmarks[5];
  const pinkyMcp = landmarks[17];
  const palmWidth = Math.max(0.04, dist2D(indexMcp, pinkyMcp));
  const spread = dist2D(tip, indexMcp) / palmWidth;
  const ipSpread = dist2D(ip, indexMcp) / palmWidth;
  if (spread > 0.62 && spread >= ipSpread * 0.9) return "open";
  if (spread < 0.44) return "closed";
  return "partial";
}

/**
 * Remap inner comfortable camera region [pad..1-pad] onto full screen [0..1]
 * so small hand movements comfortably reach all 4 edges & corners.
 */
export function mapActiveZone(val, pad = 0.16) {
  const safePad = Math.min(0.32, Math.max(0, pad));
  const span = Math.max(0.2, 1 - safePad * 2);
  return Math.min(1, Math.max(0, (val - safePad) / span));
}

/**
 * Analyze raw 21 MediaPipe landmarks into structured hand metrics:
 * - Normalized mirrored cursor position (index tip #8)
 * - Palm center (avg of wrist #0 and MCPs #5, #9, #13, #17)
 * - Finger states (open / partial / closed)
 * - Hand orientation (upright / tilted / sideways)
 * - Pinch distance normalized relative to hand size
 */
export function analyzeHandLandmarks(landmarks, handedness = "Right") {
  if (!landmarks || landmarks.length < 21) return null;
  const wrist = landmarks[0];
  const palmPts = [0, 5, 9, 13, 17].map((i) => landmarks[i]);
  const palmCenter = {
    x: 1 - palmPts.reduce((s, p) => s + p.x, 0) / palmPts.length,
    y: palmPts.reduce((s, p) => s + p.y, 0) / palmPts.length,
  };

  // Scale-invariant palm size so pinch works consistently near or far from camera
  const palmSize = Math.max(0.08, dist2D(wrist, landmarks[9]));
  const rawPinch = dist2D(landmarks[4], landmarks[8]);
  const normalizedPinch = (rawPinch / palmSize) * 0.19;

  const fingers = {
    thumb: classifyThumbState(landmarks),
    index: classifyFingerState(landmarks, 5, 6, 8, wrist),
    middle: classifyFingerState(landmarks, 9, 10, 12, wrist),
    ring: classifyFingerState(landmarks, 13, 14, 16, wrist),
    pinky: classifyFingerState(landmarks, 17, 18, 20, wrist),
  };

  const dx = landmarks[9].x - wrist.x;
  const dy = landmarks[9].y - wrist.y;
  const angleDeg = (Math.atan2(dx, -dy) * 180) / Math.PI;
  const absAngle = Math.abs(angleDeg);
  const orientation = absAngle < 28 ? "upright" : absAngle < 62 ? "tilted" : "sideways";

  // Mirror X so moving hand right moves cursor right on screen
  const indexTip = {
    x: Math.min(1, Math.max(0, 1 - landmarks[8].x)),
    y: Math.min(1, Math.max(0, landmarks[8].y)),
  };
  const pinchMid = {
    x: Math.min(1, Math.max(0, 1 - (landmarks[4].x + landmarks[8].x) * 0.5)),
    y: Math.min(1, Math.max(0, (landmarks[4].y + landmarks[8].y) * 0.5)),
  };

  return {
    handedness,
    landmarks,
    indexTip,
    pinchMid,
    palmCenter,
    palmSize,
    pinchDistance: normalizedPinch,
    fingers,
    orientation,
    angleDeg: Math.round(angleDeg),
  };
}

/**
 * Stateful gesture recognizer with debounce & pinch hysteresis.
 */
export function createGestureClassifier() {
  let isPinching = false;
  let candidateGesture = "IDLE";
  let candidateCount = 0;
  let stableGesture = "IDLE";
  let lastActionAt = {};

  return {
    reset() {
      isPinching = false;
      candidateGesture = "IDLE";
      candidateCount = 0;
      stableGesture = "IDLE";
    },

    classify(hand, config = DEFAULT_GESTURE_CONFIG, nowMs = performance.now()) {
      if (!hand) {
        this.reset();
        return { gesture: "NONE", prevGesture: "NONE", isPinching: false, triggeredAction: null };
      }

      const { fingers, pinchDistance } = hand;
      const enterThresh = config.pinchEnter ?? DEFAULT_GESTURE_CONFIG.pinchEnter;
      const releaseThresh = Math.max(enterThresh + 0.015, config.pinchRelease ?? DEFAULT_GESTURE_CONFIG.pinchRelease);

      // Hysteresis for rock-solid pinch grab/release in any hand orientation
      if (!isPinching && pinchDistance <= enterThresh) {
        isPinching = true;
      } else if (isPinching && pinchDistance >= releaseThresh) {
        isPinching = false;
      }

      const openCount = Object.values(fingers).filter((s) => s === "open").length;
      const closedNonThumb = [fingers.index, fingers.middle, fingers.ring, fingers.pinky].filter(
        (s) => s === "closed"
      ).length;

      let rawGesture = "IDLE";
      if (isPinching) {
        rawGesture = "PINCH";
      } else if (openCount >= 4 && fingers.index === "open" && fingers.middle === "open" && fingers.ring === "open" && fingers.pinky === "open") {
        rawGesture = "OPEN_PALM";
      } else if (closedNonThumb >= 4) {
        rawGesture = "CLOSED_FIST";
      } else if (
        fingers.index === "open" &&
        fingers.middle === "open" &&
        fingers.ring === "closed" &&
        fingers.pinky === "closed"
      ) {
        rawGesture = "VICTORY";
      } else if (
        fingers.index !== "closed" &&
        fingers.middle === "closed" &&
        fingers.ring === "closed" &&
        fingers.pinky === "closed"
      ) {
        rawGesture = "POINT";
      } else if (fingers.index === "open" && fingers.pinky !== "open") {
        rawGesture = "POINT";
      }

      const prevGesture = stableGesture;
      if (rawGesture === "PINCH") {
        // Pinch responds instantly without debounce delay for crisp grab/click feel
        stableGesture = "PINCH";
        candidateGesture = "PINCH";
        candidateCount = config.confirmFrames ?? 3;
      } else if (prevGesture === "PINCH" && !isPinching) {
        stableGesture = "PINCH_RELEASE";
        candidateGesture = rawGesture;
        candidateCount = 1;
      } else {
        if (rawGesture === candidateGesture) {
          candidateCount++;
        } else {
          candidateGesture = rawGesture;
          candidateCount = 1;
        }
        const required = Math.max(1, config.confirmFrames ?? 3);
        if (candidateCount >= required) {
          stableGesture = rawGesture;
        }
      }

      let triggeredAction = null;
      const cooldown = config.actionCooldownMs ?? 950;
      if (
        stableGesture !== prevGesture &&
        (stableGesture === "OPEN_PALM" || stableGesture === "CLOSED_FIST" || stableGesture === "VICTORY")
      ) {
        const lastAt = lastActionAt[stableGesture] || 0;
        if (nowMs - lastAt >= cooldown) {
          lastActionAt[stableGesture] = nowMs;
          const mapped = config.actions?.[stableGesture];
          if (mapped && mapped !== "none") {
            triggeredAction = mapped;
          }
        }
      }

      return {
        gesture: stableGesture,
        prevGesture,
        isPinching,
        triggeredAction,
      };
    },
  };
}
