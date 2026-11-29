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

describe("UI flow: Gestão de Editais", () => {
  it("lists seeded TCE GO - TI with 11 blocks and registers a new public notice with live preview", async () => {
    const user = setup();
    await user.click(screen.getByRole("button", { name: /Gerenciar Editais/ }));
    const dialog = await screen.findByRole("dialog", { name: /Gerenciar Editais/ });

    expect(within(dialog).getByText("TCE GO - TI")).toBeInTheDocument();
    expect(within(dialog).getByText("11 bloco(s) extraído(s)")).toBeInTheDocument();
    expect(within(within(dialog).getByRole("list", { name: "Blocos do edital" })).getAllByRole("listitem")).toHaveLength(11);

    await user.type(within(dialog).getByLabelText("Título do Edital"), "CGU - TI");
    await user.type(
      within(dialog).getByLabelText("Texto Bruto do Conteúdo Programático"),
      "Arquitetura de Dados\nData Lake; Governança; Qualidade."
    );
    expect(within(dialog).getByLabelText("Prévia da árvore extraída")).toHaveTextContent("1 bloco(s)");

    await user.click(within(dialog).getByRole("button", { name: "Salvar Edital" }));
    expect(await within(dialog).findByText("CGU - TI")).toBeInTheDocument();
  });
});

describe("UI flow: Estatísticas & Desempenho", () => {
  it("displays seeded KPIs, filters by edital, inspects an attempt and updates after finishing a linked exam", async () => {
    const user = setup();
    await user.click(screen.getByRole("tab", { name: /Estatísticas/ }));

    expect(await screen.findByTestId("kpi-total-exams")).toHaveTextContent("2");
    expect(screen.getByTestId("kpi-total-questions")).toHaveTextContent("7");
    expect(screen.getByTestId("kpi-avg-accuracy")).toHaveTextContent("57%");
    expect(screen.getByRole("region", { name: "Diagnóstico de armadilhas cognitivas" })).toHaveTextContent(
      "Confusão entre conceitos correlatos"
    );

    // Inspect an individual attempt
    const history = screen.getByRole("region", { name: "Histórico de simulados" });
    await user.click(within(history).getAllByRole("button", { name: "Inspecionar Simulado" })[0]!);
    const inspector = await screen.findByRole("dialog", { name: /Raio-X do Simulado/ });
    expect(within(inspector).getByRole("region", { name: "Desempenho por matéria na tentativa" })).toBeInTheDocument();
    await user.click(within(inspector).getByRole("button", { name: "Fechar raio-x" }));

    // Link TCE GO - TI in Lobby, run an exam and verify stats update
    await user.click(screen.getByRole("tab", { name: /Simulado/ }));
    const lobby = await screen.findByRole("region", { name: "Configurador de Simulado" });
    await user.selectOptions(within(lobby).getByLabelText("Vincular ao Edital"), "edital-tce-go-ti");
    expect(await within(lobby).findByText("Banco de Dados")).toBeInTheDocument();
    await user.click(within(lobby).getByRole("checkbox", { name: /Banco de Dados/ }));
    const qtyInput = within(lobby).getByLabelText("Quantidade");
    await user.clear(qtyInput);
    await user.type(qtyInput, "1");
    await user.click(within(lobby).getByRole("button", { name: /Iniciar Simulado \(Modo Foco\)/ }));

    await user.click(await screen.findByRole("button", { name: "Marcar alternativa A" }));
    await user.click(screen.getByRole("button", { name: "Finalizar simulado" }));
    expect(await screen.findByTestId("exam-score")).toHaveTextContent(/^[01]\/1$/);

    await user.click(screen.getByRole("tab", { name: /Estatísticas/ }));
    expect(await screen.findByTestId("kpi-total-exams")).toHaveTextContent("3");
    expect(screen.getByTestId("kpi-total-questions")).toHaveTextContent("8");
  });
});
