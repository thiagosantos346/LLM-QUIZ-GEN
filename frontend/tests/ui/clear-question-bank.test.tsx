// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { seedQuestions } from "../fixtures/seed";

describe("UI flow: Limpar Banco de Questões com confirmação obrigatória", () => {
  it("requires explicit confirmation and returns to Onboarding Empty State after clearing", async () => {
    const user = userEvent.setup();
    const initial = seedQuestions();
    const services = createServices({
      latencyMs: 0,
      useHttp: false,
      seedQuestions: initial,
    });

    render(<NotebookApp services={services} />);

    // Open Explorer tab and click Limpar Banco de Questões
    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    const explorer = screen.getByRole("tabpanel");
    const clearBtn = await within(explorer).findByRole("button", {
      name: /Limpar Banco de Questões/,
    });
    await user.click(clearBtn);

    const dialog = await screen.findByRole("dialog", {
      name: "Confirmar limpeza do banco de questões",
    });
    expect(within(dialog).getByText(new RegExp(`${initial.length} questão`))).toBeInTheDocument();
    expect(within(dialog).getByText(/imagens recortadas e os índices RAG/)).toBeInTheDocument();
    expect(within(dialog).getByText(/editais cadastrados e chaves de API/)).toBeInTheDocument();

    // Cancel keeps questions intact
    await user.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog", { name: "Confirmar limpeza do banco de questões" })).not.toBeInTheDocument();
    expect(await services.questions.list()).toHaveLength(initial.length);

    // Confirm clears everything and transitions back to Simulado -> OnboardingEmptyState
    await user.click(within(explorer).getByRole("button", { name: /Limpar Banco de Questões/ }));
    const confirmDialog = await screen.findByRole("dialog", {
      name: "Confirmar limpeza do banco de questões",
    });
    await user.click(within(confirmDialog).getByRole("button", { name: "Sim, limpar banco" }));

    expect(await services.questions.list()).toHaveLength(0);
    await user.click(screen.getByRole("tab", { name: /Simulado/ }));
    expect(
      await screen.findByRole("region", { name: "Onboarding de Primeiro Uso" })
    ).toBeInTheDocument();
  });
});
