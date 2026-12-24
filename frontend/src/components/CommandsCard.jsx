import React, { useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import PanelHeader from "./ui/PanelHeader";
import { HUD_TRANSITIONS, PANEL_ENTER_LEFT } from "../motion/hudMotion";
import {
  AppWindow,
  Search,
  MonitorCog,
  Code2,
  GitBranch,
  BrainCircuit,
  FolderOpen,
  Settings,
  Terminal,
  ChevronRight,
  ChevronDown,
} from "lucide-react";

const COMMAND_ITEMS = [
  {
    id: "open_apps",
    label: "OPEN APPS",
    description: "Hyprland windows & app launcher",
    icon: AppWindow,
    prompt: "List open windows and launch Obsidian",
    subActions: [
      { id: "open_windows", label: "List Open Windows", prompt: "List currently open windows on Hyprland" },
      { id: "open_obsidian", label: "Launch Obsidian", prompt: "List open windows and launch Obsidian" },
      { id: "open_pong", label: "Launch CyberPong", prompt: "Launch CyberPong game" },
    ],
  },
  {
    id: "search_web",
    label: "SEARCH WEB",
    description: "Playwright headless web search",
    icon: Search,
    prompt: "Search the web for Arch Linux Hyprland IPC docs",
  },
  {
    id: "control_sys",
    label: "CONTROL SYSTEM",
    description: "RTX 4070 & host telemetry",
    icon: MonitorCog,
    prompt: "Inspect RTX 4070 GPU status, VRAM, and RAM",
    subActions: [
      { id: "gpu_vram", label: "GPU & VRAM Status", prompt: "Inspect RTX 4070 GPU status, VRAM, and RAM" },
      { id: "cpu_ram", label: "CPU & Memory Load", prompt: "Check current CPU and RAM utilization" },
    ],
  },
  {
    id: "review_code",
    label: "REVIEW CODE",
    description: "Automated diff & code audit",
    icon: Code2,
    prompt: "Review the code in core/dev_skills.py",
  },
  {
    id: "git_commit",
    label: "GIT AUTO COMMIT",
    description: "Conventional Commit preview",
    icon: GitBranch,
    prompt: "Preview a Conventional Commit message for working changes",
    subActions: [
      { id: "git_preview", label: "Preview Commit (Dry Run)", prompt: "Preview a Conventional Commit message for working changes" },
      { id: "git_diff", label: "Inspect Working Diff", prompt: "Show summary of current git working tree changes" },
    ],
  },
  {
    id: "get_info",
    label: "GET INFORMATION",
    description: "Episodic & RAG memory recall",
    icon: BrainCircuit,
    prompt: "Recall my preferences from episodic memory",
  },
  {
    id: "manage_files",
    label: "MANAGE FILES",
    description: "Workspace file & tree access",
    icon: FolderOpen,
    prompt: "List project modules in the workspace",
  },
  {
    id: "automate_tasks",
    label: "AUTOMATE TASKS",
    description: "Custom skill & workflow runner",
    icon: Settings,
    prompt: "Run the repo_health custom skill",
  },
];

export default function CommandsCard({
  onTriggerCommand,
  activeCommand = null,
  coreState = "IDLE",
}) {
  const [expandedId, setExpandedId] = useState(null);
  const itemRefs = useRef([]);

  const isBusy = coreState !== "IDLE" && coreState !== "READY";

  const handleModuleKeyDown = (e, idx, item) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      const next = itemRefs.current[(idx + 1) % COMMAND_ITEMS.length];
      next?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const prev =
        itemRefs.current[(idx - 1 + COMMAND_ITEMS.length) % COMMAND_ITEMS.length];
      prev?.focus();
    } else if (e.key === "ArrowRight" && item.subActions) {
      e.preventDefault();
      setExpandedId(item.id);
    } else if (e.key === "ArrowLeft" && expandedId === item.id) {
      e.preventDefault();
      setExpandedId(null);
    }
  };

  return (
    <motion.nav
      aria-label="EZAN Command Navigation"
      {...PANEL_ENTER_LEFT}
      className="hud-panel p-3.5 flex-1 flex flex-col min-h-0"
    >
      {/* Unified Panel Header */}
      <PanelHeader
        icon={Terminal}
        eyebrow="EZAN // NAV"
        title="Command Matrix"
        rightContent={
          <>
            <span
              className={`w-1.5 h-1.5 rounded-full transition-colors ${
                isBusy
                  ? "bg-amber-400 shadow-[0_0_6px_rgba(245,158,11,0.75)]"
                  : "bg-emerald-400 shadow-[0_0_6px_rgba(16,185,129,0.7)]"
              }`}
            />
            <span className="hud-meta-label">{COMMAND_ITEMS.length} MODULES</span>
          </>
        }
      />

      {/* Navigation Modules List */}
      <div className="flex-1 overflow-y-auto hud-scroll flex flex-col gap-1 pr-1">
        {COMMAND_ITEMS.map((item, idx) => {
          const Icon = item.icon;
          const isActive = activeCommand === item.label;
          const isExpanded = expandedId === item.id;
          const isDisabled = Boolean(item.disabled);

          return (
            <div key={item.id} className="flex flex-col">
              <div
                className={`relative flex items-center rounded-md border transition-all duration-200 ${
                  isDisabled
                    ? "opacity-40 border-transparent bg-transparent cursor-not-allowed"
                    : isActive
                    ? "bg-[#00E5FF]/10 border-[#00E5FF]/55 shadow-[0_0_14px_rgba(0,229,255,0.14)]"
                    : "border-transparent hover:border-[#00E5FF]/35 hover:bg-[#0A1928]/80"
                }`}
              >
                {/* Active Module Vertical Indicator */}
                {isActive && !isDisabled && (
                  <span
                    aria-hidden="true"
                    className="absolute left-0 top-1.5 bottom-1.5 w-[2.5px] rounded-r bg-[#00E5FF] shadow-[0_0_8px_#00E5FF]"
                  />
                )}

                <button
                  ref={(el) => {
                    itemRefs.current[idx] = el;
                  }}
                  type="button"
                  disabled={isDisabled}
                  aria-current={isActive ? "true" : undefined}
                  aria-expanded={item.subActions ? isExpanded : undefined}
                  title={`${item.label} — ${item.description}`}
                  onKeyDown={(e) => handleModuleKeyDown(e, idx, item)}
                  onClick={() => {
                    if (isDisabled) return;
                    onTriggerCommand?.(item.label, item.prompt);
                  }}
                  className="hud-focus group flex-1 min-w-0 flex items-center gap-2.5 px-2.5 py-2 text-left cursor-pointer disabled:cursor-not-allowed rounded-md"
                >
                  <span
                    className={`w-7 h-7 rounded flex items-center justify-center shrink-0 border transition-all duration-200 ${
                      isActive
                        ? "bg-[#00E5FF]/15 border-[#00E5FF]/70 text-[#E5F7FF] shadow-[0_0_10px_rgba(0,229,255,0.25)]"
                        : "bg-[#071321] border-[#00E5FF]/22 text-[#91A9B8] group-hover:text-[#00E5FF] group-hover:border-[#00E5FF]/50 group-hover:translate-x-[1px]"
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                  </span>

                  <div className="min-w-0 flex-1">
                    <div
                      className={`font-tech text-[12px] font-semibold tracking-[0.12em] truncate transition-colors ${
                        isActive
                          ? "text-[#E5F7FF]"
                          : "text-[#91A9B8] group-hover:text-[#E5F7FF]"
                      }`}
                    >
                      {item.label}
                    </div>
                    <div className="text-[10px] text-[#607B8D] truncate leading-tight">
                      {item.description}
                    </div>
                  </div>
                </button>

                {item.subActions ? (
                  <button
                    type="button"
                    disabled={isDisabled}
                    aria-label={`${isExpanded ? "Collapse" : "Expand"} ${item.label} actions`}
                    onClick={() =>
                      setExpandedId((prev) => (prev === item.id ? null : item.id))
                    }
                    className="hud-focus px-2 py-2 text-[#607B8D] hover:text-[#00E5FF] transition cursor-pointer shrink-0 rounded-r-md"
                  >
                    {isExpanded ? (
                      <ChevronDown className="w-3.5 h-3.5" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5" />
                    )}
                  </button>
                ) : (
                  <span
                    aria-hidden="true"
                    className={`pr-2.5 text-xs transition ${
                      isActive ? "text-[#00E5FF]" : "text-[#607B8D]"
                    }`}
                  >
                    ›
                  </span>
                )}
              </div>

              {/* Smooth Expandable Sub-Actions */}
              <AnimatePresence initial={false}>
                {item.subActions && isExpanded && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={HUD_TRANSITIONS.expand}
                    className="overflow-hidden pl-9 pr-2"
                  >
                    <div className="flex flex-col gap-0.5 py-1 border-l border-[#00E5FF]/20 pl-2.5 my-0.5">
                      {item.subActions.map((sub) => (
                        <button
                          key={sub.id}
                          type="button"
                          onClick={() => onTriggerCommand?.(item.label, sub.prompt)}
                          className="hud-focus text-left text-[11px] font-mono-hud text-[#91A9B8] hover:text-[#00E5FF] hover:bg-[#0A1928]/70 px-2 py-1 rounded transition cursor-pointer truncate"
                        >
                          {sub.label}
                        </button>
                      ))}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          );
        })}
      </div>
    </motion.nav>
  );
}
