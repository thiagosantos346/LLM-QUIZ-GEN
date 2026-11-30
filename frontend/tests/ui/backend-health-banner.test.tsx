// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { createServices, NotebookApp } from "@/presentation";

describe("UI contract: Backend Offline banner vs /health 200 OK", () => {
  it("never renders Backend Offline when GET /health returns 200 OK even with 0 questions", async () => {
    const base = createServices({ latencyMs: 0, useHttp: false });
    const services = {
      ...base,
      isBackendOffline: () => true,
      getBackendApiError: () => "Erro na rota /api/v1/questions (HTTP 500): Falha simulada",
      probeBackendHealth: vi.fn(async () => ({
        ok: true,
        latencyMs: 8,
        url: "/health",
        status: 200,
      })),
    };

    render(<NotebookApp services={services} />);

    expect(
      await screen.findByRole("region", { name: "Onboarding de Primeiro Uso" })
    ).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Status do Backend" })).not.toBeInTheDocument();

    const apiAlert = await screen.findByRole("alert", { name: "Erro de API" });
    expect(apiAlert).toHaveTextContent("Erro na rota /api/v1/questions (HTTP 500)");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Testar Conexão Agora/ }));
    expect(services.probeBackendHealth).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: /OK · 8 ms/ })).toBeInTheDocument();
  });
});
