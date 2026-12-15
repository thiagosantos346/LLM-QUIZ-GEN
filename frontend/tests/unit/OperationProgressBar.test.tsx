// SPDX-License-Identifier: AGPL-3.0-only

import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { OperationProgressBar } from "@/presentation/components/shared/OperationProgressBar";

describe("OperationProgressBar", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders exact percentage and detail in determinate mode", () => {
    render(
      <OperationProgressBar
        label="Estruturando edital com IA…"
        detail="3 / 5 disciplinas"
        percent={60}
      />
    );

    expect(screen.getByRole("status")).toBeInTheDocument();
    expect(screen.getByText("Estruturando edital com IA…")).toBeInTheDocument();
    expect(screen.getByText("60%")).toBeInTheDocument();
    expect(screen.getByText("3 / 5 disciplinas")).toBeInTheDocument();

    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "60");
    expect(bar).toHaveAttribute("aria-valuemin", "0");
    expect(bar).toHaveAttribute("aria-valuemax", "100");
  });

  it("advances estimated percentage and elapsed seconds in timed mode", () => {
    vi.useFakeTimers();
    render(
      <OperationProgressBar
        label="Gerando questões com IA…"
        expectedSeconds={10}
      />
    );

    const bar = screen.getByRole("progressbar");
    const initialVal = Number(bar.getAttribute("aria-valuenow"));
    expect(initialVal).toBeGreaterThanOrEqual(8);
    expect(screen.getByText(/· 0s/)).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(5000);
    });

    const laterVal = Number(bar.getAttribute("aria-valuenow"));
    expect(laterVal).toBeGreaterThan(initialVal);
    expect(laterVal).toBeLessThanOrEqual(92);
    expect(screen.getByText(/· 5s/)).toBeInTheDocument();
  });
});
