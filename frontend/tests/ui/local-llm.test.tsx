// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { seedProviderProfiles, seedQuestions } from "../fixtures/seed";

describe("UI flow: Motor Local Desacoplado (GTX 1650) & Roteamento por Papel", () => {
  it("shows HTTP connection status, 2 lightweight presets without remote pull buttons, extra models, and routes roles", async () => {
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

    // No process start/stop or remote pull/update buttons exist
    expect(
      within(dialog).queryByRole("button", { name: /Iniciar Motor Local/ })
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: /Parar Motor/ })
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: /Baixar \/ Provisionar/ })
    ).not.toBeInTheDocument();
    expect(
      within(dialog).queryByRole("button", { name: /Atualizar Modelo/ })
    ).not.toBeInTheDocument();

    // Only the 2 official lightweight presets are shown (deepseek-r1:1.5b & nomic-embed-text)
    expect(within(dialog).getByText("DeepSeek R1 Distill 1.5B • Q4_K_M")).toBeInTheDocument();
    expect(within(dialog).getByText("Nomic Embed Text • RAG Local")).toBeInTheDocument();
    expect(within(dialog).getAllByText("Pronto na Máquina")).toHaveLength(2);

    // Activate deepseek-r1:1.5b in its role
    await user.click(
      within(dialog).getByRole("button", { name: "Ativar no Papel (deepseek-r1:1.5b)" })
    );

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
