// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { QuestionMatch } from "@/application";
import { QuestionExplorer } from "@/presentation/components/workspace/QuestionExplorer";
import { seedQuestions } from "../fixtures/seed";

function buildMatches(count: number): QuestionMatch[] {
  const base = seedQuestions()[0]!;
  return Array.from({ length: count }, (_, idx) => {
    const board = idx < 15 ? "FGV" : "FCC";
    const discipline = idx < 15 ? "Engenharia de Software" : "Banco de Dados";
    const q = base.with({
      id: `q-${idx + 1}`,
      board,
      year: 2025,
      organ: board === "FGV" ? "TCE-GO" : "TCU",
      role: "Auditor TI",
      discipline,
      statement: `Enunciado ${idx + 1} sobre ${discipline}`,
    });
    return {
      question: q,
      adherence: 0.9,
      matchedTopicIds: ["t1"],
    };
  });
}

describe("QuestionExplorer grouped & paginated modes", () => {
  it("groups large banks by exam accordion by default, switches to axis, and paginates 20/page in list mode", async () => {
    const user = userEvent.setup();
    const matches = buildMatches(25);
    render(
      <QuestionExplorer
        matches={matches}
        loading={false}
        selectedForAudit={null}
        onAudit={vi.fn()}
      />
    );

    // Default: Por Prova / Caderno -> first group expanded (15), second collapsed (10)
    const fgvToggle = screen.getByRole("button", { name: /FGV · 2025 · TCE-GO/ });
    const fccToggle = screen.getByRole("button", { name: /FCC · 2025 · TCU/ });
    expect(fgvToggle).toHaveAttribute("aria-expanded", "true");
    expect(fccToggle).toHaveAttribute("aria-expanded", "false");

    await user.click(fccToggle);
    expect(fccToggle).toHaveAttribute("aria-expanded", "true");

    // Switch to Por Eixo / Conteúdo
    await user.click(screen.getByRole("button", { name: "Por Eixo / Conteúdo" }));
    expect(screen.getByRole("button", { name: /Engenharia de Software/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Banco de Dados/ })).toBeInTheDocument();

    // Switch to Lista Paginada (20 per page -> 2 pages for 25 items)
    await user.click(screen.getByRole("button", { name: "Lista Paginada" }));
    expect(screen.getByText("Página 1 de 2")).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(20);

    await user.click(screen.getByRole("button", { name: "Próxima" }));
    expect(screen.getByText("Página 2 de 2")).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(5);

    // Search filter narrows results
    await user.type(screen.getByRole("searchbox", { name: "Buscar no banco de questões" }), "Banco de Dados");
    expect(screen.getByText("10 questão(ões) encontrada(s)")).toBeInTheDocument();
  });
});
