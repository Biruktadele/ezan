import * as THREE from "three";

/**
 * Priority levels for animation playback (higher number = higher priority).
 */
export const ANIM_PRIORITY = {
  IDLE: 1,
  STATE: 2, // Listening / Thinking / Processing
  SPEAKING: 3,
  GESTURE: 4, // User interaction gesture
  EXPLICIT: 5, // Explicitly requested gesture
};

/**
 * Canonical mapping from AI states to existing Blender animation clips.
 * Only uses clips that actually exist in robot.glb.
 */
const STATE_CLIP_PREFERENCE = {
  IDLE: ["Idle"],
  READY: ["Idle"],
  LISTENING: ["Idle"],
  THINKING: ["Look_Around", "Idle"],
  ANALYZING: ["Look_Around", "Idle"],
  PROCESSING: ["Idle"],
  SPEAKING: ["Idle"],
  STOPPED: ["Idle"],
};

export const AVAILABLE_GESTURES = [
  "Hello_Wave",
  "Welcome_Gesture",
  "Thumbs_Up",
  "Pointing",
  "Arm_Raise",
  "Hand_Open_Close",
  "Look_Around",
  "Upper_Body_Turn",
];

/**
 * Manages a single THREE.AnimationMixer for the loaded robot.glb model:
 * - Discovers and caches existing AnimationActions
 * - Smoothly crossfades between states and one-shot gestures
 * - Enforces priority so lower-priority state changes don't interrupt active gestures
 * - Automatically returns to the current state's base animation when a gesture finishes
 */
export function createRobotAnimationController(root, clips = []) {
  const mixer = new THREE.AnimationMixer(root);
  const actions = new Map();
  const clipInfo = [];

  for (const clip of clips) {
    if (!clip || !clip.name) continue;
    const action = mixer.clipAction(clip);
    actions.set(clip.name, action);
    clipInfo.push({
      name: clip.name,
      duration: Number(clip.duration.toFixed(2)),
      tracks: clip.tracks.length,
    });
  }

  let currentAction = null;
  let currentName = null;
  let currentPriority = ANIM_PRIORITY.IDLE;
  let activeGestureName = null;
  let desiredState = "IDLE";

  const resolveStateClip = (state) => {
    const key = (state || "IDLE").toUpperCase();
    const candidates = STATE_CLIP_PREFERENCE[key] || ["Idle"];
    for (const name of candidates) {
      if (actions.has(name)) return name;
    }
    return clipInfo[0]?.name || null;
  };

  const transitionTo = (name, { loop = THREE.LoopRepeat, fade = 0.35, priority = ANIM_PRIORITY.IDLE } = {}) => {
    if (!name || !actions.has(name)) return false;
    const nextAction = actions.get(name);

    if (currentAction === nextAction && loop === THREE.LoopRepeat) {
      currentPriority = priority;
      return true;
    }

    nextAction.enabled = true;
    nextAction.setEffectiveTimeScale(1);
    nextAction.setEffectiveWeight(1);
    nextAction.setLoop(loop, loop === THREE.LoopOnce ? 1 : Infinity);
    nextAction.clampWhenFinished = loop === THREE.LoopOnce;
    nextAction.reset();

    if (currentAction && currentAction !== nextAction) {
      currentAction.crossFadeTo(nextAction, fade, true);
      nextAction.play();
    } else {
      nextAction.play();
    }

    currentAction = nextAction;
    currentName = name;
    currentPriority = priority;
    return true;
  };

  const onFinished = (event) => {
    if (!activeGestureName) return;
    if (event.action === actions.get(activeGestureName)) {
      activeGestureName = null;
      currentPriority = ANIM_PRIORITY.IDLE;
      // Smoothly return to the current application state's base animation
      const baseClip = resolveStateClip(desiredState);
      const statePriority =
        desiredState === "SPEAKING"
          ? ANIM_PRIORITY.SPEAKING
          : desiredState === "IDLE" || desiredState === "READY"
          ? ANIM_PRIORITY.IDLE
          : ANIM_PRIORITY.STATE;
      transitionTo(baseClip, {
        loop: THREE.LoopRepeat,
        fade: 0.45,
        priority: statePriority,
      });
    }
  };

  mixer.addEventListener("finished", onFinished);

  // Start immediately in Idle if present
  const initialClip = resolveStateClip("IDLE");
  if (initialClip) {
    transitionTo(initialClip, {
      loop: THREE.LoopRepeat,
      fade: 0.25,
      priority: ANIM_PRIORITY.IDLE,
    });
  }

  return {
    clipInfo,
    hasClip: (name) => actions.has(name),
    getCurrentName: () => currentName,

    setState(rawState) {
      desiredState = (rawState || "IDLE").toUpperCase();
      // Do not interrupt an active higher-priority gesture
      if (activeGestureName && currentPriority >= ANIM_PRIORITY.GESTURE) {
        return;
      }
      const targetClip = resolveStateClip(desiredState);
      const priority =
        desiredState === "SPEAKING"
          ? ANIM_PRIORITY.SPEAKING
          : desiredState === "IDLE" || desiredState === "READY"
          ? ANIM_PRIORITY.IDLE
          : ANIM_PRIORITY.STATE;

      transitionTo(targetClip, {
        loop: THREE.LoopRepeat,
        fade: 0.4,
        priority,
      });
    },

    playGesture(gestureName, { explicit = false } = {}) {
      if (!gestureName || !actions.has(gestureName)) return false;
      const priority = explicit ? ANIM_PRIORITY.EXPLICIT : ANIM_PRIORITY.GESTURE;

      // Prevent lower-priority gesture from interrupting an explicit gesture
      if (activeGestureName && currentPriority > priority) {
        return false;
      }
      // Prevent restarting the exact same gesture if it is already playing
      if (activeGestureName === gestureName) {
        return true;
      }

      activeGestureName = gestureName;
      return transitionTo(gestureName, {
        loop: THREE.LoopOnce,
        fade: 0.3,
        priority,
      });
    },

    update(dt) {
      mixer.update(dt);
    },

    dispose() {
      mixer.removeEventListener("finished", onFinished);
      mixer.stopAllAction();
      mixer.uncacheRoot(root);
      actions.clear();
    },
  };
}
