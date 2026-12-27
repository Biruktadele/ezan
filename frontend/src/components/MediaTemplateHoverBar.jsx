import React, { useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Clapperboard,
  Film,
  Image as ImageIcon,
  MonitorPlay,
  Sparkles,
  Wand2,
  X,
} from "lucide-react";

const API_BASE = "http://127.0.0.1:8000";

const TEMPLATE_META = {
  viral_reel: {
    id: "viral_reel",
    name: "Viral Reel",
    ratio: "9:16",
    res: "1080×1920",
    vibe: "Fast Cuts · Neon Cyan · Orbitron",
    bestFor: "TikToks, Reels, hooks & punchy vertical captions",
    accent: "#00E5FF",
    previewClass: "w-6 h-10",
  },
  tech_explainer: {
    id: "tech_explainer",
    name: "Tech Explainer",
    ratio: "16:9",
    res: "1920×1080",
    vibe: "Clean Lower-Thirds · Space Grotesk · Slate",
    bestFor: "Tutorials, product demos, walkthroughs & YouTube",
    accent: "#38BDF8",
    previewClass: "w-11 h-6",
  },
  promo_card: {
    id: "promo_card",
    name: "Promo Card",
    ratio: "9:16",
    res: "1080×1920",
    vibe: "Kinetic Card · Glow · Bebas / Orbitron",
    bestFor: "Launches (ASTU Connect / EZAN) & even 1–2 logos",
    accent: "#34D399",
    previewClass: "w-6 h-10",
  },
};

export default function MediaTemplateHoverBar({
  items = [],
  recommendedIds = ["viral_reel", "promo_card", "tech_explainer"],
  userGoal = "",
  onRemoveItem,
  onClearAll,
  onPlanCreated,
}) {
  const [hoveredId, setHoveredId] = useState(null);
  const [busyTpl, setBusyTpl] = useState(null);
  const [lastPlan, setLastPlan] = useState(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [openingTarget, setOpeningTarget] = useState(null);

  if (!items.length && !lastPlan) return null;

  const videoCount = items.filter((i) => i.kind === "video").length;
  const imageCount = items.filter((i) => i.kind === "image").length;
  const summaryLabel = [
    videoCount ? `${videoCount} video${videoCount > 1 ? "s" : ""}` : null,
    imageCount ? `${imageCount} image${imageCount > 1 ? "s" : ""}` : null,
  ]
    .filter(Boolean)
    .join(" + ");

  const orderedTemplates = [
    ...recommendedIds.filter((id) => TEMPLATE_META[id]),
    ...Object.keys(TEMPLATE_META).filter((id) => !recommendedIds.includes(id)),
  ].map((id) => TEMPLATE_META[id]);

  const activeHover = hoveredId ? TEMPLATE_META[hoveredId] : null;

  const handleChooseTemplate = async (tpl) => {
    if (!items.length || busyTpl) return;
    setBusyTpl(tpl.id);
    setStatusMsg(`Gemini is planning your ${tpl.name}...`);
    setLastPlan(null);
    try {
      const paths = items.map((i) => i.path);
      const res = await fetch(`${API_BASE}/api/studio/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          paths,
          templateId: tpl.id,
          goal:
            (userGoal && userGoal.trim())
              ? `${userGoal.trim()} (Template: ${tpl.name} ${tpl.ratio}; use the best music, SFX, font, LUT, and overlay from our asset library.)`
              : `Create a polished ${tpl.name} (${tpl.ratio}) using the best music, SFX, font, LUT, and overlay from our asset library.`,
        }),
      });
      const data = await res.json();
      if (!data.ok) {
        setStatusMsg(data.error || "Planning failed.");
        return;
      }
      setLastPlan({ planId: data.planId, templateId: tpl.id, name: tpl.name, summary: data.summary });
      setStatusMsg(`Ready: ${data.planId}`);
      onPlanCreated?.(data.summary, data.planId);
    } catch {
      setStatusMsg("EZAN backend offline — start backend to plan edits.");
    } finally {
      setBusyTpl(null);
    }
  };

  const handleOpenEditor = async (target) => {
    setOpeningTarget(target);
    try {
      const res = await fetch(`${API_BASE}/api/studio/open`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target, planId: lastPlan?.planId || "" }),
      });
      const data = await res.json();
      setStatusMsg(data.message || (data.ok ? `Opened ${target}` : `Failed to open ${target}`));
    } catch {
      setStatusMsg(`Could not open ${target}.`);
    } finally {
      setOpeningTarget(null);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 12, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 10, scale: 0.97 }}
      transition={{ duration: 0.22 }}
      className="relative z-30 w-full max-w-xl mb-2.5 rounded-2xl px-3.5 py-2.5 bg-[#061322]/78 backdrop-blur-xl border border-[#00E5FF]/35 shadow-[0_14px_40px_rgba(2,6,14,0.78),0_0_26px_rgba(0,229,255,0.16),inset_0_1px_0_rgba(255,255,255,0.08)]"
    >
      {/* Floating glass preview popover when hovering a template */}
      <AnimatePresence>
        {activeHover && (
          <motion.div
            key={activeHover.id}
            initial={{ opacity: 0, y: 8, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.96 }}
            transition={{ duration: 0.16 }}
            className="pointer-events-none absolute -top-24 left-3 right-3 rounded-xl px-3.5 py-2.5 bg-[#04101d]/88 backdrop-blur-2xl border border-[#00E5FF]/45 shadow-[0_14px_36px_rgba(0,0,0,0.72),0_0_24px_rgba(0,229,255,0.22)] flex items-center gap-3"
          >
            <div
              className={`${activeHover.previewClass} rounded-md border flex items-center justify-center shrink-0`}
              style={{
                borderColor: `${activeHover.accent}aa`,
                background: `linear-gradient(135deg, ${activeHover.accent}33, rgba(4,16,30,0.9))`,
                boxShadow: `0 0 14px ${activeHover.accent}44`,
              }}
            >
              <span className="text-[7px] font-mono-hud font-bold text-white">{activeHover.ratio}</span>
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="text-[11px] font-display tracking-wider text-[#E8F9FF]">
                  {activeHover.name}
                </span>
                <span
                  className="text-[8.5px] font-mono-hud px-1.5 py-0.5 rounded-full"
                  style={{ background: `${activeHover.accent}22`, color: activeHover.accent }}
                >
                  {activeHover.res}
                </span>
              </div>
              <div className="text-[9.5px] font-mono-hud text-[#9CC0D4] truncate mt-0.5">
                {activeHover.bestFor}
              </div>
              <div className="text-[8.5px] font-mono-hud text-[#6EE7F9]/85 truncate mt-0.5">
                {activeHover.vibe}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Header + Uploaded Chips */}
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sparkles className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          <span className="text-[10px] font-mono-hud text-[#D9F4FF] truncate">
            {summaryLabel
              ? `${summaryLabel} ready — edit with a recommended template?`
              : "Edit plan ready"}
          </span>
        </div>
        <button
          type="button"
          onClick={() => {
            setLastPlan(null);
            setStatusMsg("");
            onClearAll?.();
          }}
          title="Clear media"
          className="text-[#7E9BAE] hover:text-rose-300 transition cursor-pointer p-0.5"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {items.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mb-2">
          {items.map((item) => (
            <span
              key={item.path}
              className="inline-flex items-center gap-1.5 rounded-full bg-[#092035]/80 border border-[#00E5FF]/25 px-2 py-0.5 text-[9.5px] font-mono-hud text-[#CFEFFF] max-w-[190px]"
            >
              {item.kind === "video" ? (
                <Film className="w-2.5 h-2.5 text-[#00E5FF] shrink-0" />
              ) : (
                <ImageIcon className="w-2.5 h-2.5 text-emerald-300 shrink-0" />
              )}
              <span className="truncate">{item.name}</span>
              <button
                type="button"
                onClick={() => onRemoveItem?.(item.path)}
                className="text-[#7E9BAE] hover:text-rose-300 cursor-pointer"
              >
                <X className="w-2.5 h-2.5" />
              </button>
            </span>
          ))}
        </div>
      )}

      {/* Recommended Template Hover Strip */}
      {items.length > 0 && (
        <div className="grid grid-cols-3 gap-1.5">
          {orderedTemplates.map((tpl) => {
            const isRec = recommendedIds[0] === tpl.id;
            const isBusy = busyTpl === tpl.id;
            return (
              <button
                key={tpl.id}
                type="button"
                disabled={Boolean(busyTpl)}
                onMouseEnter={() => setHoveredId(tpl.id)}
                onMouseLeave={() => setHoveredId((prev) => (prev === tpl.id ? null : prev))}
                onClick={() => handleChooseTemplate(tpl)}
                className={`group relative rounded-xl px-2 py-1.5 text-left transition-all duration-150 cursor-pointer backdrop-blur-md border ${
                  hoveredId === tpl.id
                    ? "bg-[#0B2640]/85 border-[#00E5FF]/70 shadow-[0_0_16px_rgba(0,229,255,0.28)] -translate-y-0.5"
                    : "bg-[#06182A]/70 border-[#00E5FF]/20 hover:border-[#00E5FF]/55"
                } disabled:opacity-50`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[10px] font-mono-hud font-semibold text-[#E8F9FF] truncate">
                    {isBusy ? "Planning..." : tpl.name}
                  </span>
                  <span className="text-[8px] font-mono-hud text-[#79DDF2] shrink-0">
                    {tpl.ratio}
                  </span>
                </div>
                <div className="flex items-center gap-1 mt-0.5">
                  <Wand2 className="w-2.5 h-2.5 text-[#00E5FF]/80" />
                  <span className="text-[8px] font-mono-hud text-[#8FB0C3] truncate">
                    {isRec ? "★ Recommended" : "Hover to preview"}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Live Preview Action Buttons once plan is built */}
      {(lastPlan || statusMsg) && (
        <div className="flex items-center justify-between gap-2 mt-2 pt-2 border-t border-[#00E5FF]/15">
          <span className="text-[9px] font-mono-hud text-[#9CC5DA] truncate">
            {statusMsg}
          </span>
          {lastPlan && (
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                disabled={openingTarget === "remotion"}
                onClick={() => handleOpenEditor("remotion")}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9px] font-mono-hud bg-[#00E5FF]/18 border border-[#00E5FF]/50 text-[#E5F9FF] hover:bg-[#00E5FF]/30 transition cursor-pointer"
              >
                <MonitorPlay className="w-2.5 h-2.5" />
                <span>{openingTarget === "remotion" ? "..." : "Remotion Live"}</span>
              </button>
              <button
                type="button"
                disabled={openingTarget === "kdenlive"}
                onClick={() => handleOpenEditor("kdenlive")}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[9px] font-mono-hud bg-emerald-500/18 border border-emerald-400/50 text-emerald-100 hover:bg-emerald-500/30 transition cursor-pointer"
              >
                <Clapperboard className="w-2.5 h-2.5" />
                <span>{openingTarget === "kdenlive" ? "..." : "Kdenlive Live"}</span>
              </button>
            </div>
          )}
        </div>
      )}
    </motion.div>
  );
}
