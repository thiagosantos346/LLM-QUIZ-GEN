// SPDX-License-Identifier: AGPL-3.0-only

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublicNotice } from "@/domain";
import { createServices, ServicesProvider } from "@/presentation";
import { ExamDiscoveryPanel } from "@/presentation/components/workspace/ExamDiscoveryPanel";

const MOCK_NOTICE = PublicNotice.create({
  id: "edital-tcego-adm",
  title: "TCE GO - ADM",
  rawText: "Noções de Direito Administrativo",
  createdAt: "2026-01-01T00:00:00Z",
  extractedNodes: [],
});

const MOCK_GAP_REPORT = {
  notice_id: "edital-tcego-adm",
  notice_title: "TCE GO - ADM",
  total_topics: 5,
  gap_count: 2,
  low_count: 2,
  covered_count: 1,
  topics: [
    {
      topic_id: "da-1",
      title: "Atos administrativos",
      parent_title: "Noções de Direito Administrativo",
      question_count: 0,
      status: "GAP",
    },
    {
      topic_id: "da-2",
      title: "Poderes administrativos",
      parent_title: "Noções de Direito Administrativo",
      question_count: 2,
      status: "LOW",
    },
    {
      topic_id: "da-3",
      title: "Organização administrativa",
      parent_title: "Noções de Direito Administrativo",
      question_count: 12,
      status: "COVERED",
    },
    {
      topic_id: "afo-1",
      title: "Plano Plurianual (PPA)",
      parent_title: "Administração Financeira e Orçamentária",
      question_count: 0,
      status: "GAP",
    },
    {
      topic_id: "afo-2",
      title: "Lei de Diretrizes Orçamentárias (LDO)",
      parent_title: "Administração Financeira e Orçamentária",
      question_count: 3,
      status: "LOW",
    },
  ],
};

describe("ExamDiscoveryPanel hierarchical priority gaps", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("groups uncovered subtopics under their parent axis, supports select-all by axis, filter and collapse", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => MOCK_GAP_REPORT,
    } as Response);

    const services = createServices({ latencyMs: 0, useHttp: false });
    render(
      <ServicesProvider services={services}>
        <ExamDiscoveryPanel notices={[MOCK_NOTICE]} onImported={vi.fn()} />
      </ServicesProvider>
    );

    // Wait for hierarchical header with axis count
    expect(
      await screen.findByText(/Tópicos prioritários sem cobertura suficiente \(4 em 2 eixo\(s\)\)/)
    ).toBeInTheDocument();

    // Parent axes visible
    expect(screen.getByText("Noções de Direito Administrativo")).toBeInTheDocument();
    expect(screen.getByText("Administração Financeira e Orçamentária")).toBeInTheDocument();

    // Covered topic is omitted, uncovered subtopics are shown
    expect(screen.queryByText("Organização administrativa")).not.toBeInTheDocument();
    expect(screen.getByText("Atos administrativos")).toBeInTheDocument();
    expect(screen.getByText("Poderes administrativos")).toBeInTheDocument();
    expect(screen.getByText("Plano Plurianual (PPA)")).toBeInTheDocument();

    // Per-axis pending counter reflects total topics in axis (2/3 for Direito Administrativo)
    expect(screen.getByText("2/3 pendente(s)")).toBeInTheDocument();

    const user = userEvent.setup();

    // Selecting parent axis checkbox selects all subtopics in that axis
    const daAxisCheckbox = screen.getByRole("checkbox", {
      name: "Selecionar todos os subtópicos de Noções de Direito Administrativo",
    });
    await user.click(daAxisCheckbox);
    expect(screen.getByText("Limpar seleção (2)")).toBeInTheDocument();

    // Filter to only 0q gaps hides LOW items
    await user.click(screen.getByRole("button", { name: "Sem questões 0q (2)" }));
    expect(screen.getByText("Atos administrativos")).toBeInTheDocument();
    expect(screen.queryByText("Poderes administrativos")).not.toBeInTheDocument();

    // Collapse axis hides its subtopic
    await user.click(screen.getByRole("button", { name: /Noções de Direito Administrativo/ }));
    expect(screen.queryByText("Atos administrativos")).not.toBeInTheDocument();
  });
});
