// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it, vi } from "vitest";
import {
  FakePdfExtractor,
  HttpExamQuestionRepository,
  HttpPdfExtractor,
  InMemoryExamQuestionRepository,
  type BackendQuestionDto,
} from "@/infrastructure";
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
    expect(list[0]?.images[0]?.src).toBe("http://localhost:8000/assets/exam-http_q1_fig1.png");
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
});
