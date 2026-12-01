// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { seedProviderProfiles, seedQuestions } from "../fixtures/seed";

describe("UI flow: Pipeline em 4 Fases (Cofre de PDFs + Geração Dual + Mesa de Revisão)", () => {
  it("uploads PDFs purely into Vault, auto-matches, inspects categories, and extracts selectively", async () => {
    const user = userEvent.setup();
    const services = createServices({
      latencyMs: 0,
      useHttp: false,
      seedQuestions: seedQuestions(),
      seedProfiles: seedProviderProfiles(),
    });

    render(<NotebookApp services={services} />);

    await user.click(screen.getByRole("tab", { name: /Cofre de PDFs/ }));
    expect(screen.getByText(/Cofre de PDFs \(Upload Puro/)).toBeInTheDocument();

    const fileInput = screen.getByLabelText("Enviar PDFs ao Cofre");
    await user.upload(fileInput, [
      new File(["%PDF-1.4"], "prova_fcc_tce_go.pdf", { type: "application/pdf" }),
      new File(["%PDF-1.4"], "gabarito_fcc_tce_go.pdf", { type: "application/pdf" }),
    ]);

    expect(await screen.findByText("prova_fcc_tce_go.pdf")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Auto-Parear com IA/ }));
    expect(await screen.findByText(/Prova: prova_fcc_tce_go\.pdf/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Inspecionar Categorias" }));
    expect(await screen.findByText(/Tecnologia da Informação \(Q11–Q40\)/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Extrair Selecionadas/ }));
    expect(await screen.findByText(/extraída\(s\)/)).toBeInTheDocument();
  });

  it("generates via CUSTOM_PROMPT into transparent Review Desk, edits inline, and approves", async () => {
    const user = userEvent.setup();
    const services = createServices({
      latencyMs: 0,
      useHttp: false,
      seedQuestions: seedQuestions(),
      seedProfiles: seedProviderProfiles(),
    });

    render(<NotebookApp services={services} />);

    await user.click(screen.getByRole("tab", { name: /Gerador/ }));
    await user.click(screen.getByRole("tab", { name: "Por Prompt Livre" }));

    const promptArea = screen.getByLabelText("Prompt Livre");
    await user.type(promptArea, "Questão sobre isolamento Serializable em bancos relacionais");

    await user.click(screen.getByRole("button", { name: /Gerar Questões/ }));

    expect(
      await screen.findByRole("region", { name: "Mesa de Revisão de Questões" })
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Painel Transparente de Auditoria/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Blind Solver:/).length).toBeGreaterThan(0);

    await user.click(screen.getAllByRole("button", { name: "Editar Questão" })[0]!);
    const saveBtn = screen.getByRole("button", { name: "Salvar Edição" });
    await user.click(saveBtn);

    await user.click(screen.getAllByRole("button", { name: "Aprovar para o Banco" })[0]!);
    expect(screen.getAllByText(/PENDING_REVIEW/).length).toBe(1);
  });
});
