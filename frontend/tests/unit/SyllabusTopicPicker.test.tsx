// SPDX-License-Identifier: AGPL-3.0-only

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SyllabusNode } from "@/domain";
import { SyllabusTopicPicker } from "@/presentation/components/shared/SyllabusTopicPicker";

const SAMPLE_TREE: readonly SyllabusNode[] = [
  new SyllabusNode({
    id: "axis-es",
    title: "Engenharia de Software",
    children: [
      new SyllabusNode({
        id: "sub-req",
        title: "Engenharia de Requisitos: elicitação, análise, especificação e validação de requisitos funcionais e não funcionais",
      }),
      new SyllabusNode({
        id: "sub-agil",
        title: "Métodos Ágeis: Scrum, Kanban, XP e métricas de fluxo",
      }),
    ],
  }),
  new SyllabusNode({
    id: "axis-ia",
    title: "Inteligência Artificial e Ciência de Dados",
    children: [
      new SyllabusNode({
        id: "sub-ml",
        title: "Aprendizado de Máquina supervisionado e não supervisionado (SVM, K-Means, Árvores de Decisão)",
      }),
    ],
  }),
];

describe("SyllabusTopicPicker", () => {
  it("displays full selected topic with parent badge and supports accent-insensitive search & selection", () => {
    const onChange = vi.fn();
    render(
      <SyllabusTopicPicker
        nodes={SAMPLE_TREE}
        selectedId="sub-req"
        onChange={onChange}
      />
    );

    // Full wrapped text & parent discipline badge visible without truncation
    expect(screen.getByText("Engenharia de Software")).toBeInTheDocument();
    expect(
      screen.getByText(/elicitação, análise, especificação e validação/)
    ).toBeInTheDocument();

    // Open picker
    fireEvent.click(screen.getByRole("button", { name: "Tópico do Edital" }));
    const search = screen.getByLabelText("Filtrar disciplinas e subtópicos");

    // Search without accents
    fireEvent.change(search, { target: { value: "arvores de decisao" } });
    const mlBtn = screen.getByRole("button", { name: /Aprendizado de Máquina/ });
    expect(mlBtn).toBeInTheDocument();

    // Select item
    fireEvent.click(mlBtn);
    expect(onChange).toHaveBeenCalledWith("sub-ml");
  });
});
