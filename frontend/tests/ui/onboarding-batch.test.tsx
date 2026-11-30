// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { QuestionBody } from "@/presentation/components/shared/QuestionBody";
import { seedQuestions } from "../fixtures/seed";

describe("UI flow: Empty State Onboarding & Batch Multi-PDF Upload", () => {
  it("shows Onboarding Empty State when DB is empty and allows 1-click TCE-GO TI template loading", async () => {
    const user = userEvent.setup();
    render(<NotebookApp services={createServices({ latencyMs: 0, useHttp: false })} />);

    const onboarding = await screen.findByRole("region", { name: "Onboarding de Primeiro Uso" });
    expect(onboarding).toBeInTheDocument();
    expect(within(onboarding).getByText(/Importar Provas e Gabaritos em Lote/)).toBeInTheDocument();

    // Open Cadastrar Edital and load 1-click TCE-GO TI template
    await user.click(within(onboarding).getByRole("button", { name: /Cadastrar Edital/ }));
    const dialog = await screen.findByRole("dialog", { name: /Gerenciar Editais/ });
    await user.click(within(dialog).getByRole("button", { name: /Carregar Template TCE-GO TI/ }));
    expect(within(dialog).getByLabelText("Título do Edital")).toHaveValue("TCE GO - TI");
    expect(within(dialog).getByLabelText("Prévia da árvore extraída")).toHaveTextContent("11 bloco(s)");

    await user.click(within(dialog).getByRole("button", { name: "Salvar Edital" }));
    expect(await within(dialog).findByText("TCE GO - TI")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Fechar gestão de editais" }));

    // Once an edital exists, the lobby replaces the onboarding empty state
    expect(await screen.findByRole("region", { name: "Configurador de Simulado" })).toBeInTheDocument();
  });

  it("shows discreet Backend Offline banner when backend is unreachable and supports multi-PDF batch upload", async () => {
    const user = userEvent.setup();
    const services = createServices({
      latencyMs: 0,
      useHttp: false,
    });
    // Simulate offline flag
    const offlineServices = { ...services, isBackendOffline: () => true };
    render(<NotebookApp services={offlineServices} />);

    expect(await screen.findByRole("status", { name: "Status do Backend" })).toHaveTextContent(
      /Backend Offline \(localhost:8000\)/
    );

    const files = [
      new File(["%PDF-1.4"], "prova-fgv-2025.pdf", { type: "application/pdf" }),
      new File(["%PDF-1.4"], "gabarito-fgv-2025.pdf", { type: "application/pdf" }),
    ];
    await user.upload(screen.getByLabelText(/Enviar PDFs/), files);

    const list = await screen.findByRole("list", { name: "Fontes importadas" });
    expect(within(list).getByText("prova-fgv-2025.pdf")).toBeInTheDocument();
    expect(within(list).getByText("gabarito-fgv-2025.pdf")).toBeInTheDocument();
    expect(within(list).getAllByText(/Pareado com Gabarito/)).toHaveLength(2);
  });

  it("opens and closes click-to-zoom lightbox for question images", async () => {
    const user = userEvent.setup();
    const base = seedQuestions()[0]!;
    const qWithImg = base.with({
      images: [{ src: "/assets/diagrama.png", alt: "Diagrama UML de Classes" }],
    });
    render(<QuestionBody question={qWithImg} />);

    await user.click(screen.getByRole("button", { name: "Ampliar Diagrama UML de Classes" }));
    const dialog = await screen.findByRole("dialog", { name: "Visualizar imagem ampliada" });
    expect(within(dialog).getByAltText("Diagrama UML de Classes")).toHaveAttribute(
      "src",
      "/assets/diagrama.png"
    );
    await user.click(within(dialog).getByRole("button", { name: "Fechar imagem ampliada" }));
    expect(screen.queryByRole("dialog", { name: "Visualizar imagem ampliada" })).not.toBeInTheDocument();
  });
});
