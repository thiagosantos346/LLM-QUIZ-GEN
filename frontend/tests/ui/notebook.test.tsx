// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { NotebookApp } from "@/presentation";
import { RichContent } from "@/presentation/components/shared/RichContent";
import { SyllabusTree } from "@/presentation/components/sources/SyllabusTree";
import { useState } from "react";
import { SYLLABUS_TREE } from "../fixtures/seed";
import { createSeededTestServices } from "../fixtures/testServices";

const app = () => render(<NotebookApp services={createSeededTestServices()} />);

describe("RichContent", () => {
  it("renders KaTeX formulas, bold text and markdown tables", () => {
    const { container } = render(
      <RichContent text={"Valor **exato** de $x^2$\n\n| A | B |\n|---|---|\n| 1 | $\\frac{1}{2}$ |"} />
    );
    expect(container.querySelectorAll(".katex").length).toBe(2);
    expect(screen.getByText("exato").tagName).toBe("STRONG");
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getAllByRole("columnheader")).toHaveLength(2);
  });

  it("falls back to plain text on unbalanced delimiters", () => {
    render(<RichContent text="custa $5" />);
    expect(screen.getByText("custa $5")).toBeInTheDocument();
  });
});

describe("SyllabusTree", () => {
  function Harness() {
    const [sel, setSel] = useState<readonly string[]>([]);
    return <SyllabusTree nodes={SYLLABUS_TREE} selected={sel} onChange={setSel} />;
  }
  it("selecting a parent checks and locks its children", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("checkbox", { name: "Direito Administrativo" }));
    expect(screen.getByRole("checkbox", { name: "Atos Administrativos" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Atos Administrativos" })).toBeDisabled();
  });
});

describe("NotebookApp layout", () => {
  it("renders header, three panels and opens on the Simulado lobby by default", async () => {
    app();
    expect(screen.getByRole("heading", { level: 1, name: /Concurso Base: TCE-GO/ })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Perfil LLM ativo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Configurações de Modelos/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Fontes" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Workspace" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Quality Studio" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Simulado/ })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("region", { name: "Configurador de Simulado" })).toBeInTheDocument();
    expect(screen.getAllByRole("tab")).toHaveLength(5);
  });

  it("collapses and expands side panels", async () => {
    const user = userEvent.setup();
    app();
    await user.click(screen.getByRole("button", { name: "Recolher painel Fontes" }));
    expect(screen.getByRole("button", { name: "Expandir painel Fontes" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Expandir painel Fontes" }));
    expect(screen.getByRole("button", { name: "Recolher painel Fontes" })).toBeInTheDocument();
  });

  it("resizes a panel via keyboard on the separator", async () => {
    const user = userEvent.setup();
    app();
    const sep = screen.getByRole("separator", { name: "Redimensionar painel Fontes" });
    const before = Number(sep.getAttribute("aria-valuenow"));
    sep.focus();
    await user.keyboard("{ArrowRight}");
    expect(Number(sep.getAttribute("aria-valuenow"))).toBe(before + 24);
  });
});

describe("Provider settings modal", () => {
  it("adds a custom endpoint profile with base_url and api_key", async () => {
    const user = userEvent.setup();
    app();
    await user.click(screen.getByRole("button", { name: /Configurações de Modelos/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Ollama local/)).toBeInTheDocument();

    await user.type(within(dialog).getByLabelText("Nome"), "Meu endpoint");
    await user.selectOptions(within(dialog).getByLabelText("Provedor"), "custom");
    await user.type(within(dialog).getByLabelText("Base URL"), "https://llm.example.com/v1");
    await user.type(within(dialog).getByLabelText("API Key"), "sk-secret");
    await user.type(within(dialog).getByLabelText("Model ID"), "my-model");
    await user.click(within(dialog).getByRole("button", { name: "Salvar perfil" }));

    expect(await within(dialog).findByText("https://llm.example.com/v1 · my-model")).toBeInTheDocument();
  });

  it("shows validation error for invalid base URL", async () => {
    const user = userEvent.setup();
    app();
    await user.click(screen.getByRole("button", { name: /Configurações de Modelos/ }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("Nome"), "x");
    await user.clear(within(dialog).getByLabelText("Base URL"));
    await user.type(within(dialog).getByLabelText("Base URL"), "nope");
    await user.type(within(dialog).getByLabelText("Model ID"), "m");
    await user.click(within(dialog).getByRole("button", { name: "Salvar perfil" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(/baseUrl/);
  });
});

describe("Quality Studio", () => {
  it("shows length alert, blind solver failure, regenerates weak distractors and approves to bank", async () => {
    const user = userEvent.setup();
    app();
    await user.click(screen.getByRole("tab", { name: /Explorador/ }));
    await user.click(await screen.findByRole("button", { name: "Auditar questão gen-seed-2" }));
    const studio = screen.getByRole("region", { name: "Quality Studio" });
    expect(await within(studio).findByText("Item reprovado")).toBeInTheDocument();
    expect(within(studio).getByText(/Viés de tamanho detectado/)).toBeInTheDocument();
    expect(within(studio).getByTestId("blind-solver-status")).toHaveTextContent("Reprovou");
    expect(within(studio).getAllByText(/Absolutização/, { selector: "p" })).toHaveLength(2);

    await user.click(within(studio).getByRole("button", { name: /Regenerar distratores fracos/ }));
    expect(await within(studio).findByText("Item aprovado")).toBeInTheDocument();
    expect(within(studio).getByTestId("blind-solver-status")).toHaveTextContent("Passou");

    await user.click(within(studio).getByRole("button", { name: /Aprovar para o Banco de Simulados/ }));
    expect(within(studio).queryByRole("button", { name: /Aprovar para o Banco de Simulados/ })).not.toBeInTheDocument();
  });
});
