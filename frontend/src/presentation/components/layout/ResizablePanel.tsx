// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { MaterialIcon } from "../shared/MaterialIcon";

export interface ResizablePanelProps {
  readonly title: string;
  readonly icon: string;
  readonly side: "left" | "right";
  readonly width: number;
  readonly collapsed: boolean;
  readonly onWidthChange: (w: number) => void;
  readonly onToggle: () => void;
  readonly children: ReactNode;
}

const MIN = 240;
const MAX = 560;
const clamp = (n: number) => Math.min(MAX, Math.max(MIN, n));

export function ResizablePanel(p: ResizablePanelProps) {
  const drag = useRef<{ startX: number; startWidth: number } | null>(null);
  const dir = p.side === "left" ? 1 : -1;

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    drag.current = { startX: e.clientX, startWidth: p.width };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (drag.current) p.onWidthChange(clamp(drag.current.startWidth + dir * (e.clientX - drag.current.startX)));
  };
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") p.onWidthChange(clamp(p.width - dir * 24));
    if (e.key === "ArrowRight") p.onWidthChange(clamp(p.width + dir * 24));
  };

  const handle = (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={`Redimensionar painel ${p.title}`}
      aria-valuemin={MIN}
      aria-valuemax={MAX}
      aria-valuenow={p.width}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={() => (drag.current = null)}
      onKeyDown={onKeyDown}
      className="hidden w-1.5 shrink-0 cursor-col-resize rounded-full hover:bg-indigo-200 focus:bg-indigo-300 focus:outline-none md:block"
    />
  );

  const section = p.collapsed ? (
    <section aria-label={p.title} className="flex w-14 shrink-0 flex-col items-center rounded-3xl bg-white py-3 shadow-sm ring-1 ring-slate-200">
      <button type="button" onClick={p.onToggle} aria-label={`Expandir painel ${p.title}`} aria-expanded={false}
        className="rounded-full p-2 text-slate-600 hover:bg-slate-100">
        <MaterialIcon name={p.icon} />
      </button>
    </section>
  ) : (
    <section aria-label={p.title} style={{ width: p.width }}
      className="flex min-h-0 max-w-full shrink-0 flex-col overflow-hidden rounded-3xl bg-white shadow-sm ring-1 ring-slate-200">
      <header className="flex items-center justify-between px-5 py-3">
        <h2 className="flex items-center gap-2 font-display text-base font-bold text-slate-800">
          <MaterialIcon name={p.icon} className="text-indigo-600" /> {p.title}
        </h2>
        <button type="button" onClick={p.onToggle} aria-label={`Recolher painel ${p.title}`} aria-expanded
          className="rounded-full p-1.5 text-slate-500 hover:bg-slate-100">
          <MaterialIcon name={p.side === "left" ? "left_panel_close" : "right_panel_close"} />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-5">{p.children}</div>
    </section>
  );

  return p.side === "left" ? <>{section}{!p.collapsed && handle}</> : <>{!p.collapsed && handle}{section}</>;
}
