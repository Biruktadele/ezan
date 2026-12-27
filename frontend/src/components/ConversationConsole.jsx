import React, { memo, useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { CONSOLE_OVERLAY, MESSAGE_ENTER } from "../motion/hudMotion";
import {
  AlertTriangle,
  ArrowDown,
  Check,
  Copy,
  RefreshCw,
  Sparkles,
  Square,
  Trash2,
  X,
} from "lucide-react";

const THINKING_LABELS = {
  INITIALIZING: "INITIALIZING",
  PROCESSING_REQUEST: "PROCESSING REQUEST",
  ANALYZING: "ANALYZING",
  GENERATING: "GENERATING RESPONSE",
  COMPLETED: "COMPLETED",
};

const WELCOME_EXAMPLES = [
  {
    label: "System Telemetry",
    prompt: "Summarize what local models and tools are available.",
  },
  {
    label: "Hyprland IPC",
    prompt: "Explain how Hyprland IPC window management works on Arch Linux.",
  },
  {
    label: "Code Review",
    prompt: "Give me a concise checklist for reviewing a React + Three.js component.",
  },
];

function formatTime(ts) {
  if (!ts) return "";
  try {
    return new Date(ts).toLocaleTimeString("en-US", {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}

function CopyButton({ text, label = "Copy", size = "sm" }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      title={copied ? "Copied" : label}
      className={`hud-focus inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono-hud transition cursor-pointer ${
        copied
          ? "text-emerald-300 bg-emerald-500/15 border border-emerald-400/40"
          : "text-[#91A9B8] hover:text-[#00E5FF] bg-[#071321]/80 border border-[#00E5FF]/15 hover:border-[#00E5FF]/45"
      } ${size === "xs" ? "text-[9px]" : ""}`}
    >
      {copied ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
      <span>{copied ? "Copied" : label}</span>
    </button>
  );
}

/**
 * Lightweight inline markdown parser: **bold**, *italic*, `code`, [label](https://...)
 */
function renderInline(text) {
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\(https?:\/\/[^)]+\))/g);
  return tokens.map((tok, i) => {
    if (!tok) return null;
    if (tok.startsWith("`") && tok.endsWith("`")) {
      return (
        <code
          key={i}
          className="px-1.5 py-0.5 mx-0.5 rounded bg-[#030811]/90 border border-[#00E5FF]/20 font-mono-hud text-[11px] text-[#00E5FF]"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith("**") && tok.endsWith("**")) {
      return (
        <strong key={i} className="font-semibold text-[#E5F7FF]">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith("*") && tok.endsWith("*")) {
      return (
        <em key={i} className="italic text-[#E5F7FF]/90">
          {tok.slice(1, -1)}
        </em>
      );
    }
    const linkMatch = tok.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/);
    if (linkMatch) {
      return (
        <a
          key={i}
          href={linkMatch[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="text-[#00E5FF] underline decoration-[#00E5FF]/40 hover:decoration-[#00E5FF] transition"
        >
          {linkMatch[1]}
        </a>
      );
    }
    return tok;
  });
}

const MarkdownContent = memo(function MarkdownContent({ content }) {
  const raw = String(content || "");
  // Split fenced code blocks ```lang ... ```
  const segments = raw.split(/(```[\s\S]*?```)/g);

  return (
    <div className="flex flex-col gap-2 text-[13px] leading-relaxed text-[#E5F7FF]">
      {segments.map((seg, idx) => {
        if (seg.startsWith("```") && seg.endsWith("```")) {
          const inner = seg.slice(3, -3);
          const firstNl = inner.indexOf("\n");
          const lang = firstNl > -1 ? inner.slice(0, firstNl).trim() || "code" : "code";
          const code = firstNl > -1 ? inner.slice(firstNl + 1) : inner;
          return (
            <div
              key={idx}
              className="rounded-md overflow-hidden border border-[#00E5FF]/25 bg-[#030811]/95 my-0.5"
            >
              <div className="flex items-center justify-between px-2.5 py-1 bg-[#071321] border-b border-[#00E5FF]/15">
                <span className="font-mono-hud text-[10px] uppercase tracking-wider text-[#00AFCB]">
                  {lang}
                </span>
                <CopyButton text={code} label="Copy" size="xs" />
              </div>
              <pre className="p-2.5 overflow-x-auto hud-scroll font-mono-hud text-[11.5px] leading-snug text-[#E5F7FF]">
                <code>{code}</code>
              </pre>
            </div>
          );
        }

        const lines = seg.split("\n");
        const blocks = [];
        for (let li = 0; li < lines.length; li++) {
          const line = lines[li];
          const trimmed = line.trim();

          // Markdown table detection: | col | col | followed by |---|---|
          if (
            trimmed.startsWith("|") &&
            trimmed.endsWith("|") &&
            li + 1 < lines.length &&
            /^\|?[\s:-]+\|[\s|:-]+\|?$/.test(lines[li + 1].trim())
          ) {
            const parseRow = (row) =>
              row
                .trim()
                .replace(/^\|/, "")
                .replace(/\|$/, "")
                .split("|")
                .map((cell) => cell.trim());
            const headers = parseRow(trimmed);
            li += 2;
            const rows = [];
            while (li < lines.length && lines[li].trim().startsWith("|")) {
              rows.push(parseRow(lines[li].trim()));
              li++;
            }
            li--;
            blocks.push(
              <div key={`tbl-${li}`} className="overflow-x-auto my-1 rounded border border-[#00E5FF]/20">
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead className="bg-[#071321] border-b border-[#00E5FF]/25">
                    <tr>
                      {headers.map((h, hi) => (
                        <th key={hi} className="px-2.5 py-1.5 font-tech font-semibold text-[#00E5FF]">
                          {renderInline(h)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r, ri) => (
                      <tr key={ri} className="border-t border-[#00E5FF]/10 odd:bg-[#030811]/35">
                        {headers.map((_, ci) => (
                          <td key={ci} className="px-2.5 py-1.5 text-[#E5F7FF]/95">
                            {renderInline(r[ci] ?? "")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
            continue;
          }

          if (!trimmed) {
            blocks.push(<div key={li} className="h-1" />);
          } else if (/^---+$/.test(trimmed)) {
            blocks.push(<hr key={li} className="border-t border-[#00E5FF]/20 my-1" />);
          } else if (/^#{1,6}\s+/.test(trimmed)) {
            blocks.push(
              <div
                key={li}
                className="font-tech font-bold text-[13px] tracking-wide text-[#00E5FF] mt-1"
              >
                {renderInline(trimmed.replace(/^#{1,6}\s+/, ""))}
              </div>
            );
          } else if (/^>\s*/.test(trimmed)) {
            blocks.push(
              <blockquote
                key={li}
                className="border-l-2 border-[#00E5FF]/50 pl-2.5 py-0.5 text-[#E5F7FF]/85 italic bg-[#071321]/50 rounded-r"
              >
                {renderInline(trimmed.replace(/^>\s*/, ""))}
              </blockquote>
            );
          } else if (/^[-*•]\s+/.test(trimmed)) {
            blocks.push(
              <div key={li} className="flex items-start gap-2 pl-1">
                <span className="text-[#00E5FF] mt-[3px] text-[10px]">▸</span>
                <span className="flex-1">{renderInline(trimmed.replace(/^[-*•]\s+/, ""))}</span>
              </div>
            );
          } else if (/^\d+\.\s+/.test(trimmed)) {
            const m = trimmed.match(/^(\d+\.)\s+(.*)$/);
            blocks.push(
              <div key={li} className="flex items-start gap-2 pl-1">
                <span className="font-mono-hud text-[11px] text-[#00AFCB] shrink-0">
                  {m?.[1]}
                </span>
                <span className="flex-1">{renderInline(m?.[2] || trimmed)}</span>
              </div>
            );
          } else {
            blocks.push(<p key={li} className="m-0 break-words">{renderInline(line)}</p>);
          }
        }
        return (
          <div key={idx} className="flex flex-col gap-1">
            {blocks}
          </div>
        );
      })}
    </div>
  );
});

const MessageItem = memo(function MessageItem({
  msg,
  isLastAssistant,
  onRetry,
  onRegenerate,
}) {
  const isUser = msg.role === "user";
  const isError = msg.status === "failed";
  const isCancelled = msg.status === "cancelled";
  const isStreaming = msg.status === "receiving" || msg.status === "sending";

  if (isUser) {
    return (
      <motion.div
        {...MESSAGE_ENTER}
        className="group self-end max-w-[82%] flex flex-col items-end gap-1"
      >
        <div className="px-3 py-2 rounded-lg bg-[#168BFF]/12 border border-[#00E5FF]/35 text-[13px] text-[#E5F7FF] leading-relaxed whitespace-pre-wrap break-words">
          <div className="flex items-center justify-between gap-3 mb-0.5">
            <span className="hud-meta-label text-[#00E5FF]">BIRUK // COMMANDER</span>
            {msg.timestamp && (
              <span className="hud-meta-label">{formatTime(msg.timestamp)}</span>
            )}
          </div>
          {msg.text}
        </div>
        <div className="opacity-0 group-hover:opacity-100 transition-opacity">
          <CopyButton text={msg.text} size="xs" />
        </div>
      </motion.div>
    );
  }

  return (
    <motion.div
      {...MESSAGE_ENTER}
      className="group self-start max-w-[94%] w-full flex flex-col gap-1"
    >
      <div
        className={`px-3.5 py-2.5 rounded-lg border transition-colors ${
          isError
            ? "bg-rose-500/10 border-rose-400/45"
            : isCancelled
            ? "bg-amber-500/10 border-amber-400/35"
            : "bg-[#071321]/88 border-[#00E5FF]/22"
        }`}
      >
        <div className="flex items-center justify-between gap-2 mb-1.5 pb-1 border-b border-[#00E5FF]/10">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-tech text-[11px] font-bold tracking-[0.14em] text-[#00E5FF]">
              EZAN
            </span>
            {msg.model && (
              <span className="hud-meta-label truncate max-w-[160px]">
                · {msg.model}
              </span>
            )}
            {msg.status && msg.status !== "completed" && (
              <span
                className={`text-[9px] font-mono-hud px-1.5 py-0.5 rounded border ${
                  isError
                    ? "text-rose-300 border-rose-400/40 bg-rose-500/15"
                    : isCancelled
                    ? "text-amber-300 border-amber-400/40 bg-amber-500/15"
                    : "text-[#00E5FF] border-[#00E5FF]/35 bg-[#00E5FF]/10"
                }`}
              >
                {msg.status.toUpperCase()}
              </span>
            )}
          </div>
          {msg.timestamp && (
            <span className="hud-meta-label shrink-0">{formatTime(msg.timestamp)}</span>
          )}
        </div>

        {isError ? (
          <div className="flex items-start gap-2 text-[12.5px] text-rose-200">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <div className="flex-1">
              <div className="font-semibold text-rose-300 mb-0.5">
                {msg.errorCode || "TRANSMISSION FAILED"}
              </div>
              <div className="text-rose-200/90">{msg.text}</div>
            </div>
          </div>
        ) : (
          <div className="relative">
            <MarkdownContent content={msg.text} />
            {isStreaming && (
              <span className="inline-block w-1.5 h-3.5 ml-1 align-middle bg-[#00E5FF] animate-pulse" />
            )}
          </div>
        )}
      </div>

      {/* Hover / Accessible Message Actions */}
      <div className="flex items-center gap-1.5 opacity-80 group-hover:opacity-100 transition-opacity">
        {msg.text && !isError && <CopyButton text={msg.text} size="xs" />}
        {isError && onRetry && (
          <button
            type="button"
            onClick={() => onRetry(msg)}
            className="hud-focus inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] font-mono-hud text-amber-200 bg-amber-500/15 border border-amber-400/40 hover:border-amber-300 transition cursor-pointer"
          >
            <RefreshCw className="w-2.5 h-2.5" />
            <span>Retry</span>
          </button>
        )}
        {isLastAssistant && !isStreaming && !isError && onRegenerate && (
          <button
            type="button"
            onClick={() => onRegenerate(msg)}
            className="hud-focus inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[9px] font-mono-hud text-[#91A9B8] hover:text-[#00E5FF] bg-[#071321]/80 border border-[#00E5FF]/15 hover:border-[#00E5FF]/45 transition cursor-pointer"
          >
            <RefreshCw className="w-2.5 h-2.5" />
            <span>Regenerate</span>
          </button>
        )}
      </div>
    </motion.div>
  );
});

const API_BASE = "http://127.0.0.1:8000";
const ROUTING_MODES = ["local", "hybrid", "cloud"];

function ModelSwitcher({ activeModel }) {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState(null);
  const [saving, setSaving] = useState(false);
  const wrapRef = useRef(null);

  const loadStatus = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/model`);
      if (res.ok) {
        const data = await res.json();
        if (data.ok) setStatus(data);
      }
    } catch {
      // Backend offline — keep fallback badge
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const updateModelConfig = async (patch) => {
    setSaving(true);
    try {
      const res = await fetch(`${API_BASE}/api/model`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.ok) setStatus(data);
      }
    } finally {
      setSaving(false);
    }
  };

  const label = status?.defaultModel || activeModel;
  const mode = status?.mode || "hybrid";
  if (!label || label === "N/A") return null;

  return (
    <div ref={wrapRef} className="relative flex items-center">
      <button
        type="button"
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) loadStatus();
        }}
        title="Switch routing mode or model"
        className="hud-focus hud-meta-label inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded bg-[#071321] border border-[#00E5FF]/25 hover:border-[#00E5FF]/60 transition cursor-pointer max-w-[205px]"
      >
        <span className={`uppercase text-[8px] font-bold tracking-wider ${mode === "cloud" ? "text-amber-300" : mode === "hybrid" ? "text-cyan-300" : "text-emerald-300"}`}>
          {mode}
        </span>
        <span className="truncate text-[#C6DCE8]">{label}</span>
      </button>

      {open && (
        <div className="absolute left-0 top-full mt-1.5 z-50 w-64 rounded-lg bg-[#040c16]/95 border border-[#00E5FF]/35 shadow-xl shadow-black/60 backdrop-blur-md p-2.5 text-[10px] font-mono-hud space-y-2">
          <div>
            <div className="text-[9px] uppercase tracking-wider text-[#607B8D] mb-1">Routing Mode</div>
            <div className="grid grid-cols-3 gap-1">
              {ROUTING_MODES.map((m) => (
                <button
                  key={m}
                  type="button"
                  disabled={saving}
                  onClick={() => updateModelConfig({ mode: m })}
                  className={`hud-focus py-1 rounded uppercase text-[9px] tracking-wider border transition cursor-pointer ${
                    mode === m
                      ? "bg-[#00E5FF]/20 border-[#00E5FF]/70 text-[#E0F7FF]"
                      : "bg-[#071321]/80 border-[#00E5FF]/15 text-[#7D98A8] hover:border-[#00E5FF]/40"
                  }`}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>

          {Array.isArray(status?.localModels) && status.localModels.length > 0 && (
            <div>
              <div className="text-[9px] uppercase tracking-wider text-[#607B8D] mb-1">Local Model</div>
              <select
                value={status.localModel || ""}
                disabled={saving}
                onChange={(e) => updateModelConfig({ localModel: e.target.value })}
                className="w-full rounded bg-[#071321] border border-[#00E5FF]/25 px-1.5 py-1 text-[10px] text-[#DCEEF7] outline-none focus:border-[#00E5FF]/70"
              >
                {status.localModels.map((m) => (
                  <option key={m} value={m} className="bg-[#071321] text-[#DCEEF7]">
                    {m}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="pt-1 border-t border-[#00E5FF]/15 space-y-1">
            <div className="text-[9px] uppercase tracking-wider text-[#607B8D]">Cloud Providers</div>
            <div className="flex items-center justify-between text-[9px]">
              <span className="text-[#A8C4D4] truncate">Gemini · {status?.providers?.gemini?.model || "gemini-2.5-flash"}</span>
              <span className={status?.providers?.gemini?.configured ? "text-emerald-300" : "text-[#587282]"}>
                {status?.providers?.gemini?.configured ? "READY" : "NO KEY"}
              </span>
            </div>
            <div className="flex items-center justify-between text-[9px]">
              <span className="text-[#A8C4D4] truncate">OpenAI-Compat</span>
              <span className={status?.providers?.openai_compat?.configured ? "text-emerald-300" : "text-[#587282]"}>
                {status?.providers?.openai_compat?.configured ? "READY" : "NO KEY"}
              </span>
            </div>
            <div className="text-[8px] text-[#587282] pt-0.5">
              Tip: prefix <span className="text-[#8EB6CC]">@cloud</span> or <span className="text-[#8EB6CC]">@local</span> per turn.
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ConversationConsole({
  messages = [],
  activeModel = null,
  streamStatus = null,
  activeTool = null,
  isGenerating = false,
  onClose,
  onClear,
  onCancel,
  onRetry,
  onRegenerate,
  onSelectExample,
}) {
  const scrollRef = useRef(null);
  const [atBottom, setAtBottom] = useState(true);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    setAtBottom(dist < 42);
  }, []);

  const scrollToBottom = useCallback((behavior = "smooth") => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
  }, []);

  useEffect(() => {
    if (atBottom) {
      scrollToBottom("auto");
    }
  }, [messages, atBottom, scrollToBottom]);

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;
  const thinkingLabel = streamStatus ? THINKING_LABELS[streamStatus] || streamStatus : null;

  return (
    <motion.div
      {...CONSOLE_OVERLAY}
      className="relative z-20 w-full max-w-2xl mb-3 hud-panel p-3.5 max-h-[300px] flex flex-col"
    >
      {/* Console Header */}
      <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-[#00E5FF]/15 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <Sparkles className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          <span className="hud-section-label truncate">Holographic Console</span>
          <ModelSwitcher activeModel={activeModel} />
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {isGenerating && onCancel && (
            <button
              type="button"
              onClick={onCancel}
              className="hud-focus inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono-hud bg-rose-500/15 border border-rose-400/45 text-rose-200 hover:bg-rose-500/25 transition cursor-pointer"
            >
              <Square className="w-2.5 h-2.5 fill-current" />
              <span>Stop</span>
            </button>
          )}
          {messages.length > 0 && onClear && (
            <button
              type="button"
              onClick={onClear}
              title="Clear conversation"
              className="hud-focus text-[#607B8D] hover:text-[#00E5FF] transition cursor-pointer rounded p-1"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            title="Collapse console"
            className="hud-focus text-[#91A9B8] hover:text-[#00E5FF] transition cursor-pointer rounded p-1"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Scrollable History / Empty State */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="relative flex-1 overflow-y-auto hud-scroll flex flex-col gap-2.5 pr-1 min-h-0"
      >
        {messages.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center py-4 px-3">
            <div className="font-display text-xs tracking-[0.22em] text-[#00E5FF] mb-1">
              EZAN // NEURAL LINK
            </div>
            <p className="text-xs text-[#91A9B8] max-w-md mb-3">
              Ready for direct command or technical inquiry, Sir.
            </p>
            {onSelectExample && (
              <div className="flex flex-wrap items-center justify-center gap-1.5">
                {WELCOME_EXAMPLES.map((ex) => (
                  <button
                    key={ex.label}
                    type="button"
                    onClick={() => onSelectExample(ex.prompt)}
                    className="hud-btn px-2.5 py-1 text-[10px] font-mono-hud cursor-pointer"
                  >
                    {ex.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          messages.map((m) => (
            <MessageItem
              key={m.id}
              msg={m}
              isLastAssistant={m.id === lastAssistantId}
              onRetry={onRetry}
              onRegenerate={onRegenerate}
            />
          ))
        )}
      </div>

      {/* Real Thinking / Generation Indicator + Jump to Latest */}
      {(isGenerating || !atBottom) && (
        <div className="flex items-center justify-between pt-2 mt-1.5 border-t border-[#00E5FF]/10 shrink-0">
          {isGenerating && thinkingLabel ? (
            <div className="flex items-center gap-2 text-[10px] font-mono-hud text-[#00E5FF]">
              <span className="flex gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-[#00E5FF] animate-pulse" />
                <span className="w-1.5 h-1.5 rounded-full bg-[#168BFF] animate-pulse [animation-delay:150ms]" />
                <span className="w-1.5 h-1.5 rounded-full bg-[#00E5FF] animate-pulse [animation-delay:300ms]" />
              </span>
              <span className="tracking-wider">
                {activeTool ? `EXECUTING TOOL: ${activeTool}` : thinkingLabel}
              </span>
            </div>
          ) : (
            <span />
          )}

          {!atBottom && (
            <button
              type="button"
              onClick={() => scrollToBottom("smooth")}
              className="hud-btn inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono-hud cursor-pointer"
            >
              <ArrowDown className="w-3 h-3" />
              <span>Latest</span>
            </button>
          )}
        </div>
      )}
    </motion.div>
  );
}
