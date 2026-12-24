/**
 * Text-to-viseme & avatar control tag utilities for JarvisCore3D.
 * Drives spelling-accurate mouth morphs (Lower_Lip_Drop, Mouth_Pucker_O,
 * Mouth_Wide_EE, Lip_Press, Upper_Lip_Raise) without altering robot.glb.
 */

const VALID_EMOTIONS = new Set(["normal", "happy", "calm", "curious", "serious", "alert"]);
const VALID_GESTURES = new Set([
  "Hello_Wave",
  "Welcome_Gesture",
  "Thumbs_Up",
  "Pointing",
  "Arm_Raise",
  "Hand_Open_Close",
  "Look_Around",
  "Upper_Body_Turn",
]);

const TAG_REGEX = /^\s*\[\[([^\]]+)\]\]\s*/;
const LEAKED_HEADER_RE =
  /(?:^|\n)###\s*(?:RECOMMENDED ACTION|USER TASK|EPISODIC MEMORY|REFERENCE MATERIAL|SYSTEM MESSAGE)\s*:?(?:\n(?!\s*\n).*)*/gi;
const INTERNAL_CTX_RE = /<internal_context>[\s\S]*?<\/internal_context>/gi;
const LEAKED_TOOL_RESULT_RE =
  /(?:^|\n)\[(?:TOOL RESULT for [^\]]+|NOTICE)\]\s*:?(?:\n(?!\s*\n).*)*/gi;
const LEAKED_INSTRUCTION_RE =
  /(?:^|\n)Interpret the result above and respond to Biruk[^\n]*(?:\n|$)/gi;
const RAW_TOOL_JSON_RE =
  /```(?:json)?\s*\{\s*"(?:tool|command|function|action)"\s*:[\s\S]*?\}\s*```|\{\s*"(?:tool|command|function|action)"\s*:\s*"[^"]+"\s*,\s*"(?:arguments|args|parameters)"\s*:\s*\{[\s\S]*?\}\s*\}/gi;

/**
 * Extract optional [[emotion:..., gesture:...]] control tag and strip any
 * leaked internal prompt headers from streamed assistant text.
 */
export function parseAssistantOutput(rawText = "") {
  let text = String(rawText || "");
  let emotion = "normal";
  let gesture = null;

  const tagMatch = text.match(TAG_REGEX);
  if (tagMatch) {
    const body = tagMatch[1];
    text = text.slice(tagMatch[0].length);

    const emoMatch = body.match(/emotion\s*:\s*([a-zA-Z_]+)/i);
    if (emoMatch) {
      const candidate = emoMatch[1].toLowerCase();
      if (VALID_EMOTIONS.has(candidate)) {
        emotion = candidate;
      }
    }

    const gestMatch = body.match(/gesture\s*:\s*([a-zA-Z0-9_]+)/i);
    if (gestMatch) {
      const candidate = gestMatch[1];
      if (candidate.toLowerCase() !== "none" && VALID_GESTURES.has(candidate)) {
        gesture = candidate;
      }
    }
  } else if (/^\s*\[\[[^\]]*$/.test(text)) {
    // Tag is still mid-stream before closing ]]; hide partial tag from UI
    return { cleanText: "", emotion, gesture, pendingTag: true };
  }

  text = text
    .replace(/\r\n/g, "\n")
    .replace(INTERNAL_CTX_RE, "")
    .replace(LEAKED_HEADER_RE, "")
    .replace(LEAKED_TOOL_RESULT_RE, "")
    .replace(LEAKED_INSTRUCTION_RE, "\n")
    .replace(RAW_TOOL_JSON_RE, "")
    .replace(/\n{3,}/g, "\n\n")
    .trimStart();

  // Unwrap accidental conversational JSON wrappers like {"response": "Hello!"}
  const trimmed = text.trim();
  if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
    try {
      const obj = JSON.parse(trimmed);
      if (obj && typeof obj === "object") {
        for (const k of ["response", "answer", "message", "reply", "text", "content"]) {
          if (typeof obj[k] === "string" && obj[k].trim()) {
            text = obj[k].trim();
            break;
          }
        }
      }
    } catch {
      // ignore partial JSON while streaming
    }
  }
  return { cleanText: text, emotion, gesture, pendingTag: false };
}

/**
 * Viseme weights matching robot.glb morph target names.
 */
function charPairToViseme(pair) {
  const c0 = pair[0];
  // Digraphs first
  if (pair === "th" || pair === "sh" || pair === "ch") {
    return { Upper_Lip_Raise: 0.62, Mouth_Pucker_O: 0.35, Lower_Lip_Drop: 0.25, jaw: 0.22 };
  }
  if (pair === "oo" || pair === "ou" || pair === "ow") {
    return { Mouth_Pucker_O: 0.85, Lower_Lip_Drop: 0.35, jaw: 0.32 };
  }
  if (pair === "ee" || pair === "ea" || pair === "ie") {
    return { Mouth_Wide_EE: 0.82, Lower_Lip_Drop: 0.25, jaw: 0.24 };
  }

  // Bilabials (lips pressed closed)
  if (c0 === "b" || c0 === "m" || c0 === "p") {
    return { Lip_Press: 0.9, jaw: 0.02 };
  }
  // Labiodentals & sibilants
  if (c0 === "f" || c0 === "v" || c0 === "s" || c0 === "z") {
    return { Upper_Lip_Raise: 0.72, Lower_Lip_Drop: 0.15, jaw: 0.14 };
  }
  // Rounded vowels & glides
  if (c0 === "o" || c0 === "u" || c0 === "w" || c0 === "q") {
    return { Mouth_Pucker_O: 0.8, Lower_Lip_Drop: 0.3, jaw: 0.3 };
  }
  // Wide front vowels
  if (c0 === "e" || c0 === "i" || c0 === "y") {
    return { Mouth_Wide_EE: 0.75, Lower_Lip_Drop: 0.28, jaw: 0.25 };
  }
  // Open vowels
  if (c0 === "a") {
    return { Lower_Lip_Drop: 0.85, jaw: 0.52 };
  }
  // Alveolar/velar consonants
  if ("tdnlrkgcjhx".includes(c0)) {
    return { Lower_Lip_Drop: 0.42, Upper_Lip_Raise: 0.22, jaw: 0.28 };
  }
  // Spaces & punctuation = brief breath/pause
  return { jaw: 0.0 };
}

/**
 * Build a normalized viseme timeline from spoken text for the given audio duration.
 */
export function buildVisemeTimeline(text, durationSec) {
  const clean = String(text || "")
    .replace(/```[\s\S]*?```/g, "")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/[*_#~>•\[\]{}()]/g, "")
    .toLowerCase()
    .trim();

  if (!clean || !durationSec || durationSec <= 0) {
    return { duration: 0, frames: [] };
  }

  const tokens = [];
  for (let i = 0; i < clean.length; i++) {
    const ch = clean[i];
    const next = clean[i + 1] || "";
    const pair = ch + next;
    if (pair === "th" || pair === "sh" || pair === "ch" || pair === "oo" || pair === "ou" || pair === "ow" || pair === "ee" || pair === "ea" || pair === "ie") {
      tokens.push({ viseme: charPairToViseme(pair), weight: 1.3 });
      i++;
    } else if (/[a-z]/.test(ch)) {
      tokens.push({ viseme: charPairToViseme(pair), weight: "aeiou".includes(ch) ? 1.25 : 0.9 });
    } else if (ch === "," || ch === ";" || ch === ":") {
      tokens.push({ viseme: { jaw: 0 }, weight: 1.8 });
    } else if (ch === "." || ch === "!" || ch === "?") {
      tokens.push({ viseme: { jaw: 0 }, weight: 2.6 });
    } else if (ch === " ") {
      tokens.push({ viseme: { jaw: 0.04 }, weight: 0.7 });
    }
  }

  const totalWeight = tokens.reduce((acc, t) => acc + t.weight, 0) || 1;
  const rawFrames = [];
  let t = 0;
  for (const tok of tokens) {
    const dt = (tok.weight / totalWeight) * durationSec;
    rawFrames.push({ start: t, end: t + dt, viseme: tok.viseme });
    t += dt;
  }

  // Merge ultra-short adjacent frames so mouth shapes hold naturally at syllable pace
  const minFrameSec = 0.095;
  const frames = [];
  for (const rf of rawFrames) {
    const prev = frames[frames.length - 1];
    const sameShape =
      prev &&
      prev.viseme.Lower_Lip_Drop === rf.viseme.Lower_Lip_Drop &&
      prev.viseme.Mouth_Pucker_O === rf.viseme.Mouth_Pucker_O &&
      prev.viseme.Mouth_Wide_EE === rf.viseme.Mouth_Wide_EE &&
      prev.viseme.Lip_Press === rf.viseme.Lip_Press &&
      prev.viseme.Upper_Lip_Raise === rf.viseme.Upper_Lip_Raise;
    if (prev && (sameShape || rf.end - prev.start < minFrameSec)) {
      prev.end = rf.end;
      // Prefer the more open/distinct viseme inside a merged syllable cluster
      if ((rf.viseme.jaw || 0) > (prev.viseme.jaw || 0)) {
        prev.viseme = rf.viseme;
      }
    } else {
      frames.push({ ...rf });
    }
  }

  return { duration: durationSec, frames };
}

/**
 * Sample the viseme at a given playback elapsed time (seconds).
 */
export function sampleVisemeAtTime(timeline, elapsedSec) {
  if (!timeline || !timeline.frames || timeline.frames.length === 0) return null;
  if (elapsedSec < 0 || elapsedSec > timeline.duration) return null;

  // Binary search for current frame
  let lo = 0;
  let hi = timeline.frames.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const f = timeline.frames[mid];
    if (elapsedSec < f.start) hi = mid - 1;
    else if (elapsedSec > f.end) lo = mid + 1;
    else return f.viseme;
  }
  return null;
}
