// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";

export type ProgressTone = "indigo" | "emerald" | "amber" | "red";

export interface OperationProgressBarProps {
  /** Primary stage/action label shown to the user. */
  readonly label: string;
  /** Optional secondary detail (filename, item counter, model name). */
  readonly detail?: string;
  /**
   * Determinate percentage (0-100). When omitted or null, uses a smooth
   * elapsed-time asymptotic estimator (0% → 92%) with a live seconds counter
   * so single-call LLM / PDF operations never look frozen.
   */
  readonly percent?: number | null;
  /** Expected duration in seconds for the asymptotic estimator (default 18s). */
  readonly expectedSeconds?: number;
  /** Visual color tone matching the action context. */
  readonly tone?: ProgressTone;
  /** Optional aria-label override for screen readers & tests. */
  readonly ariaLabel?: string;
}

const TONE_STYLES: Record<
  ProgressTone,
  {
    readonly box: string;
    readonly title: string;
    readonly meta: string;
    readonly track: string;
    readonly fill: string;
  }
> = {
  indigo: {
    box: "border-indigo-200/80 bg-indigo-50/70",
    title: "text-indigo-900",
    meta: "text-indigo-700",
    track: "bg-indigo-100",
    fill: "bg-indigo-600",
  },
  emerald: {
    box: "border-emerald-200/80 bg-emerald-50/70",
    title: "text-emerald-900",
    meta: "text-emerald-700",
    track: "bg-emerald-100",
    fill: "bg-emerald-600",
  },
  amber: {
    box: "border-amber-200/80 bg-amber-50/70",
    title: "text-amber-900",
    meta: "text-amber-700",
    track: "bg-amber-100",
    fill: "bg-amber-500",
  },
  red: {
    box: "border-red-200/80 bg-red-50/70",
    title: "text-red-900",
    meta: "text-red-700",
    track: "bg-red-100",
    fill: "bg-red-600",
  },
};

export function OperationProgressBar({
  label,
  detail,
  percent,
  expectedSeconds = 18,
  tone = "indigo",
  ariaLabel,
}: OperationProgressBarProps) {
  const isDeterminate = typeof percent === "number" && Number.isFinite(percent);
  const [elapsedSec, setElapsedSec] = useState(0);

  useEffect(() => {
    if (isDeterminate) return;
    setElapsedSec(0);
    const started = Date.now();
    const timer = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - started) / 1000));
    }, 500);
    return () => window.clearInterval(timer);
  }, [isDeterminate, label]);

  const computedPercent = isDeterminate
    ? Math.min(100, Math.max(0, Math.round(percent)))
    : Math.min(
        92,
        Math.max(8, Math.round(92 * (1 - Math.exp(-(elapsedSec + 1) / Math.max(3, expectedSeconds)))))
      );

  const styles = TONE_STYLES[tone];

  return (
    <div
      role="status"
      aria-live="polite"
      className={`space-y-1.5 rounded-2xl border px-4 py-3 text-xs ${styles.box}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={`min-w-0 flex-1 truncate font-semibold ${styles.title}`}>{label}</span>
        <span className={`shrink-0 font-mono font-bold ${styles.meta}`}>
          {isDeterminate ? `${computedPercent}%` : `~${computedPercent}% · ${elapsedSec}s`}
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={ariaLabel ?? label}
        aria-valuenow={computedPercent}
        aria-valuemin={0}
        aria-valuemax={100}
        className={`h-2 w-full overflow-hidden rounded-full ${styles.track}`}
      >
        <div
          className={`h-full rounded-full transition-all duration-300 ${styles.fill} ${
            computedPercent < 100 ? "animate-pulse" : ""
          }`}
          style={{ width: `${computedPercent}%` }}
        />
      </div>
      {detail && <p className={`truncate text-[11px] ${styles.meta}`}>{detail}</p>}
    </div>
  );
}
