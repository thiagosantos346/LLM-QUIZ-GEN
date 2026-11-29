// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import { NotebookApp } from "@/presentation";
import { createSeededTestServices } from "../fixtures/testServices";

const feature = loadFeature("./tests/bdd/ui-flow.feature");

defineFeature(feature, (test) => {
  test("Gerar questão no estilo de uma banca e auditar no Quality Studio", ({ given, when, then }) => {
    let user: ReturnType<typeof userEvent.setup>;
    given("que abri o estúdio de engenharia de questões", () => {
      render(<NotebookApp services={createSeededTestServices()} />);
      user = userEvent.setup();
    });
    when(/^gero (\d+) questões no estilo "([^"]*)"$/, async (qty: string, board: string) => {
      await user.click(screen.getByRole("tab", { name: /Gerador/ }));
      await user.selectOptions(screen.getByLabelText("Banca-alvo"), board);
      const input = screen.getByLabelText("Quantidade");
      await user.clear(input);
      await user.type(input, qty);
      await user.click(screen.getByRole("button", { name: "Gerar Questões" }));
      await screen.findByRole("region", { name: "Questões geradas" });
    });
    then("o Quality Studio deve exibir o veredito de auditoria e o status do Blind Solver", async () => {
      const studio = screen.getByRole("region", { name: "Quality Studio" });
      expect(await within(studio).findByText(/Item (aprovado|reprovado)/)).toBeInTheDocument();
      expect(within(studio).getByTestId("blind-solver-status")).toHaveTextContent(/Passou|Reprovou/);
    });
  });
});
