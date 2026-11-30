// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { createServices, NotebookApp } from "@/presentation";
import { seedProviderProfiles, seedQuestions } from "../fixtures/seed";

describe("UI flow: Motor Local (GTX 1650 • 4 GB VRAM) & Roteamento por Papel", () => {
  it("displays VRAM meter, starts/stops local Ollama, downloads preset and routes roles independently", async () => {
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
      "Parado"
    );
    expect(within(dialog).getByRole("progressbar", { name: "VRAM utilizada" })).toHaveAttribute(
      "aria-valuemax",
      "4096"
    );

    // Start optimized local engine
    await user.click(within(dialog).getByRole("button", { name: /Iniciar Motor Local Otimizado/ }));
    expect(await within(dialog).findByTestId("local-llm-status-badge")).toHaveTextContent(
      "Rodando"
    );
    expect(within(dialog).getByText(/Na GPU agora: nomic-embed-text/)).toBeInTheDocument();

    // Pull & activate qwen3:4b preset
    await user.click(within(dialog).getByRole("button", { name: /Baixar & Ativar \(qwen3:4b\)/ }));
    expect(await within(dialog).findByRole("button", { name: "Ativar (qwen3:4b)" })).toBeInTheDocument();

    // Route Embeddings to Ollama and Generation to Groq simultaneously
    const embSelect = within(dialog).getByRole("combobox", { name: "Embeddings (RAG)" });
    const genSelect = within(dialog).getByRole("combobox", { name: "Geração de Questões" });
    await user.selectOptions(embSelect, "prof-ollama");
    await user.selectOptions(genSelect, "prof-groq");
    expect(embSelect).toHaveValue("prof-ollama");
    expect(genSelect).toHaveValue("prof-groq");

    // Stop local engine to free VRAM
    await user.click(within(dialog).getByRole("button", { name: /Parar Motor \(Liberar VRAM\)/ }));
    expect(await within(dialog).findByTestId("local-llm-status-badge")).toHaveTextContent(
      "Parado"
    );
  });
});
