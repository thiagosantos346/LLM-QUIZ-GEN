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
    window.localStorage.clear();
  });

  it("groups uncovered subtopics collapsed by default under parent axis, supports expand, select-all and filter", async () => {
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

    // Parent axes visible, subtopics collapsed by default
    expect(screen.getByText("Noções de Direito Administrativo")).toBeInTheDocument();
    expect(screen.getByText("Administração Financeira e Orçamentária")).toBeInTheDocument();
    expect(screen.queryByText("Atos administrativos")).not.toBeInTheDocument();
    expect(screen.queryByText("Plano Plurianual (PPA)")).not.toBeInTheDocument();

    // Per-axis pending counter reflects total topics in axis (2/3 for Direito Administrativo)
    expect(screen.getByText("2/3 pendente(s)")).toBeInTheDocument();

    const user = userEvent.setup();

    // Expand Direito Administrativo axis to inspect subtopics
    await user.click(screen.getByRole("button", { name: /Noções de Direito Administrativo/ }));
    expect(screen.queryByText("Organização administrativa")).not.toBeInTheDocument();
    expect(screen.getByText("Atos administrativos")).toBeInTheDocument();
    expect(screen.getByText("Poderes administrativos")).toBeInTheDocument();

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

    // Collapse axis again hides its subtopic
    await user.click(screen.getByRole("button", { name: /Noções de Direito Administrativo/ }));
    expect(screen.queryByText("Atos administrativos")).not.toBeInTheDocument();
  });

  it("auto-recognizes Prova + Gabarito, creates pair, and preserves search results after upload", async () => {
    const ssePayload = [
      JSON.stringify({ event: "progress", percent: 50, stage: "Consultando MCP…" }),
      JSON.stringify({
        event: "done",
        percent: 100,
        stage: "Concluído",
        notice_id: "edital-tcego-adm",
        notice_title: "TCE GO - ADM",
        queries_executed: ["FGV Analista Controle Externo"],
        model_used: "gemma4:e2b",
        candidates: [
          {
            external_id: "pci-1",
            slug: "fgv-tce-pa-2024",
            title: "TCE-PA Analista de Controle Externo",
            organization: "TCE-PA",
            year: 2024,
            board: "FGV",
            page_url: "https://www.pciconcursos.com.br/provas/download/fgv-tce-pa-2024",
            relevance_score: 94,
            relevance_reason: "Cobre AFO e Direito Administrativo",
            target_topics: ["Atos administrativos"],
            already_in_vault: false,
          },
        ],
      }),
    ].join("\n") + "\n";

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/gaps")) {
        return { ok: true, json: async () => MOCK_GAP_REPORT } as Response;
      }
      const encoded = new TextEncoder().encode(ssePayload);
      let consumed = false;
      return {
        ok: true,
        body: {
          getReader: () => ({
            read: async () => {
              if (consumed) return { done: true, value: undefined };
              consumed = true;
              return { done: false, value: encoded };
            },
          }),
        },
      } as unknown as Response;
    });

    const base = createServices({ latencyMs: 0, useHttp: false });
    const uploadDocuments = vi.fn(async () => [
      {
        id: "doc-exam-1",
        filename: "prova_tce_pa_2024.pdf",
        sha256: "aaa",
        page_count: 24,
        detected_kind: "EXAM" as const,
        extracted_header_summary: "",
        pair_id: null,
        status: "UPLOADED" as const,
        created_at: "2026-01-01T00:00:00Z",
      },
      {
        id: "doc-key-1",
        filename: "gabarito_definitivo.pdf",
        sha256: "bbb",
        page_count: 1,
        detected_kind: "ANSWER_KEY" as const,
        extracted_header_summary: "",
        pair_id: null,
        status: "UPLOADED" as const,
        created_at: "2026-01-01T00:00:00Z",
      },
    ]);
    const createPair = vi.fn(async () => ({
      id: "pair-1",
      exam_doc_id: "doc-exam-1",
      answer_key_doc_id: "doc-key-1",
      confidence_score: 1,
      match_reason: "manual",
      is_confirmed: true,
      created_at: "2026-01-01T00:00:00Z",
    }));
    const services = {
      ...base,
      vault: {
        ...base.vault,
        uploadDocuments,
        createPair,
      },
    };
    const onImported = vi.fn();
    const onGoToPairs = vi.fn();

    render(
      <ServicesProvider services={services as unknown as ReturnType<typeof createServices>}>
        <ExamDiscoveryPanel
          notices={[MOCK_NOTICE]}
          onImported={onImported}
          onGoToPairs={onGoToPairs}
        />
      </ServicesProvider>
    );

    const user = userEvent.setup();
    await screen.findByText("Noções de Direito Administrativo");
    await user.click(screen.getByRole("button", { name: /Buscar Provas com IA/ }));

    expect(await screen.findByText("TCE-PA Analista de Controle Externo")).toBeInTheDocument();

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const examFile = new File(["pdf"], "prova_tce_pa_2024.pdf", { type: "application/pdf" });
    const keyFile = new File(["pdf"], "gabarito_definitivo.pdf", { type: "application/pdf" });
    await user.upload(fileInput, [examFile, keyFile]);

    expect(uploadDocuments).toHaveBeenCalledTimes(1);
    expect(createPair).toHaveBeenCalledWith("doc-exam-1", "doc-key-1");
    expect(onImported).toHaveBeenCalledTimes(1);

    // Clear recognition feedback & search results remain intact!
    expect(
      await screen.findByText(
        /Par reconhecido e criado em Pares Prontos: Prova \(prova_tce_pa_2024\.pdf\) ↔ Gabarito \(gabarito_definitivo\.pdf\)/
      )
    ).toBeInTheDocument();
    expect(screen.getByText("TCE-PA Analista de Controle Externo")).toBeInTheDocument();
    expect(screen.getByText("Já no Cofre")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Ver em Pares Prontos/ }));
    expect(onGoToPairs).toHaveBeenCalledTimes(1);
  });

  it("persists MCP discovery results per notice and restores them immediately when re-selecting the notice", async () => {
    const notice2 = PublicNotice.create({
      id: "edital-tcego-ti",
      title: "TCE GO - TI",
      rawText: "Engenharia de Software",
      createdAt: "2026-01-01T00:00:00Z",
      extractedNodes: [],
    });

    window.localStorage.setItem(
      "llm-quiz-gen:mcp-discovery:v1:edital-tcego-adm",
      JSON.stringify({
        result: {
          notice_id: "edital-tcego-adm",
          notice_title: "TCE GO - ADM",
          queries_executed: ["FGV TCE Controle Externo"],
          model_used: "gemma4:e2b",
          candidates: [
            {
              external_id: "pci-cached",
              slug: "cached-exam-slug",
              title: "Prova Salva em Cache TCE-GO",
              organization: "TCE-GO",
              year: 2024,
              board: "FGV",
              page_url: "https://www.pciconcursos.com.br/provas/download/cached-exam-slug",
              relevance_score: 96,
              relevance_reason: "Resultado persistido em cache",
              target_topics: ["Atos administrativos"],
              already_in_vault: false,
            },
          ],
        },
        savedAt: "2026-12-15T23:05:00.000Z",
        openedSlugs: {},
        importStatusBySlug: {},
      })
    );

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue({
      ok: true,
      json: async () => MOCK_GAP_REPORT,
    } as Response);

    const services = createServices({ latencyMs: 0, useHttp: false });
    render(
      <ServicesProvider services={services}>
        <ExamDiscoveryPanel notices={[MOCK_NOTICE, notice2]} onImported={vi.fn()} />
      </ServicesProvider>
    );

    // Restores cached search immediately without calling /search
    expect(await screen.findByText("Prova Salva em Cache TCE-GO")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Atualizar busca/ })).toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([url]) => String(url).includes("/search"))).toBe(false);

    // Switch to notice2 (no cache) -> hides cached result, switch back -> restores it
    const user = userEvent.setup();
    const select = screen.getByLabelText("Edital para busca de provas");
    await user.selectOptions(select, "edital-tcego-ti");
    expect(screen.queryByText("Prova Salva em Cache TCE-GO")).not.toBeInTheDocument();

    await user.selectOptions(select, "edital-tcego-adm");
    expect(await screen.findByText("Prova Salva em Cache TCE-GO")).toBeInTheDocument();
  });
});
