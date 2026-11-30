// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { NotebookApp } from "@/presentation";
import { createSeededTestServices } from "../fixtures/testServices";

const setup = () => {
  render(<NotebookApp services={createSeededTestServices()} />);
  return userEvent.setup();
};

describe("UI flow: pirâmide de conhecimento", () => {
  it("filters the explorer by the selected syllabus node and restores on clear", async () => {
    const user = setup();
    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    await screen.findByRole("article", { name: "Questão fcc-2023-rl-1" });
    await user.click(screen.getByRole("checkbox", { name: "Direito Administrativo" }));

    expect(await screen.findByRole("article", { name: "Questão cebraspe-2023-da-1" })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Questão fcc-2023-rl-1" })).not.toBeInTheDocument();
    expect(screen.getAllByText(/Aderência/).length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: /Limpar \(/ }));
    expect(await screen.findByRole("article", { name: "Questão fcc-2023-rl-1" })).toBeInTheDocument();
  });

  it("filters by board using the sources filters", async () => {
    const user = setup();
    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    await screen.findByRole("article", { name: "Questão fcc-2023-rl-1" });
    await user.selectOptions(screen.getByRole("combobox", { name: "Filtrar por banca" }), "ENEM");
    expect(await screen.findByRole("article", { name: "Questão enem-2023-fis-1" })).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: "Questão fcc-2023-rl-1" })).not.toBeInTheDocument();
    expect(screen.getByAltText(/Circuito com fonte/)).toBeInTheDocument();
  });
});

describe("UI flow: upload de PDF", () => {
  it("shows the imported source and adds the extracted questions to the bank", async () => {
    const user = setup();
    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    await screen.findByRole("article", { name: "Questão fcc-2023-rl-1" });
    const before = screen.getAllByRole("article").length;

    const file = new File(["%PDF-1.4"], "prova-fcc-2024.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText(/Enviar PDF/), file);

    const list = await screen.findByRole("list", { name: "Fontes importadas" });
    expect(within(list).getByText("prova-fcc-2024.pdf")).toBeInTheDocument();
    expect(within(list).getByText("2 q.")).toBeInTheDocument();
    expect(within(list).getByText(/Pareado com Gabarito/)).toBeInTheDocument();
    await screen.findByText(`${before + 2} questão(ões) encontrada(s)`);
  });
});

describe("UI flow: gerar e auditar sem acoplar ao simulado", () => {
  it("generates styled questions, audits the first and lists it in the bank", async () => {
    const user = setup();
    await user.click(screen.getByRole("tab", { name: /Gerador/ }));
    await user.selectOptions(screen.getByLabelText("Banca-alvo"), "VERBENA");
    expect(screen.getByText(/4 alternativas/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Gerar Questões" }));

    const generated = await screen.findByRole("region", { name: "Questões geradas" });
    expect(within(generated).getAllByRole("button", { name: /Auditar questão/ })).toHaveLength(2);

    const studio = screen.getByRole("region", { name: "Quality Studio" });
    expect(await within(studio).findByText(/Item (aprovado|reprovado)/)).toBeInTheDocument();
    expect(within(studio).getByTestId("blind-solver-status")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    expect(await screen.findByRole("article", { name: "Questão gen-verbena-1" })).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: /Incluir .* no simulado/ })).not.toBeInTheDocument();
  });
});

describe("UI flow: simulado protagonista e Modo Foco", () => {
  it("builds an exam from pasted syllabus text, enters Focus Mode, runs in end_of_exam and restores panels on finish", async () => {
    const user = setup();
    const lobby = await screen.findByRole("region", { name: "Configurador de Simulado" });
    await user.click(within(lobby).getByRole("button", { name: "Colar Texto do Edital" }));
    await user.type(within(lobby).getByRole("textbox"), "Probabilidade");
    expect(await within(lobby).findByTestId("syllabus-coverage")).toHaveTextContent("100%");
    expect(within(lobby).getByTestId("available-questions-badge")).toHaveTextContent("Disponíveis: 1");

    await user.click(within(lobby).getByRole("button", { name: /Iniciar Simulado \(Modo Foco\)/ }));

    // Focus mode hides side panels and tablist
    expect(screen.queryByRole("region", { name: "Fontes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Quality Studio" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();

    expect(await screen.findByRole("timer", { name: "Tempo restante" })).toHaveTextContent("15:00");
    await user.click(screen.getByRole("button", { name: "Riscar alternativa B" }));
    expect(screen.getByRole("button", { name: "Riscar alternativa B" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Marcar alternativa A" }));
    // In end_of_exam mode, no feedback is exposed before finishing
    expect(screen.queryByRole("status", { name: "Feedback da questão" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Finalizar simulado" }));

    // Side panels return automatically when exam finishes
    expect(screen.getByRole("region", { name: "Fontes" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Quality Studio" })).toBeInTheDocument();
    expect(await screen.findByTestId("exam-score")).toHaveTextContent("0/1");
    expect(screen.getByRole("region", { name: "Desempenho por tópico" })).toBeInTheDocument();
    const wrong = screen.getByRole("article", { name: "Gabarito comentado fgv-2023-rl-3" });
    expect(within(wrong).getByRole("note")).toHaveTextContent("Produto simples");

    await user.click(screen.getByRole("button", { name: "Novo simulado" }));
    expect(await screen.findByRole("region", { name: "Configurador de Simulado" })).toBeInTheDocument();
  });

  it("reveals immediate feedback in active training mode and allows toggling Focus Mode", async () => {
    const user = setup();
    const lobby = await screen.findByRole("region", { name: "Configurador de Simulado" });
    await user.click(within(lobby).getByRole("button", { name: "Colar Texto do Edital" }));
    await user.type(within(lobby).getByRole("textbox"), "Probabilidade");
    await user.click(within(lobby).getByRole("radio", { name: /Feedback Imediato/ }));
    await user.click(within(lobby).getByRole("button", { name: /Iniciar Simulado \(Modo Foco\)/ }));

    await user.click(await screen.findByRole("button", { name: "Marcar alternativa A" }));
    await user.click(screen.getByRole("button", { name: "Confirmar resposta" }));
    const fb = await screen.findByRole("status", { name: "Feedback da questão" });
    expect(fb).toHaveTextContent("Gabarito: C");
    expect(within(fb).getByRole("note")).toHaveTextContent("Produto simples");

    // 1-click toggle out of Focus Mode
    await user.click(screen.getByRole("button", { name: "Sair do Modo Foco" }));
    expect(screen.getByRole("region", { name: "Fontes" })).toBeInTheDocument();
  });
});

describe("UI flow: perfis LLM", () => {
  it("switches the active profile from the header selector", async () => {
    const user = setup();
    const select = await screen.findByRole("combobox", { name: "Perfil LLM ativo" });
    await screen.findByRole("option", { name: /Groq/ });
    await user.selectOptions(select, "prof-groq");
    expect(await screen.findByDisplayValue(/Groq/)).toBeInTheDocument();
  });
});
