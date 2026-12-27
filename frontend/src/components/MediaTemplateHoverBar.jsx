import React, { useEffect, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Clapperboard,
  Film,
  Image as ImageIcon,
  Layers,
  Loader2,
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
    vibe: "Fast Cuts · Vertical · Dynamic FX",
    bestFor: "TikToks, Reels, hooks & punchy vertical edits",
    accent: "#00E5FF",
    previewClass: "w-6 h-10",
  },
  tech_explainer: {
    id: "tech_explainer",
    name: "Tech Explainer",
    ratio: "16:9",
    res: "1920×1080",
    vibe: "Clean Lower-Thirds · Widescreen · Crisp",
    bestFor: "Tutorials, product demos, walkthroughs & YouTube",
    accent: "#38BDF8",
    previewClass: "w-11 h-6",
  },
  promo_card: {
    id: "promo_card",
    name: "Promo Card",
    ratio: "9:16",
    res: "1080×1920",
    vibe: "Kinetic Card · Subtle Glow · Clean Sans",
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
  const [statusMsg, setStatusMsg] = useState("");
  const [openingTarget, setOpeningTarget] = useState(null);
  const [libraryStats, setLibraryStats] = useState(null);

  useEffect(() => {
    let alive = true;
    fetch(`${API_BASE}/api/studio/library`)
      .then((r) => r.json())
      .then((d) => {
        if (alive && d?.ok) setLibraryStats(d);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  if (!items.length) return null;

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

  const runPlan = async (templateId, label, autoRender = true) => {
    if (!items.length || busyTpl) return;
    setBusyTpl(templateId);
    setStatusMsg(
      templateId === "auto"
        ? "AI is choosing the best template, FX & rendering preview..."
        : `Planning ${label} & rendering preview...`
    );
    try {
      const paths = items.map((i) => i.path);
      const res = await fetch(`${API_BASE}/api/studio/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          paths,
          templateId,
          autoRender,
          goal:
            userGoal && userGoal.trim()
              ? userGoal.trim()
              : templateId === "auto"
              ? "Auto-pick the best template, effects, pacing, and music from the full library with minimal tasteful typography."
              : `Create a clean ${label} edit using the best effects and assets from the full library with minimal tasteful typography.`,
        }),
      });
      const data = await res.json();
      if (!data.ok) {
        setStatusMsg(data.error || "Planning failed.");
        return;
      }
      setStatusMsg(`Ready: ${data.planId}`);
      onPlanCreated?.(data.summary, data.planId, data.plan);
      return data.planId;
    } catch {
      setStatusMsg("EZAN backend offline — start backend to plan edits.");
      return "";
    } finally {
      setBusyTpl(null);
    }
  };

  const handleOpenLiveDirect = async (target) => {
    setOpeningTarget(target);
    try {
      // Go straight to live view — auto-plans first without forcing manual template selection!
      const newPlanId = await runPlan("auto", "Auto AI Edit", false);
      const res = await fetch(`${API_BASE}/api/studio/open`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target, planId: newPlanId || "" }),
      });
      const data = await res.json();
      setStatusMsg(data.message || (data.ok ? `Opened ${target}` : `Failed to open ${target}`));
    } catch {
      setStatusMsg(`Could not open ${target}.`);
    } finally {
      setOpeningTarget(null);
    }
  };

  const libLabel = libraryStats
    ? `${libraryStats.communityCount || 0} FX · ${libraryStats.mltFilterCount || 0} MLT · ${libraryStats.assetCount || 0} assets`
    : "Full FX & MLT Library";

  return (
    <motion.div
      initial={{ opacity: 0, y: 12, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: 10, scale: 0.97 }}
      transition={{ duration: 0.22 }}
      className="relative z-30 w-full max-w-xl mb-2.5 rounded-2xl px-3.5 py-2.5 bg-[#061322]/78 backdrop-blur-xl border border-[#00E5FF]/35 shadow-[0_14px_40px_rgba(2,6,14,0.78),0_0_26px_rgba(0,229,255,0.16),inset_0_1px_0_rgba(255,255,255,0.08)]"
    >
      {/* Floating glass preview popover when hovering an optional template */}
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

      {/* Header + Full Library Indicator */}
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <Sparkles className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
          <span className="text-[10px] font-mono-hud text-[#D9F4FF] truncate">
            {summaryLabel} ready — let AI pick or override below
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="hidden sm:inline-flex items-center gap-1 text-[8px] font-mono-hud px-1.5 py-0.5 rounded-full bg-[#0A2238]/80 border border-[#00E5FF]/25 text-[#88D8EE]">
            <Layers className="w-2.5 h-2.5" />
            {libLabel}
          </span>
          <button
            type="button"
            onClick={() => {
              setStatusMsg("");
              onClearAll?.();
            }}
            title="Clear media"
            className="text-[#7E9BAE] hover:text-rose-300 transition cursor-pointer p-0.5"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Uploaded Chips */}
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

      {/* Primary No-Friction Action Row: Auto AI Edit + Direct Live Views */}
      <div className="flex items-center gap-1.5 mb-2">
        <button
          type="button"
          disabled={Boolean(busyTpl || openingTarget)}
          onClick={() => runPlan("auto", "Auto AI Edit", true)}
          className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-[10.5px] font-mono-hud font-semibold bg-gradient-to-r from-[#00E5FF]/28 to-emerald-400/22 border border-[#00E5FF]/65 text-[#EFFCFF] hover:from-[#00E5FF]/40 hover:to-emerald-400/35 shadow-[0_0_18px_rgba(0,229,255,0.22)] transition cursor-pointer disabled:opacity-55"
        >
          {busyTpl === "auto" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[#00E5FF]" />
          ) : (
            <Wand2 className="w-3.5 h-3.5 text-[#00E5FF]" />
          )}
          <span>{busyTpl === "auto" ? "AI Editing & Rendering..." : "Auto Edit — Let AI Choose Best"}</span>
        </button>

        <button
          type="button"
          disabled={Boolean(busyTpl || openingTarget)}
          onClick={() => handleOpenLiveDirect("remotion")}
          title="Go straight to Remotion Live View (auto-picks best template)"
          className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl text-[9.5px] font-mono-hud bg-[#082034]/85 border border-[#00E5FF]/35 text-[#D6F5FF] hover:border-[#00E5FF]/75 hover:bg-[#00E5FF]/20 transition cursor-pointer shrink-0 disabled:opacity-50"
        >
          <MonitorPlay className="w-3 h-3" />
          <span>{openingTarget === "remotion" ? "..." : "Live"}</span>
        </button>

        <button
          type="button"
          disabled={Boolean(busyTpl || openingTarget)}
          onClick={() => handleOpenLiveDirect("kdenlive")}
          title="Open straight in Kdenlive (auto-picks best template)"
          className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl text-[9.5px] font-mono-hud bg-emerald-500/15 border border-emerald-400/35 text-emerald-100 hover:border-emerald-400/75 hover:bg-emerald-500/25 transition cursor-pointer shrink-0 disabled:opacity-50"
        >
          <Clapperboard className="w-3 h-3" />
          <span>{openingTarget === "kdenlive" ? "..." : "Kdenlive"}</span>
        </button>
      </div>

      {/* Optional Manual Template Overrides */}
      <div className="flex items-center gap-1.5 mb-1">
        <span className="text-[8px] font-mono-hud uppercase tracking-widest text-[#7095AB]">
          Optional override:
        </span>
      </div>
      <div className="grid grid-cols-3 gap-1.5">
        {orderedTemplates.map((tpl) => {
          const isBusy = busyTpl === tpl.id;
          return (
            <button
              key={tpl.id}
              type="button"
              disabled={Boolean(busyTpl || openingTarget)}
              onMouseEnter={() => setHoveredId(tpl.id)}
              onMouseLeave={() => setHoveredId((prev) => (prev === tpl.id ? null : prev))}
              onClick={() => runPlan(tpl.id, tpl.name, true)}
              className={`group relative rounded-xl px-2 py-1 text-left transition-all duration-150 cursor-pointer backdrop-blur-md border ${
                hoveredId === tpl.id
                  ? "bg-[#0B2640]/85 border-[#00E5FF]/65 -translate-y-0.5"
                  : "bg-[#06182A]/60 border-[#00E5FF]/15 hover:border-[#00E5FF]/45"
              } disabled:opacity-50`}
            >
              <div className="flex items-center justify-between gap-1">
                <span className="text-[9.5px] font-mono-hud text-[#D9F2FF] truncate">
                  {isBusy ? "Working..." : tpl.name}
                </span>
                <span className="text-[7.5px] font-mono-hud text-[#79DDF2] shrink-0">
                  {tpl.ratio}
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {statusMsg && (
        <div className="mt-2 pt-1.5 border-t border-[#00E5FF]/15 text-[9px] font-mono-hud text-[#9CC5DA] truncate">
          {statusMsg}
        </div>
      )}
    </motion.div>
  );
}
