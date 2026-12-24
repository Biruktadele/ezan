import React, { useState } from "react";
import { GripVertical } from "lucide-react";

const MIN_CARD_H = 88;
const MAX_CARD_H = 620;

/**
 * Reusable draggable + 2D-resizable HUD card wrapper.
 * Supports:
 * - Cross-wing drag-and-drop reordering via HTML5 DnD
 * - Per-card vertical resize (bottom edge, double-click resets to auto)
 * - Wing horizontal resize (inner edge: right side on left wing, left side on right wing)
 * - Corner diagonal resize (both width & height together)
 */
export default function DockableCard({
  cardId,
  side, // "left" | "right"
  height = null,
  onResizeHeight,
  onResetHeight,
  onStartWidthResize,
  onResetWidth,
  isWidthResizing = false,
  isDragging = false,
  isDropTarget = false,
  onDragStartCard,
  onDragOverCard,
  onDropOnCard,
  onDragEndCard,
  children,
}) {
  const [resizingH, setResizingH] = useState(false);

  const startHeightResize = (e) => {
    e.preventDefault();
    e.stopPropagation();
    const cardEl = e.currentTarget.closest("[data-dock-card]");
    const startH = height || cardEl?.getBoundingClientRect().height || 180;
    const startY = e.clientY;
    setResizingH(true);

    const onMove = (mv) => {
      const next = Math.min(MAX_CARD_H, Math.max(MIN_CARD_H, Math.round(startH + (mv.clientY - startY))));
      onResizeHeight?.(cardId, next);
    };
    const onUp = () => {
      setResizingH(false);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const startCornerResize = (e) => {
    startHeightResize(e);
    onStartWidthResize?.(e, side);
  };

  const isLeft = side === "left";

  return (
    <div
      data-dock-card={cardId}
      draggable={!resizingH && !isWidthResizing}
      onDragStart={(e) => {
        // Don't hijack drag when interacting with inputs, textareas, buttons, or resize handles
        const tag = e.target?.tagName?.toLowerCase();
        if (tag === "input" || tag === "textarea" || tag === "select") {
          e.preventDefault();
          return;
        }
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", cardId);
        onDragStartCard?.(cardId, side);
      }}
      onDragOver={(e) => {
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        onDragOverCard?.(cardId, side);
      }}
      onDrop={(e) => {
        e.preventDefault();
        e.stopPropagation();
        const draggedId = e.dataTransfer.getData("text/plain") || cardId;
        onDropOnCard?.(draggedId, cardId, side);
      }}
      onDragEnd={() => onDragEndCard?.()}
      style={height ? { height: `${height}px` } : undefined}
      className={`group/dock relative shrink-0 rounded-lg transition-all ${
        height ? "flex flex-col overflow-hidden" : ""
      } ${isDragging ? "opacity-45 scale-[0.985]" : "opacity-100"} ${
        isDropTarget
          ? "ring-2 ring-[#00E5FF]/80 shadow-[0_0_20px_rgba(0,229,255,0.28)]"
          : ""
      } ${resizingH || isWidthResizing ? "select-none" : ""}`}
    >
      {/* Make child panel stretch to fill custom resized height cleanly */}
      <div className={height ? "flex-1 min-h-0 flex flex-col [&>*]:flex-1 [&>*]:min-h-0" : ""}>
        {children}
      </div>

      {/* Subtle hover-revealed drag handle (grab to move or switch left/right side) */}
      <div
        title="Drag to move or switch sides"
        className="absolute top-1.5 right-1.5 z-30 opacity-0 group-hover/dock:opacity-90 focus-within:opacity-100 transition-opacity cursor-grab active:cursor-grabbing p-0.5 rounded bg-[#030811]/70 text-[#79DDF2] hover:text-[#E5F7FF]"
      >
        <GripVertical className="w-3.5 h-3.5" />
      </div>

      {/* Bottom edge vertical resize handle (double-click resets to auto height) */}
      <div
        role="separator"
        aria-orientation="horizontal"
        title="Drag to resize height · Double-click to reset"
        draggable={false}
        onMouseDown={startHeightResize}
        onDoubleClick={() => onResetHeight?.(cardId)}
        className="group/h absolute inset-x-4 bottom-0 h-2.5 cursor-ns-resize flex items-end justify-center pb-0.5 z-20"
      >
        <span
          className={`h-0.5 rounded-full transition-all ${
            resizingH
              ? "w-14 bg-[#00E5FF]/90 shadow-[0_0_8px_rgba(0,229,255,0.85)]"
              : "w-8 bg-[#00E5FF]/0 group-hover/dock:bg-[#00E5FF]/30 group-hover/h:w-12 group-hover/h:bg-[#00E5FF]/85"
          }`}
        />
      </div>

      {/* Inner side edge horizontal resize handle (double-click resets wing width) */}
      <div
        role="separator"
        aria-orientation="vertical"
        title="Drag to resize side width · Double-click to reset"
        draggable={false}
        onMouseDown={(e) => {
          e.stopPropagation();
          onStartWidthResize?.(e, side);
        }}
        onDoubleClick={() => onResetWidth?.(side)}
        className={`group/w absolute inset-y-4 ${
          isLeft ? "right-0 pr-0.5 justify-end" : "left-0 pl-0.5 justify-start"
        } w-2.5 cursor-ew-resize flex items-center z-20`}
      >
        <span
          className={`w-0.5 rounded-full transition-all ${
            isWidthResizing
              ? "h-14 bg-[#00E5FF]/90 shadow-[0_0_8px_rgba(0,229,255,0.85)]"
              : "h-8 bg-[#00E5FF]/0 group-hover/dock:bg-[#00E5FF]/30 group-hover/w:h-12 group-hover/w:bg-[#00E5FF]/85"
          }`}
        />
      </div>

      {/* Inner bottom corner diagonal resize handle (resizes both width & height) */}
      <div
        title="Drag to resize both · Double-click to reset"
        draggable={false}
        onMouseDown={startCornerResize}
        onDoubleClick={() => {
          onResetHeight?.(cardId);
          onResetWidth?.(side);
        }}
        className={`group/c absolute bottom-0 ${
          isLeft ? "right-0 cursor-nwse-resize justify-end" : "left-0 cursor-nesw-resize justify-start"
        } w-4 h-4 z-30 flex items-end p-1`}
      >
        <span
          className={`w-2 h-2 border-b-2 transition-colors ${
            isLeft ? "border-r-2 rounded-br-[2px]" : "border-l-2 rounded-bl-[2px]"
          } ${
            resizingH || isWidthResizing
              ? "border-[#00E5FF]"
              : "border-[#00E5FF]/0 group-hover/dock:border-[#00E5FF]/40 group-hover/c:border-[#00E5FF]"
          }`}
        />
      </div>
    </div>
  );
}
