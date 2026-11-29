// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it, vi } from "vitest";
import {
  FakeQuestionGeneratorGateway,
  HttpProviderConfigRepository,
  HttpQuestionGeneratorGateway,
  InMemoryProviderConfigRepository,
  type BackendDraftDto,
} from "@/infrastructure";
import { seedProviderProfiles } from "../fixtures/seed";

const sampleDraft: BackendDraftDto = {
  id: "draft-http-1",
  board: "FCC",
  bloom_level: "aplicar",
  topic: "LGPD",
  stem: "Sobre a LGPD, assinale a correta:",
  alternatives: { A: "Opção A", B: "Opção B" },
  correct_option: "B",
  evidence_quote: "Art. 46. Privacy by design.",
  distractor_diagnostics: [
    { letter: "A", trap_type: "inversao_excecao", explanation: "Inverte a regra." },
  ],
  audit_report: {
    approved: true,
    blind_solver_passed: true,
    blind_solver_notes: "Sem pistas.",
  },
};

describe("HttpQuestionGeneratorGateway & HttpProviderConfigRepository", () => {
  it("generates, explains distractors and blind-solves via FastAPI", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify([sampleDraft]), { status: 201 }));
    const gw = new HttpQuestionGeneratorGateway({
      fetchImpl: fetchMock as unknown as typeof fetch,
      fallback: new FakeQuestionGeneratorGateway({ latencyMs: 0 }),
    });

    const out = await gw.generate({
      board: "FCC",
      topicIds: ["lgpd"],
      bloomLevel: "apply",
      quantity: 1,
      systemPrompt: "p",
      alternativeCount: 2,
    });
    expect(out).toHaveLength(1);
    expect(out[0]?.id).toBe("draft-http-1");
    expect((await gw.explainDistractors(out[0]!))[0]?.cognitiveError).toBe("inversao_excecao");
    expect(await gw.blindSolve(out[0]!)).toBe("B");
  });

  it("falls back to FakeQuestionGeneratorGateway and InMemoryProviderConfigRepository when offline", async () => {
    const offlineFetch = vi.fn(async () => {
      throw new Error("ECONNREFUSED");
    }) as unknown as typeof fetch;

    const gw = new HttpQuestionGeneratorGateway({
      fetchImpl: offlineFetch,
      fallback: new FakeQuestionGeneratorGateway({ latencyMs: 0 }),
    });
    const out = await gw.generate({
      board: "FGV",
      topicIds: [],
      bloomLevel: "apply",
      quantity: 1,
      systemPrompt: "p",
      alternativeCount: 5,
    });
    expect(out).toHaveLength(1);

    const provRepo = new HttpProviderConfigRepository({
      fetchImpl: offlineFetch,
      fallback: new InMemoryProviderConfigRepository(seedProviderProfiles(), { latencyMs: 0 }),
    });
    expect((await provRepo.list()).length).toBe(3);
  });
});
