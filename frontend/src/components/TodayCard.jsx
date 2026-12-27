import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bell,
  Brain,
  Calendar,
  Clock,
  Globe2,
  MapPin,
  Plus,
  RefreshCw,
} from "lucide-react";
import PanelHeader, { StatusBadge } from "./ui/PanelHeader";

const API_BASE = "http://127.0.0.1:8000";
const TABS = [
  { id: "clock", label: "CLOCK" },
  { id: "alerts", label: "ALERTS" },
  { id: "reminders", label: "REMIND" },
  { id: "memories", label: "MEM" },
];

export default function TodayCard() {
  const [now, setNow] = useState(() => new Date());
  const [tab, setTab] = useState("clock");
  const [alerts, setAlerts] = useState([]);
  const [reminders, setReminders] = useState([]);
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [offline, setOffline] = useState(false);
  const [remText, setRemText] = useState("");
  const [remMins, setRemMins] = useState("30");
  const [remError, setRemError] = useState("");

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  const refreshAll = useCallback(async () => {
    setLoading(true);
    try {
      const [aRes, rRes, mRes] = await Promise.all([
        fetch(`${API_BASE}/api/alerts`),
        fetch(`${API_BASE}/api/reminders`),
        fetch(`${API_BASE}/api/memories`),
      ]);
      const [aJson, rJson, mJson] = await Promise.all([
        aRes.json().catch(() => ({})),
        rRes.json().catch(() => ({})),
        mRes.json().catch(() => ({})),
      ]);
      setAlerts(Array.isArray(aJson.alerts) ? aJson.alerts : []);
      setReminders(Array.isArray(rJson.reminders) ? rJson.reminders : []);
      setMemories(Array.isArray(mJson.episodes) ? mJson.episodes : []);
      setOffline(false);
    } catch {
      setOffline(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
    const poll = setInterval(refreshAll, 25000);
    return () => clearInterval(poll);
  }, [refreshAll]);

  const handleAddReminder = async (e) => {
    e.preventDefault();
    const msg = remText.trim();
    if (!msg) return;
    setRemError("");
    const mins = parseFloat(remMins);
    try {
      const res = await fetch(`${API_BASE}/api/reminders`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: msg,
          in_minutes: Number.isFinite(mins) && mins >= 0 ? mins : 30,
        }),
      });
      const data = await res.json();
      if (!data.ok) {
        setRemError(data.error || "Failed to create reminder.");
        return;
      }
      setRemText("");
      refreshAll();
    } catch {
      setRemError("Backend unreachable.");
    }
  };

  const dateText = now
    .toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "2-digit",
      year: "numeric",
    })
    .toUpperCase();

  const timeText = now.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "Local";

  const alertCount = alerts.length;
  const remCount = reminders.filter((r) => !r.fired).length;

  return (
    <div className="hud-panel p-3.5 flex flex-col shrink-0 gap-2">
      <PanelHeader
        icon={tab === "alerts" ? AlertTriangle : tab === "reminders" ? Bell : tab === "memories" ? Brain : Clock}
        eyebrow="LOCAL OPS & CLOCK"
        title={tab === "clock" ? "Today" : tab === "alerts" ? "Alerts" : tab === "reminders" ? "Reminders" : "Memories"}
        rightContent={
          <div className="flex items-center gap-1.5">
            {tab !== "clock" && (
              <button
                onClick={refreshAll}
                title="Refresh"
                className="text-[#7E9BAE] hover:text-[#00E5FF] transition cursor-pointer"
              >
                <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
              </button>
            )}
            <StatusBadge
              label={offline ? "API OFFLINE" : "ARCH · LIVE"}
              tone={offline ? "muted" : "cyan"}
            />
          </div>
        }
      />

      <div className="flex gap-1 bg-[#030811]/60 p-0.5 rounded-full">
        {TABS.map((t) => {
          const active = tab === t.id;
          const badge =
            t.id === "alerts" && alertCount > 0
              ? alertCount
              : t.id === "reminders" && remCount > 0
              ? remCount
              : null;
          return (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`flex-1 px-1.5 py-0.5 text-[9px] font-mono-hud rounded-full transition cursor-pointer flex items-center justify-center gap-1 ${
                active
                  ? "bg-[#00E5FF]/20 text-[#E5F7FF] shadow-[0_0_8px_rgba(0,229,255,0.22)]"
                  : "text-[#7E9BAE] hover:text-[#E5F7FF]"
              }`}
            >
              <span>{t.label}</span>
              {badge !== null && (
                <span className="px-1 rounded-full bg-amber-400/25 text-amber-200 text-[8px]">
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {tab === "clock" && (
        <div className="grid grid-cols-1 gap-1.5 text-[11px] font-mono-hud text-[#91A9B8]">
          <div className="flex items-center gap-2.5">
            <Calendar className="w-3.5 h-3.5 text-[#00AFCB] shrink-0" />
            <span className="text-[#E5F7FF] truncate">{dateText}</span>
          </div>
          <div className="flex items-center gap-2.5">
            <Clock className="w-3.5 h-3.5 text-[#00E5FF] shrink-0" />
            <span className="text-[#00E5FF] font-semibold tracking-wider">{timeText}</span>
          </div>
          <div className="flex items-center gap-2.5">
            <Globe2 className="w-3.5 h-3.5 text-[#00AFCB] shrink-0" />
            <span className="truncate">{tz}</span>
          </div>
          <div className="flex items-center gap-2.5">
            <MapPin className="w-3.5 h-3.5 text-[#607B8D] shrink-0" />
            <span className="truncate">Local Workstation Node</span>
          </div>
        </div>
      )}

      {tab === "alerts" && (
        <div className="max-h-[126px] overflow-y-auto space-y-1.5 text-[10px] font-mono-hud pr-0.5">
          {alerts.length === 0 ? (
            <div className="text-[#7E9BAE] py-2 text-center">
              {offline ? "Backend offline." : "All systems nominal — no active alerts."}
            </div>
          ) : (
            alerts.map((a, idx) => (
              <div
                key={idx}
                className="rounded-md bg-amber-500/10 border border-amber-400/20 px-2 py-1.5 text-amber-100 leading-snug"
              >
                <span className="font-semibold uppercase mr-1 text-amber-300">
                  {a.severity || a.level || "ALERT"}:
                </span>
                {a.message || a.title || (typeof a === "string" ? a : JSON.stringify(a))}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "reminders" && (
        <div className="flex flex-col gap-1.5 text-[10px] font-mono-hud">
          <form onSubmit={handleAddReminder} className="flex gap-1">
            <input
              type="text"
              value={remText}
              onChange={(e) => setRemText(e.target.value)}
              placeholder="New reminder..."
              className="flex-1 min-w-0 bg-[#030A14]/80 border border-[#00E5FF]/20 rounded px-2 py-1 text-[10px] text-[#E5F7FF] placeholder-[#5F7B8C] focus:outline-none focus:border-[#00E5FF]/50"
            />
            <input
              type="number"
              min="1"
              max="10080"
              value={remMins}
              onChange={(e) => setRemMins(e.target.value)}
              title="Minutes from now"
              className="w-12 bg-[#030A14]/80 border border-[#00E5FF]/20 rounded px-1.5 py-1 text-[10px] text-[#00E5FF] text-center focus:outline-none"
            />
            <button
              type="submit"
              title="Add reminder (minutes)"
              className="px-1.5 rounded bg-[#00E5FF]/20 hover:bg-[#00E5FF]/30 text-[#E5F7FF] cursor-pointer"
            >
              <Plus className="w-3 h-3" />
            </button>
          </form>
          {remError && <div className="text-rose-300 text-[9px]">{remError}</div>}
          <div className="max-h-[96px] overflow-y-auto space-y-1 pr-0.5">
            {reminders.length === 0 ? (
              <div className="text-[#7E9BAE] py-1.5 text-center">No active reminders.</div>
            ) : (
              reminders.slice(0, 8).map((r) => (
                <div
                  key={r.id || r.message}
                  className={`rounded px-2 py-1 border ${
                    r.fired
                      ? "bg-[#04101f]/40 border-[#1A3548]/40 text-[#607B8D] line-through"
                      : "bg-[#00E5FF]/8 border-[#00E5FF]/20 text-[#D8F3FF]"
                  }`}
                >
                  <div className="truncate">{r.message}</div>
                  {r.due_human || r.at_time ? (
                    <div className="text-[8.5px] text-[#79DDF2]/80">
                      {r.due_human || r.at_time}
                    </div>
                  ) : null}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === "memories" && (
        <div className="max-h-[126px] overflow-y-auto space-y-1.5 text-[10px] font-mono-hud pr-0.5">
          {memories.length === 0 ? (
            <div className="text-[#7E9BAE] py-2 text-center">
              {offline ? "Backend offline." : "No episodic memories saved yet."}
            </div>
          ) : (
            memories.slice(0, 8).map((m, idx) => (
              <div
                key={m.id || idx}
                className="rounded-md bg-[#04101f]/70 border border-[#00E5FF]/15 px-2 py-1.5 text-[#CFE8F4] leading-snug"
              >
                <div className="text-[8.5px] uppercase text-[#00AFCB] mb-0.5">
                  {m.category || m.kind || "MEMORY"}
                </div>
                <div className="line-clamp-2">{m.content || m.fact || m.summary}</div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
