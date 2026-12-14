// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it, vi } from "vitest";
import {
  checkBackendHealth,
  checkBackendHealthDetailed,
  FakePdfExtractor,
  HttpBatchExtractor,
  HttpExamAttemptRepository,
  HttpExamQuestionRepository,
  HttpLocalLlmGateway,
  HttpPdfExtractor,
  HttpProviderConfigRepository,
  HttpPublicNoticeRepository,
  HttpRagCuratorGateway,
  InMemoryExamQuestionRepository,
  normalizeAssetUrl,
  type BackendQuestionDto,
} from "@/infrastructure";
import { ExamSessionConfig, PublicNotice } from "@/domain";
import { BuildMockExamUseCase } from "@/application";
import { InMemorySyllabusRepository } from "@/infrastructure";
import { mapBackendQuestion } from "@/infrastructure/http/HttpExamQuestionRepository";
import { seedQuestions } from "../fixtures/seed";

const sampleDto: BackendQuestionDto = {
  uid: "exam-http-q1",
  exam_uid: "exam-http",
  original_number: 1,
  board: "FGV",
  year: 2025,
  organ: "TCE-GO",
  role: "Auditor",
  associated_text: "Texto associado",
  statement: "Calcule $x = 2 + 2$.",
  alternatives: { A: "3", B: "4" },
  answer: "B",
  status: "valida",
  assets: [{ filename: "exam-http_q1_fig1.png", url: "/assets/exam-http_q1_fig1.png" }],
  visual_description: "Diagrama simples",
};

describe("HttpExamQuestionRepository & HttpPdfExtractor", () => {
  it("fetches and maps backend questions when FastAPI is online", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify([sampleDto]), { status: 200 }));
    const repo = new HttpExamQuestionRepository({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
      fallback: new InMemoryExamQuestionRepository([], { latencyMs: 0 }),
    });

    const list = await repo.list();
    expect(list).toHaveLength(1);
    expect(list[0]?.id).toBe("exam-http-q1");
    expect(list[0]?.images[0]?.src).toBe("/assets/exam-http_q1_fig1.png");
    expect(list[0]?.answer).toBe("B");
  });

  it("falls back gracefully to InMemoryExamQuestionRepository when backend is offline", async () => {
    const fetchMock = vi.fn(async () => {
      throw new Error("ECONNREFUSED");
    });
    const repo = new HttpExamQuestionRepository({
      fetchImpl: fetchMock as unknown as typeof fetch,
      fallback: new InMemoryExamQuestionRepository(seedQuestions(), { latencyMs: 0 }),
    });

    const list = await repo.list();
    expect(list.length).toBeGreaterThanOrEqual(10);
  });

  it("extracts PDF via FastAPI and falls back to FakePdfExtractor when offline", async () => {
    const okFetch = vi.fn(
      async () => new Response(JSON.stringify({ questions: [sampleDto] }), { status: 200 })
    );
    const extractor = new HttpPdfExtractor({
      fetchImpl: okFetch as unknown as typeof fetch,
      fallback: new FakePdfExtractor(0),
    });
    const file = new File(["%PDF-1.4"], "prova.pdf", { type: "application/pdf" });
    const progress: number[] = [];
    const out = await extractor.extractFile(file, (p) => progress.push(p.percent));
    expect(out).toHaveLength(1);
    expect(out[0]?.id).toBe("exam-http-q1");
    expect(progress.at(-1)).toBe(100);

    const offlineExtractor = new HttpPdfExtractor({
      fetchImpl: vi.fn(async () => {
        throw new Error("offline");
      }) as unknown as typeof fetch,
      fallback: new FakePdfExtractor(0),
    });
    const fallbackOut = await offlineExtractor.extractFile(file, () => undefined);
    expect(fallbackOut).toHaveLength(2);
  });

  it("normalizes asset URLs to /assets/ and polls async batch jobs until completed", async () => {
    expect(normalizeAssetUrl("http://localhost:8000/assets/fig1.png")).toBe("/assets/fig1.png");
    expect(normalizeAssetUrl("/assets/fig2.png")).toBe("/assets/fig2.png");

    let pollCount = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/extractions/batch")) {
        return new Response(JSON.stringify({ job_id: "job-42", total_files: 2 }), { status: 202 });
      }
      if (url.endsWith("/api/v1/extractions/jobs/job-42")) {
        pollCount += 1;
        if (pollCount === 1) {
          return new Response(
            JSON.stringify({
              job_id: "job-42",
              status: "running",
              total_files: 2,
              processed_files: 1,
              current_file: "prova.pdf",
              current_step: "extracting",
              progress_percent: 50,
              report: null,
              error: null,
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({
            job_id: "job-42",
            status: "completed",
            total_files: 2,
            processed_files: 2,
            current_file: "gab.pdf",
            current_step: "done",
            progress_percent: 100,
            report: {
              matched_pairs: [],
              unmatched_exams: [],
              unmatched_answer_keys: [],
              knowledge_materials: [],
              failed_files: [],
            },
            error: null,
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    const batch = new HttpBatchExtractor({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
      pollIntervalMs: 1,
    });
    const seen: number[] = [];
    const report = await batch.extractBatch(
      [new File(["%PDF"], "prova.pdf", { type: "application/pdf" })],
      (job) => seen.push(job.progress_percent)
    );
    expect(seen).toEqual([50, 100]);
    expect(report.matched_pairs).toEqual([]);
  });

  it("calls DELETE /api/v1/questions?confirm=true on clearAll()", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/questions?confirm=true") && init?.method === "DELETE") {
        return new Response(
          JSON.stringify({ deleted_questions: 5, cleared_assets: 2, rag_reset: true }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    const fallback = new InMemoryExamQuestionRepository(seedQuestions(), { latencyMs: 0 });
    const repo = new HttpExamQuestionRepository({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
      fallback,
    });
    await repo.clearAll();
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/questions?confirm=true",
      expect.objectContaining({ method: "DELETE" })
    );
    expect(await fallback.list()).toHaveLength(0);
  });

  it("distinguishes HTTP 500 route errors from Backend Offline and verifies /health retries", async () => {
    const repo = new HttpExamQuestionRepository({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: vi.fn(
        async () =>
          new Response(JSON.stringify({ detail: "Erro interno no SQLite" }), { status: 500 })
      ) as unknown as typeof fetch,
      fallback: new InMemoryExamQuestionRepository([], { latencyMs: 0 }),
    });
    await repo.list();
    expect(repo.isOffline).toBe(false);
    expect(repo.lastApiError).toContain("/api/v1/questions (HTTP 500)");
    expect(repo.lastApiError).toContain("Erro interno no SQLite");

    let calls = 0;
    const okHealth = await checkBackendHealth(
      "http://127.0.0.1:8000",
      vi.fn(async () => {
        calls += 1;
        if (calls === 1) throw new Error("transient");
        return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
      }) as unknown as typeof fetch,
      { timeoutMs: 500, retries: 2 }
    );
    expect(okHealth).toBe(true);
    expect(calls).toBe(2);

    const downHealth = await checkBackendHealth(
      "http://127.0.0.1:8000",
      vi.fn(async () => {
        throw new Error("ECONNREFUSED");
      }) as unknown as typeof fetch,
      { timeoutMs: 100, retries: 1 }
    );
    expect(downHealth).toBe(false);
  });

  it("never triggers browser Window.fetch Illegal invocation across HTTP adapters and health probe", async () => {
    const originalFetch = globalThis.fetch;
    const strictBrowserFetch = function (this: unknown, input: RequestInfo | URL): Promise<Response> {
      if (this !== globalThis) {
        throw new TypeError("Failed to execute 'fetch' on 'Window': Illegal invocation");
      }
      const url = String(input);
      if (url.endsWith("/health")) {
        return Promise.resolve(new Response(JSON.stringify({ status: "ok" }), { status: 200 }));
      }
      if (url.includes("/local-llm/status")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              online: false,
              endpoint: "http://127.0.0.1:11434",
              vram_total_mb: 4096,
              vram_used_mb: 0,
              loaded_models: [],
              installed_models: [],
              presets: [],
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }));
    } as unknown as typeof fetch;

    globalThis.fetch = strictBrowserFetch;
    try {
      const probe = await checkBackendHealthDetailed("http://127.0.0.1:8000", undefined, {
        timeoutMs: 500,
        retries: 0,
      });
      expect(probe.ok).toBe(true);
      expect(probe.error).toBeUndefined();

      const qRepo = new HttpExamQuestionRepository({ baseUrl: "http://127.0.0.1:8000" });
      await qRepo.list();
      expect(qRepo.isOffline).toBe(false);
      expect(qRepo.lastApiError).toBeNull();

      const nRepo = new HttpPublicNoticeRepository({ baseUrl: "http://127.0.0.1:8000" });
      await nRepo.list();
      expect(nRepo.isOffline).toBe(false);

      const aRepo = new HttpExamAttemptRepository({ baseUrl: "http://127.0.0.1:8000" });
      expect(await aRepo.list()).toEqual([]);

      const pRepo = new HttpProviderConfigRepository({ baseUrl: "http://127.0.0.1:8000" });
      expect(await pRepo.list()).toBeDefined();

      const localLlm = new HttpLocalLlmGateway({ baseUrl: "http://127.0.0.1:8000" });
      const status = await localLlm.getStatus();
      expect(status.endpoint).toBe("http://127.0.0.1:11434");

      const rag = new HttpRagCuratorGateway({ baseUrl: "http://127.0.0.1:8000" });
      const map = await rag.matchSyllabus([{ topic_id: "t1", title: "SQL" }]);
      expect(map).toBeInstanceOf(Map);
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("defensively hydrates legacy questions with <2 alternatives or unbalanced $ without failing", async () => {
    const legacyZeroAlts: BackendQuestionDto = {
      ...sampleDto,
      uid: "legacy-q1",
      statement: "Custo total de $ 500 sem fechar cifrão.",
      alternatives: {},
      answer: null,
    };
    const legacyOneAlt: BackendQuestionDto = {
      ...sampleDto,
      uid: "legacy-q2",
      alternatives: { A: "Única alternativa extraída" },
      answer: "A",
    };

    const repo = new HttpExamQuestionRepository({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: vi.fn(
        async () => new Response(JSON.stringify([legacyZeroAlts, legacyOneAlt]), { status: 200 })
      ) as unknown as typeof fetch,
      fallback: new InMemoryExamQuestionRepository([], { latencyMs: 0 }),
    });

    const list = await repo.list();
    expect(repo.isOffline).toBe(false);
    expect(repo.lastApiError).toBeNull();
    expect(list).toHaveLength(2);
    expect(list[0]?.alternatives.items.length).toBe(2);
    expect(list[1]?.alternatives.items.length).toBe(2);
  });

  it("does not mark HttpPublicNoticeRepository offline on HTTP 422 save errors", async () => {
    const repo = new HttpPublicNoticeRepository({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: vi.fn(
        async () => new Response(JSON.stringify({ detail: "Payload inválido" }), { status: 422 })
      ) as unknown as typeof fetch,
    });
    const notice = PublicNotice.create({
      id: "edital-1",
      title: "TCE-GO",
      rawText: "1. Engenharia de Software",
      extractedNodes: [],
      createdAt: "2026-11-30T18:00:00Z",
    });
    await repo.save(notice);
    expect(repo.isOffline).toBe(false);
    expect(repo.lastApiError).toContain("HTTP 422");
  });

  it("splits large batch uploads into size-bounded chunks and merges reports", async () => {
    let batchPosts = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/api/v1/extractions/batch")) {
        batchPosts += 1;
        return new Response(
          JSON.stringify({
            matched_pairs:
              batchPosts === 2
                ? [
                    {
                      exam_filename: "[SQLite] exam-1",
                      answer_key_filename: "gabarito.pdf",
                      exam_uid: "exam-1",
                      question_count: 10,
                      annulled_count: 0,
                      match_score: 9.0,
                    },
                  ]
                : [],
            unmatched_exams:
              batchPosts === 1
                ? [{ exam_filename: "prova.pdf", exam_uid: "exam-1", question_count: 10 }]
                : [],
            unmatched_answer_keys: [],
            knowledge_materials: [],
            failed_files: [],
          }),
          { status: 200 }
        );
      }
      return new Response("Not found", { status: 404 });
    });

    const batch = new HttpBatchExtractor({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
      maxChunkBytes: 50,
    });

    const f1 = new File([new Uint8Array(40)], "gabarito.pdf", { type: "application/pdf" });
    const f2 = new File([new Uint8Array(40)], "prova.pdf", { type: "application/pdf" });
    const report = await batch.extractBatch([f1, f2]);

    expect(batchPosts).toBe(2);
    expect(report.matched_pairs).toHaveLength(1);
    expect(report.unmatched_exams).toHaveLength(0);
  });

  it("marks pendente_gabarito questions as hasAnswerKey=false and excludes them from mock exams", async () => {
    const withoutKey = mapBackendQuestion({
      ...sampleDto,
      uid: "exam-nokey-q1",
      answer: null,
      status: "pendente_gabarito",
    });
    const withKey = mapBackendQuestion({
      ...sampleDto,
      uid: "exam-withkey-q2",
      statement: "Qual camada de Big Data transforma e analisa dados aplicando algoritmos?",
      alternatives: { A: "Ingestão", B: "Armazenamento", C: "Processamento" },
      answer: "C",
      status: "valida",
    });

    expect(withoutKey.hasAnswerKey).toBe(false);
    expect(withKey.hasAnswerKey).toBe(true);
    expect(withKey.answer).toBe("C");

    const qRepo = new InMemoryExamQuestionRepository([withoutKey, withKey], { latencyMs: 0 });
    const sRepo = new InMemorySyllabusRepository([]);
    const builder = new BuildMockExamUseCase(qRepo, sRepo);
    const plan = await builder.preview(
      ExamSessionConfig.create({
        feedbackMode: "immediate",
        sourceFilter: "real_only",
        questionCount: 10,
      })
    );
    expect(plan.questions.map((q) => q.id)).toEqual(["exam-withkey-q2"]);
  });
});
