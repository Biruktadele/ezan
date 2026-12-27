import React, { useState } from "react";
import { motion } from "framer-motion";
import {
  Clapperboard,
  Film,
  Loader2,
  MonitorPlay,
  RefreshCw,
  Send,
  Sparkles,
  X,
} from "lucide-react";

const API_BASE = "http://127.0.0.1:8000";

export default function VideoPreviewCard({
  plan,
  onPlanUpdated,
  onClose,
}) {
  const [feedback, setFeedback] = useState("");
  const [busyMode, setBusyMode] = useState(null); // "revise" | "render" | "final" | "open_*"
  const [statusMsg, setStatusMsg] = useState("");

  if (!plan) return null;

  const videoSrc = plan.hasRender && plan.videoUrl
    ? `${API_BASE}${plan.videoUrl}?t=${encodeURIComponent(plan.plan_id)}`
    : "";
  const isVertical = (plan.templateMeta?.aspect || "9:16") === "9:16";
  const fxList = Array.isArray(plan.community_template_refs) ? plan.community_template_refs : [];
  const mltList = Array.isArray(plan.mlt_filters) ? plan.mlt_filters : [];

  const handleRevise = async (e) => {
    e?.preventDefault?.();
    const clean = feedback.trim();
    if (!clean || busyMode) return;
    setBusyMode("revise");
    setStatusMsg("Updating edit & re-rendering preview...");
    try {
      const res = await fetch(`${API_BASE}/api/studio/revise`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          planId: plan.plan_id,
          feedback: clean,
          autoRender: true,
        }),
      });
      const data = await res.json();
      if (!data.ok) {
        setStatusMsg(data.error || "Update failed.");
        return;
      }
      setFeedback("");
      setStatusMsg(`Updated → ${data.planId}`);
      onPlanUpdated?.(data.plan, data.summary);
    } catch {
      setStatusMsg("EZAN backend offline.");
    } finally {
      setBusyMode(null);
    }
  };

  const handleRender = async (quality = "preview") => {
    if (busyMode) return;
    setBusyMode(quality === "final" ? "final" : "render");
    setStatusMsg(
      quality === "final" ? "Rendering full 1080p HD..." : "Rendering preview MP4..."
    );
    try {
      const res = await fetch(`${API_BASE}/api/studio/render`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ planId: plan.plan_id, quality }),
      });
      const data = await res.json();
      if (!data.ok) {
        setStatusMsg(data.error || "Render failed.");
        return;
      }
      setStatusMsg(quality === "final" ? "HD render complete!" : "Preview ready!");
      onPlanUpdated?.(data.plan, data.message);
    } catch {
      setStatusMsg("Render failed — backend offline.");
    } finally {
      setBusyMode(null);
    }
  };

  const handleOpen = async (target) => {
    setBusyMode(`open_${target}`);
    try {
      const res = await fetch(`${API_BASE}/api/studio/open`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target, planId: plan.plan_id }),
      });
      const data = await res.json();
      setStatusMsg(data.ok ? `Opened ${target} live` : data.message || `Failed: ${target}`);
    } catch {
      setStatusMsg(`Could not open ${target}.`);
    } finally {
      setBusyMode(null);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 18, scale: 0.96 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 14, scale: 0.96 }}
      transition={{ duration: 0.22 }}
      className="relative z-30 w-full max-w-xl mb-2.5 rounded-2xl p-3 bg-[#051120]/88 backdrop-blur-2xl border border-[#00E5FF]/45 shadow-[0_18px_48px_rgba(0,0,0,0.82),0_0_28px_rgba(0,229,255,0.2),inset_0_1px_0_rgba(255,255,255,0.08)]"
    >
      {/* Header */}
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-2 min-w-0">
          <Film className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          <span className="text-[11px] font-display tracking-wider text-[#E8F9FF] truncate">
            {plan.title || plan.plan_id}
          </span>
          <span className="text-[8.5px] font-mono-hud px-1.5 py-0.5 rounded-full bg-[#00E5FF]/15 text-[#7CE7FF] border border-[#00E5FF]/35 shrink-0">
            {plan.template_id} · {plan.templateMeta?.aspect || "9:16"} · {plan.duration_sec}s
          </span>
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Close preview"
          className="text-[#7E9BAE] hover:text-rose-300 transition cursor-pointer p-0.5"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Player + Metadata Row */}
      <div className="flex gap-3 items-stretch">
        <div
          className={`relative rounded-xl overflow-hidden bg-black/80 border border-[#00E5FF]/30 shrink-0 flex items-center justify-center ${
            isVertical ? "w-[132px] h-[234px]" : "w-[260px] h-[146px]"
          }`}
        >
          {videoSrc ? (
            <video
              key={videoSrc}
              src={videoSrc}
              controls
              autoPlay
              loop
              playsInline
              className="w-full h-full object-contain bg-black"
            />
          ) : (
            <div className="p-2.5 text-center flex flex-col items-center gap-2">
              <Sparkles className="w-5 h-5 text-[#00E5FF]/80" />
              <span className="text-[9.5px] font-mono-hud text-[#9CC5DA]">
                Not rendered yet
              </span>
              <button
                type="button"
                disabled={Boolean(busyMode)}
                onClick={() => handleRender("preview")}
                className="px-2.5 py-1 rounded-full text-[9px] font-mono-hud bg-[#00E5FF]/20 border border-[#00E5FF]/60 text-[#E8F9FF] hover:bg-[#00E5FF]/35 transition cursor-pointer"
              >
                {busyMode === "render" ? "Rendering..." : "Render Preview"}
              </button>
            </div>
          )}
          {busyMode && (busyMode === "revise" || busyMode === "render" || busyMode === "final") && (
            <div className="absolute inset-0 bg-[#04101d]/75 backdrop-blur-sm flex flex-col items-center justify-center gap-1.5">
              <Loader2 className="w-5 h-5 text-[#00E5FF] animate-spin" />
              <span className="text-[9px] font-mono-hud text-[#D9F4FF]">
                {busyMode === "revise" ? "Updating..." : "Rendering..."}
              </span>
            </div>
          )}
        </div>

        {/* Right-side Details & Action Controls */}
        <div className="flex-1 min-w-0 flex flex-col justify-between gap-2">
          <div className="space-y-1.5">
            {plan.revision_notes && (
              <div className="text-[9px] font-mono-hud text-emerald-300/95 bg-emerald-500/10 border border-emerald-400/25 rounded-lg px-2 py-1 truncate">
                Updated: {plan.revision_notes}
              </div>
            )}
            <div className="text-[9.5px] font-mono-hud text-[#A8C8D9] line-clamp-3 leading-relaxed">
              {plan.rationale || "AI selected the optimal template, pacing, and assets for this video."}
            </div>

            {/* Selected Assets & Effects Badges */}
            <div className="flex flex-wrap gap-1 pt-0.5">
              {plan.music_asset_id && (
                <span className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-indigo-500/20 text-indigo-200 border border-indigo-400/30">
                  ♪ {plan.music_asset_id}
                </span>
              )}
              <span className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-slate-500/20 text-slate-200 border border-slate-400/25">
                Aa {plan.font_asset_id || "Clean Sans"}
              </span>
              {plan.lut_asset_id && (
                <span className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 border border-amber-400/30">
                  LUT {plan.lut_asset_id}
                </span>
              )}
              {plan.overlay_asset_id && (
                <span className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-200 border border-cyan-400/30">
                  FX {plan.overlay_asset_id}
                </span>
              )}
              {fxList.slice(0, 3).map((fx) => (
                <span
                  key={fx}
                  className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-fuchsia-500/18 text-fuchsia-200 border border-fuchsia-400/30"
                >
                  ✦ {fx}
                </span>
              ))}
              {mltList.slice(0, 2).map((mf) => (
                <span
                  key={mf}
                  className="text-[8px] font-mono-hud px-1.5 py-0.5 rounded bg-emerald-500/18 text-emerald-200 border border-emerald-400/30"
                >
                  MLT {mf}
                </span>
              ))}
            </div>
          </div>

          {/* Editor & Render Buttons */}
          <div className="flex flex-wrap gap-1.5">
            <button
              type="button"
              disabled={Boolean(busyMode)}
              onClick={() => handleOpen("remotion")}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[9px] font-mono-hud bg-[#00E5FF]/18 border border-[#00E5FF]/45 text-[#E5F9FF] hover:bg-[#00E5FF]/30 transition cursor-pointer disabled:opacity-50"
            >
              <MonitorPlay className="w-2.5 h-2.5" />
              <span>Remotion Live</span>
            </button>
            <button
              type="button"
              disabled={Boolean(busyMode)}
              onClick={() => handleOpen("kdenlive")}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[9px] font-mono-hud bg-emerald-500/18 border border-emerald-400/45 text-emerald-100 hover:bg-emerald-500/30 transition cursor-pointer disabled:opacity-50"
            >
              <Clapperboard className="w-2.5 h-2.5" />
              <span>Kdenlive Live</span>
            </button>
            <button
              type="button"
              disabled={Boolean(busyMode)}
              onClick={() => handleRender("final")}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-[9px] font-mono-hud bg-amber-500/18 border border-amber-400/45 text-amber-100 hover:bg-amber-500/30 transition cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className="w-2.5 h-2.5" />
              <span>{busyMode === "final" ? "Rendering..." : "Render HD"}</span>
            </button>
          </div>
        </div>
      </div>

      {/* Inline Revision Prompt Bar */}
      <form
        onSubmit={handleRevise}
        className="flex items-center gap-2 mt-2.5 pt-2 border-t border-[#00E5FF]/15"
      >
        <input
          type="text"
          value={feedback}
          onChange={(e) => setFeedback(e.target.value)}
          disabled={Boolean(busyMode)}
          placeholder="Tell EZAN what to update (e.g. 'faster cuts, remove overlay, darker mood')..."
          className="flex-1 bg-[#030B15]/85 border border-[#00E5FF]/25 focus:border-[#00E5FF]/70 rounded-full px-3 py-1.5 text-[10.5px] font-mono-hud text-[#E8F9FF] placeholder:text-[#6B8B9E] outline-none transition"
        />
        <button
          type="submit"
          disabled={!feedback.trim() || Boolean(busyMode)}
          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full text-[10px] font-mono-hud bg-[#00E5FF]/22 border border-[#00E5FF]/60 text-[#E8F9FF] hover:bg-[#00E5FF]/35 transition cursor-pointer disabled:opacity-40 shrink-0"
        >
          <Send className="w-3 h-3" />
          <span>Update</span>
        </button>
      </form>

      {statusMsg && (
        <div className="mt-1.5 text-[8.5px] font-mono-hud text-[#8FDDF5] truncate">
          {statusMsg}
        </div>
      )}
    </motion.div>
  );
}
