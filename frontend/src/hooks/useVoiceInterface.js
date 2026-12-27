import { useCallback, useEffect, useRef, useState } from "react";
import { buildVisemeTimeline } from "../three/speechLipSync";

function downsampleTo16k(float32Samples, srcRate) {
  if (srcRate === 16000) return float32Samples;
  const ratio = srcRate / 16000;
  const newLen = Math.max(1, Math.round(float32Samples.length / ratio));
  const out = new Float32Array(newLen);
  for (let i = 0; i < newLen; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(float32Samples.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let j = start; j < end; j++) {
      sum += float32Samples[j];
      count++;
    }
    out[i] = count > 0 ? sum / count : float32Samples[start] || 0;
  }
  return out;
}

function encodeWav16kBase64(chunks, srcRate) {
  let totalLen = 0;
  for (const c of chunks) totalLen += c.length;
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const samples = downsampleTo16k(merged, srcRate);
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  const writeStr = (pos, str) => {
    for (let i = 0; i < str.length; i++) view.setUint8(pos + i, str.charCodeAt(i));
  };

  writeStr(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); // Mono
  view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, samples.length * 2, true);

  let p = 44;
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(p, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    p += 2;
  }

  const bytes = new Uint8Array(buffer);
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

function base64ToArrayBuffer(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

/**
 * Unified Web Audio + Electron IPC voice controller.
 * - Single AudioContext & AnalyserNode
 * - Real microphone capture & PCM16 WAV transcription via core/ears.py
 * - Real Piper TTS WAV playback & AnalyserNode visualization via core/mouth.py
 */
export function useVoiceInterface({ onTranscript, voiceEnabled = true }) {
  const [voiceState, setVoiceState] = useState("IDLE");
  const [muted, setMuted] = useState(false);
  const [recognizedText, setRecognizedText] = useState("");
  const [voiceError, setVoiceError] = useState(null);
  const [canReplay, setCanReplay] = useState(false);
  const [deviceInfo, setDeviceInfo] = useState({
    permission: "prompt",
    inputLabel: "Default Input",
    hasInput: true,
    hasOutput: true,
    backendReady: false,
  });

  const audioCtxRef = useRef(null);
  const analyserRef = useRef(null);
  const micStreamRef = useRef(null);
  const micSourceRef = useRef(null);
  const processorRef = useRef(null);
  const pcmChunksRef = useRef([]);
  const playbackSourceRef = useRef(null);
  const lastAudioBufRef = useRef(null);
  const lastSpokenTextRef = useRef("");
  const speechSyncRef = useRef({ timeline: null, startedAt: 0, ctx: null, active: false });
  const mutedRef = useRef(muted);
  const voiceEnabledRef = useRef(voiceEnabled);
  const onTranscriptRef = useRef(onTranscript);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    voiceEnabledRef.current = voiceEnabled;
  }, [voiceEnabled]);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
  }, [onTranscript]);

  const ensureAudioContext = useCallback(async () => {
    if (!audioCtxRef.current) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      audioCtxRef.current = new Ctx();
    }
    if (audioCtxRef.current.state === "suspended") {
      await audioCtxRef.current.resume();
    }
    if (!analyserRef.current) {
      const analyser = audioCtxRef.current.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.78;
      analyserRef.current = analyser;
    }
    return { ctx: audioCtxRef.current, analyser: analyserRef.current };
  }, []);

  const refreshDevices = useCallback(async () => {
    try {
      let permState = "prompt";
      if (navigator.permissions?.query) {
        try {
          const res = await navigator.permissions.query({ name: "microphone" });
          permState = res.state;
        } catch {
          // ignore unsupported permission query
        }
      }
      const devices = navigator.mediaDevices?.enumerateDevices
        ? await navigator.mediaDevices.enumerateDevices()
        : [];
      const inputs = devices.filter((d) => d.kind === "audioinput");
      const outputs = devices.filter((d) => d.kind === "audiooutput");
      const bridgeStatus = window.jarvisDesktop?.getVoiceStatus
        ? await window.jarvisDesktop.getVoiceStatus()
        : { ok: false };

      setDeviceInfo({
        permission: permState,
        inputLabel: inputs[0]?.label || (inputs.length > 0 ? "Microphone Ready" : "No Input"),
        hasInput: inputs.length > 0,
        hasOutput: outputs.length > 0,
        backendReady: Boolean(bridgeStatus?.ok),
      });
    } catch {
      // ignore enumeration errors
    }
  }, []);

  useEffect(() => {
    refreshDevices();
    const handler = () => refreshDevices();
    navigator.mediaDevices?.addEventListener?.("devicechange", handler);
    return () => {
      navigator.mediaDevices?.removeEventListener?.("devicechange", handler);
    };
  }, [refreshDevices]);

  const stopMicTracks = useCallback(() => {
    if (processorRef.current) {
      processorRef.current.disconnect();
      processorRef.current.onaudioprocess = null;
      processorRef.current = null;
    }
    if (micSourceRef.current) {
      micSourceRef.current.disconnect();
      micSourceRef.current = null;
    }
    if (micStreamRef.current) {
      micStreamRef.current.getTracks().forEach((t) => t.stop());
      micStreamRef.current = null;
    }
  }, []);

  const interruptSpeech = useCallback(() => {
    if (playbackSourceRef.current) {
      try {
        playbackSourceRef.current.onended = null;
        playbackSourceRef.current.stop();
        playbackSourceRef.current.disconnect();
      } catch {
        // already stopped
      }
      playbackSourceRef.current = null;
      speechSyncRef.current.active = false;
      setVoiceState(mutedRef.current ? "MUTED" : "IDLE");
    }
  }, []);

  const playAudioBuffer = useCallback(
    async (audioBuffer, spokenText = "") => {
      interruptSpeech();
      const { ctx, analyser } = await ensureAudioContext();
      const src = ctx.createBufferSource();
      src.buffer = audioBuffer;
      src.connect(analyser);
      analyser.connect(ctx.destination);
      playbackSourceRef.current = src;
      const timeline = buildVisemeTimeline(spokenText, audioBuffer.duration);
      speechSyncRef.current = {
        timeline,
        startedAt: ctx.currentTime,
        ctx,
        active: true,
      };
      setVoiceState("SPEAKING");

      src.onended = () => {
        if (playbackSourceRef.current === src) {
          playbackSourceRef.current = null;
          speechSyncRef.current.active = false;
          try {
            analyser.disconnect(ctx.destination);
          } catch {
            // ignore
          }
          setVoiceState(mutedRef.current ? "MUTED" : "IDLE");
        }
      };
      src.start(0);
    },
    [ensureAudioContext, interruptSpeech]
  );

  const speakText = useCallback(
    async (text) => {
      if (!voiceEnabledRef.current || mutedRef.current || !text?.trim()) return;
      if (!window.jarvisDesktop?.speakVoice) {
        setVoiceError("Desktop TTS bridge unavailable");
        return;
      }
      try {
        const res = await window.jarvisDesktop.speakVoice(text);
        if (!res?.ok || !res.wavBase64) {
          setVoiceError(res?.error || "TTS synthesis failed");
          return;
        }
        const { ctx } = await ensureAudioContext();
        const arrBuf = base64ToArrayBuffer(res.wavBase64);
        const decoded = await ctx.decodeAudioData(arrBuf);
        lastAudioBufRef.current = decoded;
        lastSpokenTextRef.current = text;
        setCanReplay(true);
        setVoiceError(null);
        await playAudioBuffer(decoded, text);
      } catch (err) {
        speechSyncRef.current.active = false;
        setVoiceError(err?.message || "Audio playback failed");
        setVoiceState(mutedRef.current ? "MUTED" : "IDLE");
      }
    },
    [ensureAudioContext, playAudioBuffer]
  );

  const replayLastSpeech = useCallback(async () => {
    if (!lastAudioBufRef.current) return;
    try {
      setVoiceError(null);
      await playAudioBuffer(lastAudioBufRef.current, lastSpokenTextRef.current);
    } catch (err) {
      setVoiceError(err?.message || "Replay failed");
    }
  }, [playAudioBuffer]);

  const startListening = useCallback(async () => {
    if (mutedRef.current) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      setVoiceError("Microphone API unavailable in this environment");
      setVoiceState("ERROR");
      return;
    }

    interruptSpeech();
    setVoiceError(null);

    try {
      const { ctx, analyser } = await ensureAudioContext();
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });

      micStreamRef.current = stream;
      const trackLabel = stream.getAudioTracks()[0]?.label;
      if (trackLabel) {
        setDeviceInfo((prev) => ({
          ...prev,
          permission: "granted",
          inputLabel: trackLabel,
          hasInput: true,
        }));
      }

      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      pcmChunksRef.current = [];

      processor.onaudioprocess = (e) => {
        const input = e.inputBuffer.getChannelData(0);
        pcmChunksRef.current.push(new Float32Array(input));
      };

      source.connect(analyser);
      source.connect(processor);
      // Connect processor to a silent gain node so onaudioprocess fires without mic echo
      const silentGain = ctx.createGain();
      silentGain.gain.value = 0;
      processor.connect(silentGain);
      silentGain.connect(ctx.destination);

      micSourceRef.current = source;
      processorRef.current = processor;
      setVoiceState("LISTENING");
    } catch (err) {
      stopMicTracks();
      const name = err?.name || "";
      const msg =
        name === "NotAllowedError" || name === "PermissionDeniedError"
          ? "Microphone permission denied. Enable mic access in system settings."
          : name === "NotFoundError"
          ? "No microphone input device detected."
          : name === "NotReadableError"
          ? "Microphone is in use or disconnected."
          : err?.message || "Failed to access microphone.";
      setVoiceError(msg);
      setVoiceState("ERROR");
      refreshDevices();
    }
  }, [ensureAudioContext, interruptSpeech, refreshDevices, stopMicTracks]);

  const stopListening = useCallback(async () => {
    const ctxRate = audioCtxRef.current?.sampleRate || 48000;
    const chunks = pcmChunksRef.current;
    pcmChunksRef.current = [];
    stopMicTracks();

    if (!chunks || chunks.length === 0) {
      setVoiceState(mutedRef.current ? "MUTED" : "IDLE");
      return;
    }

    if (!window.jarvisDesktop?.transcribeVoice) {
      setVoiceError("Desktop STT bridge unavailable");
      setVoiceState("ERROR");
      return;
    }

    setVoiceState("TRANSCRIBING");
    try {
      const wavB64 = encodeWav16kBase64(chunks, ctxRate);
      const res = await window.jarvisDesktop.transcribeVoice(wavB64);
      if (!res?.ok) {
        setVoiceError(res?.error || "Speech recognition failed");
        setVoiceState("ERROR");
        return;
      }
      const text = (res.text || "").trim();
      setRecognizedText(text);
      setVoiceState(mutedRef.current ? "MUTED" : "IDLE");
      if (text) {
        onTranscriptRef.current?.(text);
      }
    } catch (err) {
      setVoiceError(err?.message || "Speech transcription failed");
      setVoiceState("ERROR");
    }
  }, [stopMicTracks]);

  const toggleMute = useCallback(() => {
    setMuted((prev) => {
      const next = !prev;
      if (next) {
        stopMicTracks();
        interruptSpeech();
        setVoiceState("MUTED");
      } else {
        setVoiceError(null);
        setVoiceState("IDLE");
      }
      return next;
    });
  }, [interruptSpeech, stopMicTracks]);

  useEffect(() => {
    return () => {
      stopMicTracks();
      interruptSpeech();
      if (audioCtxRef.current && audioCtxRef.current.state !== "closed") {
        audioCtxRef.current.close().catch(() => {});
      }
    };
  }, [interruptSpeech, stopMicTracks]);

  return {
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
  };
}
