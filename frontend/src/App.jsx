import React, { useEffect, useRef, useState } from "react";
import { AnimatePresence, MotionConfig } from "framer-motion";
import {
  Hand,
  Mic,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  Send,
  SlidersHorizontal,
  Terminal,
  Volume2,
  VolumeX,
} from "lucide-react";
import JarvisCore3D from "./components/JarvisCore3D";
import HudBackground from "./components/HudBackground";
import WorldAccessCard from "./components/WorldAccessCard";
import ListeningWaveCard from "./components/ListeningWaveCard";
import CommandsCard from "./components/CommandsCard";
import CognitivePipelineCard from "./components/CognitivePipelineCard";
import SystemStatusCard from "./components/SystemStatusCard";
import TodayCard from "./components/TodayCard";
import MediaTemplateHoverBar from "./components/MediaTemplateHoverBar";
import VideoPreviewCard from "./components/VideoPreviewCard";
import ConversationConsole from "./components/ConversationConsole";
import DockableCard from "./components/DockableCard";
import GestureOverlay from "./components/GestureOverlay";
import { AVAILABLE_GESTURES } from "./three/robotAnimationController";
import { parseAssistantOutput } from "./three/speechLipSync";
import {
  loadGestureConfig,
  saveGestureConfig,
} from "./gestures/gestureEngine";
import { useHandGestures } from "./hooks/useHandGestures";
import { useSystemTelemetry } from "./hooks/useSystemTelemetry";
import { useVoiceInterface } from "./hooks/useVoiceInterface";

const AI_STATES = ["IDLE", "LISTENING", "THINKING", "SPEAKING", "PROCESSING"];
const PREFS_KEY = "jarvis_hud_prefs_v1";
const LAYOUT_KEY = "jarvis_hud_layout_v1";
const DEFAULT_LEFT_CARDS = ["world", "voice", "commands"];
const DEFAULT_RIGHT_CARDS = ["pipeline", "system", "today"];
const ALL_CARD_IDS = [...DEFAULT_LEFT_CARDS, ...DEFAULT_RIGHT_CARDS];
const DEFAULT_WING_WIDTH = 310;

function loadLayout() {
  try {
    const raw = localStorage.getItem(LAYOUT_KEY);
    if (!raw) return { left: DEFAULT_LEFT_CARDS, right: DEFAULT_RIGHT_CARDS, heights: {}, leftWidth: DEFAULT_WING_WIDTH, rightWidth: 305 };
    const parsed = JSON.parse(raw);
    const left = Array.isArray(parsed.left) ? parsed.left.filter((id) => ALL_CARD_IDS.includes(id)) : [];
    const right = Array.isArray(parsed.right) ? parsed.right.filter((id) => ALL_CARD_IDS.includes(id) && !left.includes(id)) : [];
    // Ensure all 6 cards exist even if older/corrupted storage is loaded
    const placed = new Set([...left, ...right]);
    for (const id of DEFAULT_LEFT_CARDS) if (!placed.has(id)) left.push(id);
    for (const id of DEFAULT_RIGHT_CARDS) if (!placed.has(id)) right.push(id);
    return {
      left,
      right,
      heights: parsed.heights && typeof parsed.heights === "object" ? parsed.heights : {},
      leftWidth: Number.isFinite(Number(parsed.leftWidth)) ? Math.min(560, Math.max(250, Number(parsed.leftWidth))) : DEFAULT_WING_WIDTH,
      rightWidth: Number.isFinite(Number(parsed.rightWidth)) ? Math.min(560, Math.max(250, Number(parsed.rightWidth))) : 305,
    };
  } catch {
    return { left: DEFAULT_LEFT_CARDS, right: DEFAULT_RIGHT_CARDS, heights: {}, leftWidth: DEFAULT_WING_WIDTH, rightWidth: 305 };
  }
}

function loadPrefs() {
  try {
    const raw = localStorage.getItem(PREFS_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export default function App() {
  const saved = loadPrefs();
  const initialLayout = loadLayout();
  const [coreState, setCoreState] = useState("IDLE");
  const [activeCommand, setActiveCommand] = useState(null);
  const [voiceOn, setVoiceOn] = useState(saved.voiceOn ?? true);
  const [leftOpen, setLeftOpen] = useState(saved.leftOpen ?? true);
  const [rightOpen, setRightOpen] = useState(saved.rightOpen ?? true);
  const [layout, setLayout] = useState(initialLayout);
  const [resizingSide, setResizingSide] = useState(null); // "left" | "right" | null
  const [draggedCardId, setDraggedCardId] = useState(null);
  const [attachedMedia, setAttachedMedia] = useState([]);
  const [mediaRecs, setMediaRecs] = useState(["promo_card", "viral_reel", "tech_explainer"]);
  const [activeStudioPlan, setActiveStudioPlan] = useState(null);
  const [fileDragActive, setFileDragActive] = useState(false);
  const fileInputRef = useRef(null);
  const usedVideoStudioRef = useRef(new Set());
  const [dropTargetId, setDropTargetId] = useState(null);
  const [dropWing, setDropWing] = useState(null);
  const [bgEffects, setBgEffects] = useState(saved.bgEffects ?? true);
  const [gestureEnabled, setGestureEnabled] = useState(false);
  const [gestureConfig, setGestureConfig] = useState(loadGestureConfig);
  const [gesturePaused, setGesturePaused] = useState(false);
  const [grabbedCardId, setGrabbedCardId] = useState(null);
  const gestureDragRef = useRef({
    grabbedCardId: null,
    grabbedButton: null,
    startX: 0,
    startY: 0,
    dragging: false,
    hoverCardId: null,
    hoverWing: null,
  });
  const [prefsOpen, setPrefsOpen] = useState(false);
  const [gestureRequest, setGestureRequest] = useState(null);
  const [emotion, setEmotion] = useState("normal");
  const [consoleOpen, setConsoleOpen] = useState(false);

  useEffect(() => {
    try {
      localStorage.setItem(
        PREFS_KEY,
        JSON.stringify({ voiceOn, leftOpen, rightOpen, bgEffects })
      );
    } catch {
      // ignore storage errors
    }
  }, [voiceOn, leftOpen, rightOpen, bgEffects]);

  useEffect(() => {
    try {
      localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
    } catch {
      // ignore storage errors
    }
  }, [layout]);

  useEffect(() => {
    saveGestureConfig(gestureConfig);
  }, [gestureConfig]);

  const handleGestureFrame = ({
    hand,
    cursorPx,
    gesture,
    prevGesture,
    isPinching,
    triggeredAction,
  }) => {
    // Handle discrete gesture actions (Open Palm / Closed Fist / Victory)
    if (triggeredAction === "pause") {
      setGesturePaused(true);
      gestureDragRef.current = {
        grabbedCardId: null,
        grabbedButton: null,
        startX: 0,
        startY: 0,
        dragging: false,
        hoverCardId: null,
        hoverWing: null,
      };
      setGrabbedCardId(null);
      setDraggedCardId(null);
      setDropTargetId(null);
      setDropWing(null);
      return;
    }
    if (triggeredAction === "stop_all") {
      interruptSpeech();
      handleCancelStream();
      gestureDragRef.current.grabbedCardId = null;
      gestureDragRef.current.dragging = false;
      setGrabbedCardId(null);
      setDraggedCardId(null);
      setDropTargetId(null);
      setDropWing(null);
      return;
    }
    if (triggeredAction === "stop_voice") {
      interruptSpeech();
      return;
    }
    if (triggeredAction === "cancel_stream") {
      handleCancelStream();
      return;
    }
    if (triggeredAction === "toggle_console") {
      setConsoleOpen((v) => !v);
      return;
    }
    if (triggeredAction === "toggle_mic") {
      toggleMic();
      return;
    }

    // Resume interaction smoothly when returning to Point or Pinch
    if (gesturePaused && (gesture === "POINT" || gesture === "PINCH")) {
      setGesturePaused(false);
    }

    const gd = gestureDragRef.current;

    // Hand lost — safely cancel active drag without dropping randomly
    if (!hand || !cursorPx) {
      if (gd.grabbedCardId || gd.dragging) {
        gd.grabbedCardId = null;
        gd.grabbedButton = null;
        gd.dragging = false;
        setGrabbedCardId(null);
        setDraggedCardId(null);
        setDropTargetId(null);
        setDropWing(null);
      }
      return;
    }

    if (gesturePaused) return;

    const findTargetsAt = (x, y) => {
      const els = document.elementsFromPoint(x, y) || [];
      let btn = null;
      let cardId = null;
      let wingSide = null;
      for (const el of els) {
        if (!btn && (el.tagName === "BUTTON" || el.getAttribute?.("role") === "button")) {
          btn = el;
        }
        if (!cardId && el.dataset?.dockCard) {
          cardId = el.dataset.dockCard;
        }
        if (!wingSide && el.dataset?.wingSide) {
          wingSide = el.dataset.wingSide;
        }
      }
      return { btn, cardId, wingSide };
    };

    // Start pinch: latch button OR dockable card under cursor
    if (gesture === "PINCH" && prevGesture !== "PINCH") {
      const { btn, cardId } = findTargetsAt(cursorPx.x, cursorPx.y);
      gd.startX = cursorPx.x;
      gd.startY = cursorPx.y;
      gd.dragging = false;
      gd.grabbedButton = btn || null;
      gd.grabbedCardId = btn ? null : cardId;
      if (gd.grabbedCardId) {
        setGrabbedCardId(gd.grabbedCardId);
      }
      return;
    }

    // Active pinch-move: drag grabbed card across wings & reorder
    if (isPinching && gd.grabbedCardId) {
      const moved = Math.hypot(cursorPx.x - gd.startX, cursorPx.y - gd.startY);
      if (!gd.dragging && moved > 18) {
        gd.dragging = true;
        setDraggedCardId(gd.grabbedCardId);
      }
      if (gd.dragging) {
        const { cardId, wingSide } = findTargetsAt(cursorPx.x, cursorPx.y);
        const targetCard = cardId && cardId !== gd.grabbedCardId ? cardId : null;
        const targetWing = wingSide || (cursorPx.x < window.innerWidth / 2 ? "left" : "right");
        gd.hoverCardId = targetCard;
        gd.hoverWing = targetWing;
        setDropTargetId(targetCard);
        setDropWing(targetWing);
      }
      return;
    }

    // Release pinch: execute drop OR click button
    if (gesture === "PINCH_RELEASE") {
      if (gd.dragging && gd.grabbedCardId) {
        const dragId = gd.grabbedCardId;
        if (gd.hoverCardId) {
          handleDropOnCard(dragId, gd.hoverCardId, gd.hoverWing || "left");
        } else if (gd.hoverWing) {
          setDraggedCardId(null);
          setDropTargetId(null);
          setDropWing(null);
          setLayout((prev) => {
            const left = prev.left.filter((id) => id !== dragId);
            const right = prev.right.filter((id) => id !== dragId);
            (gd.hoverWing === "left" ? left : right).push(dragId);
            return { ...prev, left, right };
          });
        }
      } else if (gd.grabbedButton && !gd.grabbedButton.disabled) {
        gd.grabbedButton.click();
      }
      gd.grabbedCardId = null;
      gd.grabbedButton = null;
      gd.dragging = false;
      gd.hoverCardId = null;
      gd.hoverWing = null;
      setGrabbedCardId(null);
      setDraggedCardId(null);
      setDropTargetId(null);
      setDropWing(null);
    }
  };

  const handGestures = useHandGestures({
    enabled: gestureEnabled,
    config: gestureConfig,
    onGestureFrame: handleGestureFrame,
  });

  const startWingResize = (e, side) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = side === "left" ? layout.leftWidth : layout.rightWidth;
    setResizingSide(side);
    const onMove = (mv) => {
      const delta = side === "left" ? mv.clientX - startX : startX - mv.clientX;
      const next = Math.min(560, Math.max(250, Math.round(startW + delta)));
      setLayout((prev) =>
        side === "left" ? { ...prev, leftWidth: next } : { ...prev, rightWidth: next }
      );
    };
    const onUp = () => {
      setResizingSide(null);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const resetWingWidth = (side) => {
    setLayout((prev) =>
      side === "left"
        ? { ...prev, leftWidth: DEFAULT_WING_WIDTH }
        : { ...prev, rightWidth: 305 }
    );
  };

  const handleResizeCardHeight = (cardId, nextH) => {
    setLayout((prev) => ({
      ...prev,
      heights: { ...prev.heights, [cardId]: nextH },
    }));
  };

  const handleResetCardHeight = (cardId) => {
    setLayout((prev) => {
      const nextHeights = { ...prev.heights };
      delete nextHeights[cardId];
      return { ...prev, heights: nextHeights };
    });
  };

  const handleDropOnCard = (dragId, targetId, targetSide) => {
    setDraggedCardId(null);
    setDropTargetId(null);
    setDropWing(null);
    if (!dragId || !ALL_CARD_IDS.includes(dragId) || dragId === targetId) return;
    setLayout((prev) => {
      const left = prev.left.filter((id) => id !== dragId);
      const right = prev.right.filter((id) => id !== dragId);
      const dest = targetSide === "left" ? left : right;
      const idx = dest.indexOf(targetId);
      if (idx === -1) dest.push(dragId);
      else dest.splice(idx, 0, dragId);
      return { ...prev, left, right };
    });
  };

  const handleDropOnWing = (e, targetSide) => {
    e.preventDefault();
    const dragId = e.dataTransfer.getData("text/plain") || draggedCardId;
    setDraggedCardId(null);
    setDropTargetId(null);
    setDropWing(null);
    if (!dragId || !ALL_CARD_IDS.includes(dragId)) return;
    setLayout((prev) => {
      const left = prev.left.filter((id) => id !== dragId);
      const right = prev.right.filter((id) => id !== dragId);
      const dest = targetSide === "left" ? left : right;
      dest.push(dragId);
      return { ...prev, left, right };
    });
  };

  const resetFullLayout = () => {
    setLayout({
      left: DEFAULT_LEFT_CARDS,
      right: DEFAULT_RIGHT_CARDS,
      heights: {},
      leftWidth: DEFAULT_WING_WIDTH,
      rightWidth: 305,
    });
    setLeftOpen(true);
    setRightOpen(true);
  };

  useEffect(() => {
    const onGlobalKey = (e) => {
      if (e.key === "Escape") {
        if (prefsOpen) setPrefsOpen(false);
        else if (consoleOpen) setConsoleOpen(false);
      }
    };
    window.addEventListener("keydown", onGlobalKey);
    return () => window.removeEventListener("keydown", onGlobalKey);
  }, [prefsOpen, consoleOpen]);
  const [prompt, setPrompt] = useState("");
  const [cmdHistory, setCmdHistory] = useState([]);
  const [histIdx, setHistIdx] = useState(-1);
  const [messages, setMessages] = useState([]);
  const [streamStatus, setStreamStatus] = useState(null);
  const [activeTool, setActiveTool] = useState(null);
  const [activeRequestId, setActiveRequestId] = useState(null);

  const { telemetry, connectionState, history, alerts } = useSystemTelemetry(2500);
  const activeReqRef = useRef(null);
  const reqToMsgRef = useRef(new Map());
  const streamTextRef = useRef(new Map());
  const triggeredGestureReqRef = useRef(new Set());
  const emotionResetTimerRef = useRef(null);
  const submitTurnRef = useRef(null);

  const {
    voiceState,
    muted,
    recognizedText,
    voiceError,
    deviceInfo,
    canReplay,
    analyserRef,
    speechSyncRef,
    startListening,
    stopListening,
    toggleMute,
    speakText,
    interruptSpeech,
    replayLastSpeech,
  } = useVoiceInterface({
    voiceEnabled: voiceOn,
    onTranscript: (text) => submitTurnRef.current?.(text),
  });

  const voiceOnRef = useRef(voiceOn);
  const speakTextRef = useRef(speakText);
  useEffect(() => {
    voiceOnRef.current = voiceOn;
  }, [voiceOn]);
  useEffect(() => {
    speakTextRef.current = speakText;
  }, [speakText]);

  // Keep central 3D robot & pipeline synchronized with real voice & error state
  const effectiveCoreState =
    voiceState === "ERROR"
      ? "ERROR"
      : voiceState === "LISTENING"
      ? "LISTENING"
      : voiceState === "TRANSCRIBING"
      ? "PROCESSING"
      : voiceState === "SPEAKING"
      ? "SPEAKING"
      : coreState;

  useEffect(() => {
    const bridge = typeof window !== "undefined" ? window.jarvisDesktop : null;
    if (!bridge?.onAiChatEvent) return undefined;

    const unsubscribe = bridge.onAiChatEvent((evt) => {
      const msgId = reqToMsgRef.current.get(evt.requestId);
      if (!msgId) return;

      if (evt.type === "status") {
        setStreamStatus(evt.status);
        if (evt.status === "INITIALIZING" || evt.status === "PROCESSING_REQUEST") {
          setCoreState("THINKING");
        } else if (evt.status === "GENERATING") {
          setCoreState("PROCESSING");
        }
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msgId ? { ...m, model: evt.model || m.model, status: "receiving" } : m
          )
        );
      } else if (evt.type === "tool_start") {
        setActiveTool(evt.tool);
        setCoreState("PROCESSING");
        if (evt.tool === "video_studio") {
          usedVideoStudioRef.current.add(evt.requestId);
        } else if (evt.tool === "see_camera" || evt.tool === "see_screen" || evt.tool === "recall_memories") {
          triggerGesture("Look_Around");
        } else if (evt.tool === "open_application" || evt.tool === "search_web") {
          triggerGesture("Pointing");
        } else if (evt.tool === "remember_memory" || evt.tool === "git_auto_commit") {
          triggerGesture("Thumbs_Up");
        }
      } else if (evt.type === "chunk") {
        setActiveTool(null);
        setCoreState("PROCESSING");
        const nextRaw = (streamTextRef.current.get(evt.requestId) || "") + evt.content;
        streamTextRef.current.set(evt.requestId, nextRaw);
        const parsed = parseAssistantOutput(nextRaw);
        if (!parsed.pendingTag) {
          if (parsed.emotion && parsed.emotion !== "normal") {
            setEmotion(parsed.emotion);
          }
          if (parsed.gesture && !triggeredGestureReqRef.current.has(evt.requestId)) {
            triggeredGestureReqRef.current.add(evt.requestId);
            triggerGesture(parsed.gesture);
          }
        }
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msgId
              ? { ...m, text: parsed.cleanText, model: evt.model || m.model, status: "receiving" }
              : m
          )
        );
      } else if (evt.type === "done") {
        reqToMsgRef.current.delete(evt.requestId);
        triggeredGestureReqRef.current.delete(evt.requestId);
        const rawReply = streamTextRef.current.get(evt.requestId) || "";
        streamTextRef.current.delete(evt.requestId);
        const parsed = parseAssistantOutput(rawReply);
        const cleanReply = parsed.cleanText;
        activeReqRef.current = null;
        setActiveRequestId(null);
        setStreamStatus(null);
        setActiveTool(null);
        setCoreState("IDLE");
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msgId
              ? { ...m, text: cleanReply || m.text, model: evt.model || m.model, status: "completed" }
              : m
          )
        );
        if (parsed.emotion && parsed.emotion !== "normal") {
          setEmotion(parsed.emotion);
          if (emotionResetTimerRef.current) clearTimeout(emotionResetTimerRef.current);
          emotionResetTimerRef.current = setTimeout(() => setEmotion("normal"), 5000);
        }
        if (usedVideoStudioRef.current.has(evt.requestId)) {
          usedVideoStudioRef.current.delete(evt.requestId);
          fetch("http://127.0.0.1:8000/api/studio/latest")
            .then((r) => r.json())
            .then((d) => {
              if (d?.ok && d.plan) setActiveStudioPlan(d.plan);
            })
            .catch(() => {});
        }
        if (voiceOnRef.current && cleanReply.trim()) {
          speakTextRef.current?.(cleanReply);
        }
      } else if (evt.type === "cancelled") {
        reqToMsgRef.current.delete(evt.requestId);
        activeReqRef.current = null;
        setActiveRequestId(null);
        setStreamStatus(null);
        setActiveTool(null);
        setCoreState("IDLE");
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msgId
              ? { ...m, text: m.text || "Response generation cancelled.", status: "cancelled" }
              : m
          )
        );
      } else if (evt.type === "error") {
        reqToMsgRef.current.delete(evt.requestId);
        activeReqRef.current = null;
        setActiveRequestId(null);
        setStreamStatus(null);
        setActiveTool(null);
        setCoreState("IDLE");
        setMessages((prev) =>
          prev.map((m) =>
            m.id === msgId
              ? { ...m, text: evt.message, errorCode: evt.code, status: "failed" }
              : m
          )
        );
      }
    });

    return () => {
      unsubscribe();
      if (activeReqRef.current) {
        bridge.cancelAiChat?.(activeReqRef.current);
      }
    };
  }, []);

  const triggerGesture = (name, explicit = false) => {
    setGestureRequest({ name, explicit, id: Date.now() + Math.random() });
  };

  const handleUploadFiles = async (fileList) => {
    const files = Array.from(fileList || []).filter(
      (f) => f && (/^(image|video)\//i.test(f.type) || /\.(mp4|mov|mkv|webm|avi|png|jpe?g|webp)$/i.test(f.name))
    );
    if (!files.length) return;

    const uploaded = [];
    let lastRecs = ["promo_card", "viral_reel", "tech_explainer"];
    for (const file of files.slice(0, 6)) {
      try {
        const b64 = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => {
            const str = String(reader.result || "");
            resolve(str.includes(",") ? str.split(",", 2)[1] : str);
          };
          reader.onerror = reject;
          reader.readAsDataURL(file);
        });
        const res = await fetch("http://127.0.0.1:8000/api/media/upload", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ filename: file.name, contentBase64: b64 }),
        });
        const data = await res.json();
        if (data.ok) {
          uploaded.push({ path: data.path, name: data.name, kind: data.kind });
          if (Array.isArray(data.recommendedTemplates)) lastRecs = data.recommendedTemplates;
        }
      } catch {
        // ignore failed file
      }
    }

    if (!uploaded.length) return;
    setAttachedMedia((prev) => [...prev, ...uploaded].slice(-8));
    setMediaRecs(lastRecs);
    setConsoleOpen(true);

    // Proactively ask Biruk right away if he didn't type an edit command!
    if (!prompt.trim()) {
      const vidN = uploaded.filter((u) => u.kind === "video").length;
      const imgN = uploaded.filter((u) => u.kind === "image").length;
      const what = [
        vidN ? `${vidN} video${vidN > 1 ? "s" : ""}` : null,
        imgN ? `${imgN} image${imgN > 1 ? "s" : ""}` : null,
      ]
        .filter(Boolean)
        .join(" and ");
      const askText = `I received ${what}, Sir. Click **Auto Edit — Let AI Choose Best** to let me pick the optimal template & effects from the full library and render a live preview right here, or jump straight to **Live** / **Kdenlive**.`;
      setMessages((prev) => [
        ...prev,
        {
          id: `media_${Date.now()}`,
          role: "assistant",
          text: askText,
          status: "completed",
          timestamp: Date.now(),
        },
      ]);
      if (voiceOnRef.current) {
        speakTextRef.current?.(
          `I received ${what}, Sir. Would you like me to edit it into a video? Hover a template to preview.`
        );
      }
      triggerGesture("Pointing");
    }
  };

  const dispatchAiRequest = (historyForApi, assistantMsgId) => {
    const bridge = typeof window !== "undefined" ? window.jarvisDesktop : null;
    if (!bridge?.startAiChat) {
      setCoreState("IDLE");
      setStreamStatus(null);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsgId
            ? {
                ...m,
                status: "failed",
                errorCode: "BACKEND_DISCONNECTED",
                text: "Desktop AI bridge unavailable in browser preview mode.",
              }
            : m
        )
      );
      return;
    }

    if (activeReqRef.current) {
      bridge.cancelAiChat?.(activeReqRef.current);
    }

    const requestId = `req_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    activeReqRef.current = requestId;
    reqToMsgRef.current.set(requestId, assistantMsgId);
    setActiveRequestId(requestId);
    setStreamStatus("INITIALIZING");
    setCoreState("THINKING");

    const activeModel =
      telemetry?.ai?.activeModel && telemetry.ai.activeModel !== "N/A"
        ? telemetry.ai.activeModel
        : null;

    bridge.startAiChat({
      requestId,
      model: activeModel,
      messages: historyForApi,
    });
  };

  const submitUserTurn = (userText, commandLabel = null) => {
    const clean = userText.trim();
    if (!clean) return;

    if (commandLabel) {
      setActiveCommand(commandLabel);
    }

    const lower = clean.toLowerCase();
    if (/^(hi|hello|hey|greetings|good morning|good evening)\b/.test(lower)) {
      triggerGesture("Hello_Wave");
    } else if (commandLabel === "OPEN APPS" || commandLabel === "SEARCH WEB") {
      triggerGesture("Pointing");
    }

    const now = Date.now();
    const attached = attachedMedia;
    const displayText =
      attached.length > 0
        ? `${clean}\n\n*Attached: ${attached.map((a) => a.name).join(", ")}*`
        : clean;
    const apiContent =
      attached.length > 0
        ? `${clean}\n\n[ATTACHED MEDIA FILES — pass primary as input_path and remaining as extra_paths to video_studio/video_edit, or use with telegram_control/gmail_control/discord_control as requested]\n` +
          attached.map((a, idx) => `- ${idx === 0 ? "primary" : "extra"} (${a.kind}): ${a.path}`).join("\n")
        : clean;

    const userMsg = {
      id: `u_${now}`,
      role: "user",
      text: displayText,
      timestamp: now,
      status: "completed",
    };
    const assistantId = `a_${now + 1}`;
    const assistantPlaceholder = {
      id: assistantId,
      role: "assistant",
      text: "",
      timestamp: now + 1,
      status: "sending",
      promptText: apiContent,
      model:
        telemetry?.ai?.activeModel && telemetry.ai.activeModel !== "N/A"
          ? telemetry.ai.activeModel
          : undefined,
    };

    const nextHistory = [
      ...messages
        .filter((m) => m.status !== "failed" && m.status !== "cancelled" && m.text)
        .map((m) => ({ role: m.role, content: m.text })),
      { role: "user", content: apiContent },
    ];

    setConsoleOpen(true);
    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    dispatchAiRequest(nextHistory, assistantId);
  };

  submitTurnRef.current = submitUserTurn;

  const handleRetryMessage = (failedMsg) => {
    if (!failedMsg?.promptText) return;
    const historyUpToPrompt = [
      ...messages
        .filter((m) => m.id !== failedMsg.id && m.status === "completed" && m.text)
        .map((m) => ({ role: m.role, content: m.text })),
    ];
    if (!historyUpToPrompt.length || historyUpToPrompt[historyUpToPrompt.length - 1].content !== failedMsg.promptText) {
      historyUpToPrompt.push({ role: "user", content: failedMsg.promptText });
    }
    setMessages((prev) =>
      prev.map((m) =>
        m.id === failedMsg.id ? { ...m, text: "", errorCode: undefined, status: "sending" } : m
      )
    );
    dispatchAiRequest(historyUpToPrompt, failedMsg.id);
  };

  const handleRegenerateMessage = (assistantMsg) => {
    const idx = messages.findIndex((m) => m.id === assistantMsg.id);
    if (idx === -1) return;
    const historyBefore = messages
      .slice(0, idx)
      .filter((m) => m.status === "completed" && m.text)
      .map((m) => ({ role: m.role, content: m.text }));
    if (historyBefore.length === 0) return;

    setMessages((prev) =>
      prev.map((m) =>
        m.id === assistantMsg.id ? { ...m, text: "", errorCode: undefined, status: "sending" } : m
      )
    );
    dispatchAiRequest(historyBefore, assistantMsg.id);
  };

  const handleCancelStream = () => {
    if (!activeReqRef.current) return;
    window.jarvisDesktop?.cancelAiChat?.(activeReqRef.current);
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    const clean = prompt.trim();
    if (!clean) return;
    setCmdHistory((prev) => [...prev, clean]);
    setHistIdx(-1);
    setPrompt("");
    submitUserTurn(clean);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
      return;
    }
    if (e.key === "ArrowUp" && cmdHistory.length > 0 && !prompt.includes("\n")) {
      e.preventDefault();
      const nextIdx = histIdx === -1 ? cmdHistory.length - 1 : Math.max(0, histIdx - 1);
      setHistIdx(nextIdx);
      setPrompt(cmdHistory[nextIdx]);
    } else if (e.key === "ArrowDown" && histIdx !== -1) {
      e.preventDefault();
      if (histIdx < cmdHistory.length - 1) {
        const nextIdx = histIdx + 1;
        setHistIdx(nextIdx);
        setPrompt(cmdHistory[nextIdx]);
      } else {
        setHistIdx(-1);
        setPrompt("");
      }
    }
  };

  const toggleMic = () => {
    if (muted) return;
    if (voiceState === "LISTENING") {
      stopListening();
    } else {
      startListening();
    }
  };

  const cycleAiState = () => {
    const idx = AI_STATES.indexOf(coreState);
    setCoreState(AI_STATES[(idx + 1) % AI_STATES.length]);
  };

  return (
    <MotionConfig reducedMotion="user">
    <div className="relative w-screen h-screen overflow-hidden bg-[#030811] text-[#E5F7FF] flex flex-col">
      <HudBackground showEffects={bgEffects} />

      {/* Minimal Top Floating Status Strip */}
      <header className="relative z-20 flex items-center justify-between px-6 pt-3 pb-1">
        <div className="flex items-center gap-2.5">
          {(() => {
            const aiLive = Boolean(telemetry?.ai?.connected);
            const gpuLive = Boolean(telemetry?.gpu?.available);
            const connecting = connectionState === "CONNECTING" && !aiLive;
            const dotClass = aiLive
              ? "bg-emerald-400 shadow-[0_0_8px_rgba(16,185,129,0.75)]"
              : connecting
              ? "bg-amber-400 shadow-[0_0_8px_rgba(245,158,11,0.75)] animate-pulse"
              : "bg-rose-400 shadow-[0_0_8px_rgba(244,63,94,0.75)]";
            const badgeClass = aiLive
              ? "bg-emerald-500/10 border-emerald-400/35 text-emerald-300"
              : connecting
              ? "bg-amber-500/10 border-amber-400/35 text-amber-300"
              : "bg-rose-500/10 border-rose-400/35 text-rose-300";
            const label = aiLive
              ? `LIVE · ${(telemetry?.ai?.activeModel || "OLLAMA").toUpperCase()}${gpuLive ? " · GPU" : ""}`
              : connecting
              ? "CONNECTING BACKEND..."
              : "AI BACKEND OFFLINE";
            return (
              <>
                <span className={`w-2 h-2 rounded-full ${dotClass}`} />
                <span className="font-display text-[11px] tracking-[0.2em] text-[#00E5FF] font-semibold">
                  MARK-VII // REACT + THREE.JS HUD
                </span>
                <span className={`text-[10px] font-mono-hud px-2 py-0.5 rounded border ${badgeClass}`}>
                  {label}
                </span>
              </>
            );
          })()}
        </div>

        <div className="flex items-center gap-1.5 relative">
          <button
            type="button"
            onClick={() => setLeftOpen((v) => !v)}
            title={leftOpen ? "Collapse Left Panel" : "Expand Left Panel"}
            aria-label={leftOpen ? "Collapse Left Panel" : "Expand Left Panel"}
            className="hud-btn p-1.5 cursor-pointer"
          >
            {leftOpen ? <PanelLeftClose className="w-3.5 h-3.5 text-[#00E5FF]" /> : <PanelLeftOpen className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setRightOpen((v) => !v)}
            title={rightOpen ? "Collapse Right Panel" : "Expand Right Panel"}
            aria-label={rightOpen ? "Collapse Right Panel" : "Expand Right Panel"}
            className="hud-btn p-1.5 cursor-pointer"
          >
            {rightOpen ? <PanelRightClose className="w-3.5 h-3.5 text-[#00E5FF]" /> : <PanelRightOpen className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={cycleAiState}
            title="Cycle AI State (IDLE / LISTENING / THINKING / SPEAKING / PROCESSING)"
            className="hud-btn px-2.5 py-1 text-[11px] font-mono-hud cursor-pointer"
          >
            State: <span className="text-[#00E5FF]">{coreState}</span>
          </button>
          <select
            aria-label="Trigger Blender Gesture"
            defaultValue=""
            onChange={(e) => {
              if (e.target.value) {
                triggerGesture(e.target.value, true);
                e.target.value = "";
              }
            }}
            className="hud-btn px-2 py-1 text-[11px] font-mono-hud cursor-pointer outline-none"
          >
            <option value="" disabled>
              Gesture...
            </option>
            {AVAILABLE_GESTURES.map((g) => (
              <option key={g} value={g} className="bg-[#071321] text-[#E5F7FF]">
                {g}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => {
              setGesturePaused(false);
              setGestureEnabled((v) => !v);
            }}
            title={gestureEnabled ? "Disable Hand Gesture Control" : "Enable Hand Gesture Control (Webcam)"}
            className={`hud-btn px-2.5 py-1 text-[11px] font-mono-hud cursor-pointer flex items-center gap-1.5 ${
              gestureEnabled ? "is-active text-emerald-200 border-emerald-400/70" : ""
            }`}
          >
            <Hand className={`w-3.5 h-3.5 ${gestureEnabled ? "text-emerald-300" : "text-[#00E5FF]"}`} />
            {gestureEnabled ? "Gestures ON" : "Gestures"}
          </button>
          <button
            onClick={() => setConsoleOpen((v) => !v)}
            className={`hud-btn px-3 py-1 text-[11px] font-mono-hud cursor-pointer flex items-center gap-1.5 ${
              consoleOpen ? "is-active" : ""
            }`}
          >
            <Terminal className="w-3.5 h-3.5 text-[#00E5FF]" />
            {consoleOpen ? "Hide Console" : "Open Console"}
          </button>
          <button
            onClick={() => {
              if (voiceOn) interruptSpeech();
              setVoiceOn((v) => !v);
            }}
            className="hud-btn px-2.5 py-1 text-[11px] font-mono-hud cursor-pointer flex items-center gap-1.5"
          >
            {voiceOn ? (
              <Volume2 className="w-3.5 h-3.5 text-[#00E5FF]" />
            ) : (
              <VolumeX className="w-3.5 h-3.5 text-rose-400" />
            )}
            {voiceOn ? "Voice UI" : "Muted"}
          </button>
          <button
            type="button"
            onClick={() => setPrefsOpen((v) => !v)}
            title="HUD Preferences"
            aria-label="HUD Preferences"
            aria-expanded={prefsOpen}
            className={`hud-btn p-1.5 cursor-pointer ${prefsOpen ? "is-active" : ""}`}
          >
            <SlidersHorizontal className="w-3.5 h-3.5 text-[#00E5FF]" />
          </button>

          {prefsOpen && (
            <div className="absolute right-0 top-9 z-40 w-56 hud-panel p-3 flex flex-col gap-2 text-xs font-mono-hud">
              <div className="hud-section-label text-[10px] pb-1 border-b border-[#00E5FF]/15">
                HUD Preferences
              </div>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Left Navigation</span>
                <input type="checkbox" checked={leftOpen} onChange={(e) => setLeftOpen(e.target.checked)} className="accent-[#00E5FF]" />
              </label>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Right Telemetry</span>
                <input type="checkbox" checked={rightOpen} onChange={(e) => setRightOpen(e.target.checked)} className="accent-[#00E5FF]" />
              </label>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Atmosphere FX</span>
                <input type="checkbox" checked={bgEffects} onChange={(e) => setBgEffects(e.target.checked)} className="accent-[#00E5FF]" />
              </label>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Voice Output</span>
                <input
                  type="checkbox"
                  checked={voiceOn}
                  onChange={(e) => {
                    if (voiceOn) interruptSpeech();
                    setVoiceOn(e.target.checked);
                  }}
                  className="accent-[#00E5FF]"
                />
              </label>
              <button
                type="button"
                onClick={() => {
                  resetFullLayout();
                  setPrefsOpen(false);
                }}
                className="mt-1 pt-1.5 border-t border-[#00E5FF]/15 text-[10px] text-[#00E5FF] hover:text-[#E5F7FF] text-left cursor-pointer"
              >
                ↺ Reset 6-Panel Layout & Sizes
              </button>

              <div className="hud-section-label text-[10px] pt-2 pb-0.5 border-t border-[#00E5FF]/15">
                Hand Gesture Config
              </div>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Camera PiP Preview</span>
                <input
                  type="checkbox"
                  checked={gestureConfig.showPip}
                  onChange={(e) => setGestureConfig((c) => ({ ...c, showPip: e.target.checked }))}
                  className="accent-[#00E5FF]"
                />
              </label>
              <label className="flex items-center justify-between cursor-pointer text-[#91A9B8] hover:text-[#E5F7FF]">
                <span>Hand Skeleton</span>
                <input
                  type="checkbox"
                  checked={gestureConfig.showSkeleton}
                  onChange={(e) => setGestureConfig((c) => ({ ...c, showSkeleton: e.target.checked }))}
                  className="accent-[#00E5FF]"
                />
              </label>
              <label className="flex flex-col gap-0.5 text-[10px] text-[#91A9B8]">
                <span>Pinch Sensitivity ({gestureConfig.pinchEnter.toFixed(3)})</span>
                <input
                  type="range"
                  min="0.03"
                  max="0.08"
                  step="0.004"
                  value={gestureConfig.pinchEnter}
                  onChange={(e) => {
                    const enter = Number(e.target.value);
                    setGestureConfig((c) => ({ ...c, pinchEnter: enter, pinchRelease: Math.min(0.11, enter + 0.024) }));
                  }}
                  className="accent-[#00E5FF]"
                />
              </label>
              <label className="flex flex-col gap-0.5 text-[10px] text-[#91A9B8]">
                <span>Cursor Speed / Smooth ({gestureConfig.smoothing.toFixed(2)})</span>
                <input
                  type="range"
                  min="0.22"
                  max="0.82"
                  step="0.04"
                  value={gestureConfig.smoothing}
                  onChange={(e) => setGestureConfig((c) => ({ ...c, smoothing: Number(e.target.value) }))}
                  className="accent-[#00E5FF]"
                />
              </label>
              <label className="flex flex-col gap-0.5 text-[10px] text-[#91A9B8]">
                <span>Reach / Active Zone ({Math.round((1 - (gestureConfig.edgePadding ?? 0.04) * 2) * 100)}%)</span>
                <input
                  type="range"
                  min="0.00"
                  max="0.24"
                  step="0.02"
                  value={gestureConfig.edgePadding ?? 0.04}
                  onChange={(e) => setGestureConfig((c) => ({ ...c, edgePadding: Number(e.target.value) }))}
                  className="accent-[#00E5FF]"
                />
              </label>
              <label className="flex items-center justify-between gap-2 text-[10px] text-[#91A9B8]">
                <span>Closed Fist</span>
                <select
                  value={gestureConfig.actions.CLOSED_FIST}
                  onChange={(e) =>
                    setGestureConfig((c) => ({ ...c, actions: { ...c.actions, CLOSED_FIST: e.target.value } }))
                  }
                  className="bg-[#030811] border border-[#00E5FF]/25 rounded px-1 py-0.5 text-[9.5px] text-[#E5F7FF]"
                >
                  <option value="stop_all">Stop All</option>
                  <option value="cancel_stream">Cancel AI</option>
                  <option value="stop_voice">Stop Voice</option>
                  <option value="none">None</option>
                </select>
              </label>
              <label className="flex items-center justify-between gap-2 text-[10px] text-[#91A9B8]">
                <span>Victory ✌️</span>
                <select
                  value={gestureConfig.actions.VICTORY}
                  onChange={(e) =>
                    setGestureConfig((c) => ({ ...c, actions: { ...c.actions, VICTORY: e.target.value } }))
                  }
                  className="bg-[#030811] border border-[#00E5FF]/25 rounded px-1 py-0.5 text-[9.5px] text-[#E5F7FF]"
                >
                  <option value="toggle_console">Toggle Console</option>
                  <option value="toggle_mic">Toggle Mic</option>
                  <option value="none">None</option>
                </select>
              </label>
            </div>
          )}
        </div>
      </header>

      {/* Main Responsive Holographic Cockpit */}
      <main
        style={{
          "--left-w": `${layout.leftWidth}px`,
          "--right-w": `${layout.rightWidth}px`,
        }}
        className={`relative z-10 flex-1 min-h-0 grid gap-4 px-5 pb-4 pt-1 items-stretch cockpit-grid ${
          leftOpen && rightOpen
            ? "has-both"
            : leftOpen
            ? "has-left"
            : rightOpen
            ? "has-right"
            : "has-none"
        } ${resizingSide ? "select-none" : ""}`}
      >
        {(() => {
          const renderCard = (cardId) => {
            switch (cardId) {
              case "world":
                return <WorldAccessCard />;
              case "voice":
                return (
                  <ListeningWaveCard
                    voiceState={voiceState}
                    coreState={effectiveCoreState}
                    analyserRef={analyserRef}
                    recognizedText={recognizedText}
                    voiceError={voiceError}
                    deviceInfo={deviceInfo}
                    muted={muted}
                    canReplay={canReplay}
                    onToggleMic={toggleMic}
                    onToggleMute={toggleMute}
                    onInterrupt={interruptSpeech}
                    onReplay={replayLastSpeech}
                  />
                );
              case "commands":
                return (
                  <CommandsCard
                    activeCommand={activeCommand}
                    coreState={coreState}
                    onTriggerCommand={(label, p) => submitUserTurn(p, label)}
                  />
                );
              case "pipeline":
                return <CognitivePipelineCard coreState={effectiveCoreState} />;
              case "system":
                return (
                  <SystemStatusCard
                    telemetry={telemetry}
                    connectionState={connectionState}
                    history={history}
                    alerts={alerts}
                    coreState={effectiveCoreState}
                  />
                );
              case "today":
                return <TodayCard />;
              default:
                return null;
            }
          };

          const renderWing = (side) => {
            const ids = side === "left" ? layout.left : layout.right;
            const wingClass = side === "left" ? "cockpit-left" : "cockpit-right";
            const isWingDrop = Boolean(draggedCardId && dropWing === side && !dropTargetId);
            return (
              <section
                data-wing-side={side}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDropWing(side);
                }}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget)) {
                    setDropWing((prev) => (prev === side ? null : prev));
                  }
                }}
                onDrop={(e) => handleDropOnWing(e, side)}
                className={`${wingClass} flex flex-col gap-3 min-h-0 overflow-y-auto hud-scroll rounded-lg pr-0.5 transition-all ${
                  isWingDrop ? "ring-1 ring-dashed ring-[#00E5FF]/60 bg-[#00E5FF]/[0.03]" : ""
                }`}
              >
                {ids.map((id) => (
                  <DockableCard
                    key={id}
                    cardId={id}
                    side={side}
                    height={layout.heights?.[id] || null}
                    onResizeHeight={handleResizeCardHeight}
                    onResetHeight={handleResetCardHeight}
                    onStartWidthResize={startWingResize}
                    onResetWidth={resetWingWidth}
                    isWidthResizing={resizingSide === side}
                    isDragging={draggedCardId === id}
                    isDropTarget={Boolean(draggedCardId && draggedCardId !== id && dropTargetId === id)}
                    onDragStartCard={(cId) => setDraggedCardId(cId)}
                    onDragOverCard={(cId) => {
                      if (draggedCardId && draggedCardId !== cId) setDropTargetId(cId);
                    }}
                    onDropOnCard={handleDropOnCard}
                    onDragEndCard={() => {
                      setDraggedCardId(null);
                      setDropTargetId(null);
                      setDropWing(null);
                    }}
                  >
                    {renderCard(id)}
                  </DockableCard>
                ))}
                {ids.length === 0 && (
                  <div
                    className={`flex-1 min-h-[120px] rounded-lg border border-dashed flex items-center justify-center text-[10px] font-mono-hud tracking-widest transition ${
                      draggedCardId
                        ? "border-[#00E5FF]/70 text-[#00E5FF] bg-[#00E5FF]/[0.05]"
                        : "border-[#00E5FF]/15 text-[#607B8D]"
                    }`}
                  >
                    DROP PANEL HERE
                  </div>
                )}
              </section>
            );
          };

          return (
            <>
              {leftOpen && renderWing("left")}

              {/* CENTER HERO STAGE */}
              <section
                onDragOver={(e) => {
                  if (e.dataTransfer?.types?.includes("Files")) {
                    e.preventDefault();
                    setFileDragActive(true);
                  }
                }}
                onDragLeave={(e) => {
                  if (e.currentTarget === e.target) setFileDragActive(false);
                }}
                onDrop={(e) => {
                  if (e.dataTransfer?.files?.length) {
                    e.preventDefault();
                    setFileDragActive(false);
                    handleUploadFiles(e.dataTransfer.files);
                  }
                }}
                className="relative flex flex-col items-center justify-end min-h-0"
              >
          {/* Glassmorphism Drag-and-Drop Overlay for Video / Image */}
          <AnimatePresence>
            {fileDragActive && (
              <div className="pointer-events-none absolute inset-4 z-40 rounded-3xl bg-[#041426]/72 backdrop-blur-xl border-2 border-dashed border-[#00E5FF]/80 shadow-[0_0_40px_rgba(0,229,255,0.28)] flex flex-col items-center justify-center gap-2 text-center">
                <Paperclip className="w-10 h-10 text-[#00E5FF]" />
                <div className="font-display text-lg tracking-[0.22em] text-[#E5F7FF]">
                  DROP VIDEO OR IMAGE
                </div>
                <div className="text-xs font-mono-hud text-[#9CC5DA]">
                  EZAN will analyze it & recommend editing templates live
                </div>
              </div>
            )}
          </AnimatePresence>
          {/* 3D WebGL Iron Man / JARVIS Core */}
          <div className="absolute inset-0 bottom-20">
            <JarvisCore3D
              coreState={effectiveCoreState}
              emotion={emotion}
              gestureRequest={gestureRequest}
              analyserRef={analyserRef}
              speechSyncRef={speechSyncRef}
            />
          </div>

          {/* Translucent Interactive Console Overlay (Slides cleanly above nameplate) */}
          <AnimatePresence>
            {consoleOpen && (
              <ConversationConsole
                messages={messages}
                activeModel={telemetry?.ai?.activeModel}
                streamStatus={streamStatus}
                activeTool={activeTool}
                isGenerating={Boolean(activeRequestId)}
                onClose={() => setConsoleOpen(false)}
                onClear={async () => {
                  setMessages([]);
                  await window.jarvisDesktop?.newSession?.();
                }}
                onCancel={handleCancelStream}
                onRetry={handleRetryMessage}
                onRegenerate={handleRegenerateMessage}
                onSelectExample={(exPrompt) => submitUserTurn(exPrompt)}
              />
            )}
          </AnimatePresence>

          {/* Trapezoid J A R V I S Nameplate */}
          <div className="relative z-20 jarvis-nameplate px-12 py-2.5 mb-3 text-center">
            <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-[0.34em] text-[#E5F7FF] drop-shadow-[0_0_14px_rgba(0,229,255,0.45)] pl-[0.34em]">
              EZAN
            </h1>
            <p className="font-tech text-[10px] font-semibold tracking-[0.32em] text-[#00E5FF] mt-0.5">
              YOUR AI ASSISTANT
            </p>
          </div>

          {/* Inline Finished Video Preview + Revision Bar */}
          <AnimatePresence>
            {activeStudioPlan && (
              <VideoPreviewCard
                plan={activeStudioPlan}
                onPlanUpdated={(nextPlan, summary) => {
                  setActiveStudioPlan(nextPlan);
                  if (summary) {
                    setConsoleOpen(true);
                    setMessages((prev) => [
                      ...prev,
                      {
                        id: `studio_rev_${Date.now()}`,
                        role: "assistant",
                        text: summary,
                        status: "completed",
                        timestamp: Date.now(),
                      },
                    ]);
                  }
                  triggerGesture("Thumbs_Up");
                }}
                onClose={() => setActiveStudioPlan(null)}
              />
            )}
          </AnimatePresence>

          {/* Glassmorphism Media Upload + Auto Edit / Optional Template Hover Strip */}
          <AnimatePresence>
            {attachedMedia.length > 0 && (
              <MediaTemplateHoverBar
                items={attachedMedia}
                recommendedIds={mediaRecs}
                userGoal={prompt}
                onRemoveItem={(p) => setAttachedMedia((prev) => prev.filter((i) => i.path !== p))}
                onClearAll={() => setAttachedMedia([])}
                onPlanCreated={(summary, _planId, planObj) => {
                  if (planObj) {
                    setActiveStudioPlan(planObj);
                    setAttachedMedia([]);
                  }
                  setConsoleOpen(true);
                  setMessages((prev) => [
                    ...prev,
                    {
                      id: `studio_${Date.now()}`,
                      role: "assistant",
                      text: summary,
                      status: "completed",
                      timestamp: Date.now(),
                    },
                  ]);
                  triggerGesture("Thumbs_Up");
                }}
              />
            )}
          </AnimatePresence>

          {/* Glowing Floating Prompt Pill */}
          <form
            onSubmit={handleSubmit}
            className="relative z-20 w-full max-w-xl flex items-center gap-2.5 px-2.5 py-2 rounded-full bg-[#071321]/88 border border-[#00E5FF]/55 shadow-[0_10px_32px_rgba(3,8,17,0.78),0_0_22px_rgba(0,229,255,0.16),inset_0_1px_0_rgba(0,229,255,0.2)] backdrop-blur-md focus-within:border-[#00E5FF]/85 focus-within:shadow-[0_10px_32px_rgba(3,8,17,0.8),0_0_28px_rgba(0,229,255,0.26)] transition-all"
          >
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,video/*"
              multiple
              className="hidden"
              onChange={(e) => {
                handleUploadFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              title="Attach image or video for AI editing"
              className="hud-focus w-10 h-10 rounded-full flex items-center justify-center shrink-0 bg-[#0A1928] border border-[#00E5FF]/35 text-[#79DDF2] hover:text-[#E5F7FF] hover:border-[#00E5FF]/80 hover:bg-[#00E5FF]/15 transition cursor-pointer"
            >
              <Paperclip className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={toggleMic}
              disabled={muted}
              aria-label={voiceState === "LISTENING" ? "Stop Listening" : "Start Listening"}
              title={
                muted
                  ? "Microphone is muted"
                  : voiceState === "LISTENING"
                  ? "Stop Listening & Transcribe"
                  : "Start Listening"
              }
              className={`hud-focus w-11 h-11 rounded-full flex items-center justify-center shrink-0 border transition duration-150 active:scale-[0.97] cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
                voiceState === "LISTENING"
                  ? "bg-emerald-500/20 border-emerald-400 text-emerald-200 shadow-[0_0_16px_rgba(16,185,129,0.45)]"
                  : voiceState === "ERROR"
                  ? "bg-rose-500/15 border-rose-400/60 text-rose-300"
                  : "bg-[#0A1928] border-[#00E5FF]/45 text-[#00E5FF] shadow-[0_0_12px_rgba(0,229,255,0.22)] hover:border-[#00E5FF]/80 hover:bg-[#00E5FF]/15"
              }`}
            >
              <Mic className="w-5 h-5" />
            </button>

            <textarea
              rows={1}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="How can I help you, Sir? (Enter to send · Shift+Enter for newline)"
              className="flex-1 bg-transparent outline-none resize-none max-h-24 py-1 text-sm sm:text-base text-[#E5F7FF] placeholder:text-[#607B8D] leading-snug"
            />

            <button
              type="submit"
              className="hud-focus w-10 h-10 rounded-full flex items-center justify-center bg-[#0A1928] border border-[#00E5FF]/40 text-[#00E5FF] hover:bg-[#00E5FF]/20 hover:border-[#00E5FF]/80 hover:text-[#E5F7FF] active:scale-[0.97] transition duration-150 cursor-pointer shrink-0"
              title="Transmit Command"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </section>

              {rightOpen && renderWing("right")}
            </>
          );
        })()}
      </main>

      <GestureOverlay
        enabled={gestureEnabled}
        status={handGestures.status}
        error={handGestures.error}
        fps={handGestures.fps}
        delegate={handGestures.delegate}
        activeGesture={handGestures.activeGesture}
        handInfo={handGestures.handInfo}
        cursor={handGestures.cursor}
        cursorElRef={handGestures.cursorElRef}
        paused={gesturePaused}
        grabbedCardId={grabbedCardId}
        config={gestureConfig}
        videoRef={handGestures.videoRef}
        latestLandmarksRef={handGestures.latestLandmarksRef}
        onCyclePipSize={() =>
          setGestureConfig((c) => ({
            ...c,
            pipSize:
              c.pipSize === "S"
                ? "M"
                : c.pipSize === "M"
                ? "L"
                : c.pipSize === "L"
                ? "FULL"
                : "S",
          }))
        }
        onDisable={() => setGestureEnabled(false)}
      />
    </div>
    </MotionConfig>
  );
}
