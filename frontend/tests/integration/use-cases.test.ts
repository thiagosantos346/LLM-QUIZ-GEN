// SPDX-License-Identifier: AGPL-3.0-only

import { beforeEach, describe, expect, it } from "vitest";
import {
  AuditQuestionQualityUseCase, FilterQuestionsByPyramidUseCase, GenerateStyledQuestionsUseCase,
  ImportExamPdfMockUseCase, LlmGatewayFactory, ManageProviderProfilesUseCase, QuestionQualityAuditChain,
  RunMockExamSessionUseCase,
} from "@/application";
import {
  FakePdfExtractor, FakeQuestionGeneratorGateway, InMemoryExamQuestionRepository,
  InMemoryProviderConfigRepository, InMemorySyllabusRepository,
} from "@/infrastructure";
import {
  SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedProviderProfiles, seedQuestions,
} from "../fixtures/seed";

const fast = { latencyMs: 0 };
let questions: InMemoryExamQuestionRepository;
let syllabus: InMemorySyllabusRepository;
let gateway: FakeQuestionGeneratorGateway;

beforeEach(() => {
  questions = new InMemoryExamQuestionRepository(seedQuestions(), fast);
  syllabus = new InMemorySyllabusRepository(SYLLABUS_TREE, 0);
  gateway = new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS });
});

describe("seed dataset", () => {
  it("is rich: boards, LaTeX, images, associated texts, generated items", async () => {
    const all = await questions.list();
    expect(new Set(all.map((q) => q.board))).toEqual(
      new Set(["FCC", "FGV", "CEBRASPE", "Instituto Verbena", "ENEM"])
    );
    expect(all.some((q) => q.statement.hasFormula)).toBe(true);
    expect(all.some((q) => q.images.length > 0)).toBe(true);
    expect(all.some((q) => q.associatedText?.includes("|---|"))).toBe(true);
    expect(all.filter((q) => q.origin === "generated")).toHaveLength(2);
    expect(seedProviderProfiles().map((p) => p.kind)).toEqual(["openrouter", "groq", "ollama"]);
  });

  it("filters by board, year, status", async () => {
    expect(await questions.list({ board: "fgv" })).toHaveLength(5);
    expect((await questions.list({ year: 2024, status: "approved" })).length).toBe(5);
  });
});

describe("FilterQuestionsByPyramidUseCase", () => {
  it("expands parent topics and ranks by adherence", async () => {
    const uc = new FilterQuestionsByPyramidUseCase(questions, syllabus);
    const res = await uc.execute({ selectedTopicIds: ["da"] });
    const ids = res.map((r) => r.question.id);
    expect(ids).toContain("fgv-2024-da-1");
    expect(ids).toContain("cebraspe-2023-da-1");
    expect(ids).not.toContain("fcc-2023-rl-1");
    expect(res.every((r) => r.adherence > 0)).toBe(true);
  });

  it("gives higher adherence to questions fully covered by multiple topics", async () => {
    const uc = new FilterQuestionsByPyramidUseCase(questions, syllabus);
    const res = await uc.execute({ selectedTopicIds: ["rl-prob", "rl-calc"] });
    const multi = res.find((r) => r.question.id === "fgv-2023-rl-3")!;
    expect(multi.adherence).toBe(1);
    expect(multi.matchedTopicIds).toHaveLength(2);
    expect(res[0]!.adherence).toBe(1);
  });

  it("returns everything when no topic is selected", async () => {
    const res = await new FilterQuestionsByPyramidUseCase(questions, syllabus).execute({ selectedTopicIds: [] });
    expect(res).toHaveLength((await questions.list()).length);
  });
});

describe("GenerateStyledQuestionsUseCase", () => {
  it("generates with board style, persists and respects alternative count", async () => {
    const uc = new GenerateStyledQuestionsUseCase(gateway, questions, syllabus);
    const out = await uc.execute({ board: "VERBENA", topicIds: ["pt-int"], bloomLevel: "apply", quantity: 2 });
    expect(out).toHaveLength(2);
    expect(out[0]!.alternatives.letters).toEqual(["A", "B", "C", "D"]);
    expect(await questions.findById(out[0]!.id)).not.toBeNull();
    const ce = await uc.execute({ board: "CEBRASPE", topicIds: [], bloomLevel: "remember", quantity: 1 });
    expect(ce[0]!.alternatives.letters).toEqual(["A", "B"]);
  });

  it("validates quantity", async () => {
    const uc = new GenerateStyledQuestionsUseCase(gateway, questions, syllabus);
    await expect(uc.execute({ board: "FCC", topicIds: [], bloomLevel: "apply", quantity: 0 })).rejects.toThrow();
  });
});

describe("AuditQuestionQualityUseCase", () => {
  const build = () =>
    new AuditQuestionQualityUseCase(QuestionQualityAuditChain.default(gateway), questions, gateway);

  it("approves the clean seeded item with justifications", async () => {
    const audit = await build().execute("gen-seed-1");
    expect(audit.approved).toBe(true);
    expect(audit.distractors).toHaveLength(4);
    expect(audit.blindSolver?.passed).toBe(true);
  });

  it("rejects the flawed item and regenerates weak distractors until approved", async () => {
    const uc = build();
    const before = await uc.execute("gen-seed-2");
    expect(before.approved).toBe(false);
    expect(before.lengthBiasDetected).toBe(true);
    expect(before.blindSolver?.passed).toBe(false);
    expect(before.weakDistractors().length).toBeGreaterThan(0);

    const { audit, question } = await uc.regenerateWeakDistractors("gen-seed-2");
    expect(audit.approved).toBe(true);
    expect(audit.lengthBiasDetected).toBe(false);
    expect(question.answer).toBe("B");
    expect((await questions.findById("gen-seed-2"))!.alternatives.get("A").text.raw).toContain("reformulada");
  });

  it("fails for unknown question", async () => {
    await expect(build().execute("nope")).rejects.toThrow(/not found/);
  });
});

describe("ImportExamPdfMockUseCase", () => {
  it("reports progress and persists extracted questions", async () => {
    const uc = new ImportExamPdfMockUseCase(new FakePdfExtractor(0), questions);
    const progress: number[] = [];
    const out = await uc.execute("prova-fcc-2024.pdf", (p) => progress.push(p.percent));
    expect(progress.at(-1)).toBe(100);
    expect(progress).toEqual([...progress].sort((a, b) => a - b));
    expect(await questions.findById(out[0]!.id)).not.toBeNull();
    await expect(uc.execute("notes.txt")).rejects.toThrow(/PDF/);
  });
});

describe("ManageProviderProfilesUseCase", () => {
  const build = () => new ManageProviderProfilesUseCase(new InMemoryProviderConfigRepository(seedProviderProfiles(), fast));

  it("adds a custom endpoint, switches and removes active profile", async () => {
    const uc = build();
    const p = await uc.add({ name: "Meu endpoint", kind: "custom", baseUrl: "https://llm.example.com/v1/", apiKey: "sk-1", modelId: "m", role: "generator" });
    expect(p.baseUrl).toBe("https://llm.example.com/v1");
    await uc.setActive(p.id);
    expect((await uc.getActive())?.id).toBe(p.id);
    await uc.remove(p.id);
    expect((await uc.getActive())?.id).toBe("prof-openrouter");
    await expect(uc.setActive("x")).rejects.toThrow();
  });

  it("rejects invalid input", async () => {
    await expect(build().add({ name: "x", kind: "custom", baseUrl: "nope", apiKey: "", modelId: "m", role: "generator" })).rejects.toThrow(/baseUrl/);
  });
});

describe("LlmGatewayFactory", () => {
  it("creates gateways per provider kind and errors for unregistered ones", () => {
    const profile = seedProviderProfiles()[0]!;
    expect(new LlmGatewayFactory(() => gateway).create(profile)).toBe(gateway);
    expect(() => new LlmGatewayFactory().create(profile)).toThrow(/No gateway/);
    expect(new LlmGatewayFactory().register("openrouter", () => gateway).create(profile)).toBe(gateway);
  });
});

describe("RunMockExamSessionUseCase", () => {
  it("runs a timed session with strike-through and cognitive diagnosis", async () => {
    let now = 0;
    const uc = new RunMockExamSessionUseCase(questions, gateway, () => now);
    const s = await uc.start({ questionIds: ["fcc-2023-rl-1", "fgv-2023-rl-3"], durationSeconds: 60 });

    s.toggleStrike("fcc-2023-rl-1", "A");
    expect(s.struckOf("fcc-2023-rl-1")).toEqual(["A"]);
    s.answer("fcc-2023-rl-1", "C");
    s.answer("fgv-2023-rl-3", "A");
    now = 30_000;
    expect(s.remainingSeconds()).toBe(30);

    const result = s.finish();
    expect(result.score).toBe(1);
    const wrong = result.items.find((i) => i.questionId === "fgv-2023-rl-3")!;
    expect(wrong.diagnosis?.cognitiveError).toBe("Produto simples");
    expect(() => s.answer("fcc-2023-rl-1", "B")).toThrow(/closed/);
  });

  it("closes the session when time expires and striking clears the answer", async () => {
    let now = 0;
    const s = await new RunMockExamSessionUseCase(questions, gateway, () => now)
      .start({ questionIds: ["fcc-2023-rl-1"], durationSeconds: 10 });
    s.answer("fcc-2023-rl-1", "B");
    s.toggleStrike("fcc-2023-rl-1", "B");
    expect(s.answerOf("fcc-2023-rl-1")).toBeNull();
    now = 11_000;
    expect(s.isExpired).toBe(true);
    expect(() => s.answer("fcc-2023-rl-1", "C")).toThrow();
  });

  it("validates input", async () => {
    const uc = new RunMockExamSessionUseCase(questions, gateway);
    await expect(uc.start({ questionIds: [], durationSeconds: 10 })).rejects.toThrow();
    await expect(uc.start({ questionIds: ["zzz"], durationSeconds: 10 })).rejects.toThrow(/not found/);
  });
});
