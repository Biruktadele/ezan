import React, { useEffect, useState } from "react";
import { Calendar, Clock, Globe2, MapPin } from "lucide-react";
import PanelHeader, { StatusBadge } from "./ui/PanelHeader";

export default function TodayCard() {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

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

  return (
    <div className="hud-panel p-3.5 flex flex-col shrink-0">
      <PanelHeader
        icon={Clock}
        eyebrow="LOCAL CLOCK"
        title="Today"
        rightContent={<StatusBadge label="ARCH · HYPRLAND" tone="muted" />}
      />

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
    </div>
  );
}
