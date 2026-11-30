// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { seedProviderProfiles, seedQuestions } from "../fixtures/seed";

describe("UI flow: Motor Local Desacoplado (GTX 1650) & Roteamento por Papel", () => {
  it("shows HTTP connection status, Pronto na Máquina + Atualizar Modelo, extra models, and routes roles", async () => {
    const user = userEvent.setup();
    const services = createServices({
      latencyMs: 0,
      useHttp: false,
      seedQuestions: seedQuestions(),
      seedProfiles: seedProviderProfiles(),
    });

    render(<NotebookApp services={services} />);

    await user.click(screen.getByRole("button", { name: /Configurações de Modelos/ }));
    const dialog = await screen.findByRole("dialog", { name: "Configurações de Modelos" });

    await user.click(
      within(dialog).getByRole("tab", { name: "Motor Local (GTX 1650 • 4 GB VRAM)" })
    );

    expect(await within(dialog).findByTestId("local-llm-status-badge")).toHaveTextContent(
      "Conectado em 127.0.0.1:11434"
    );
    expect(within(dialog).getByRole("progressbar", { name: "VRAM utilizada" })).toHaveAttribute(
      "aria-valuemax",
      "4096"
    );

    // No process start/stop buttons exist in decoupled architecture
    expect(
      within(dialog).queryByRole("button", { name: /Iniciar Motor Local/ })
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: /Parar Motor/ })
    ).not.toBeInTheDocument();

    // Installed presets show Pronto na Máquina + Ativar no Papel + Atualizar Modelo
    expect(within(dialog).getAllByText("Pronto na Máquina")).toHaveLength(2);
    expect(within(dialog).getAllByText("Não Provisionado")).toHaveLength(2);

    // Update an installed model
    await user.click(within(dialog).getByRole("button", { name: "Atualizar Modelo (qwen3:4b)" }));
    expect(await within(dialog).findByText("100%")).toBeInTheDocument();

    // Extra detected model can be activated
    expect(within(dialog).getByText("llama3.2:3b")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Ativar llama3.2:3b no Papel" }));

    // Route Embeddings to Ollama and Generation to Groq simultaneously
    const embSelect = within(dialog).getByRole("combobox", { name: "Embeddings (RAG)" });
    const genSelect = within(dialog).getByRole("combobox", { name: "Geração de Questões" });
    await user.selectOptions(embSelect, "prof-ollama");
    await user.selectOptions(genSelect, "prof-groq");
    expect(embSelect).toHaveValue("prof-ollama");
    expect(genSelect).toHaveValue("prof-groq");
  });
});
