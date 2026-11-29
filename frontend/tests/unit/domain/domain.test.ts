// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it } from "vitest";
import {
  AlternativeSet, ExamQuestion, ExamSessionConfig, LatexContent, LlmProviderProfile, SyllabusNode,
  type AlternativeLetter,
} from "@/domain";

const alts = (texts: string[]) =>
  AlternativeSet.create(texts.map((text, i) => ({ letter: "ABCDE"[i] as AlternativeLetter, text })));

describe("AlternativeSet", () => {
  it("rejects duplicate texts, duplicate letters and empty texts", () => {
    expect(() => alts(["Igual", " igual "])).toThrow(/unique/i);
    expect(() => AlternativeSet.create([{ letter: "A", text: "x" }, { letter: "A", text: "y" }])).toThrow(/Duplicate/);
    expect(() => alts(["x", "  "])).toThrow(/empty/);
    expect(() => alts(["x"])).toThrow(/between 2 and 5/);
  });

  it("computes length metrics and deviations", () => {
    const m = alts(["aa", "aaaa", "aaaaaa"]).lengthMetrics();
    expect(m.mean).toBe(4);
    expect(m.ratio).toBe(3);
    expect(m.longestLetter).toBe("C");
    expect(m.deviations.C).toBeCloseTo(0.5);
    expect(m.deviations.A).toBeCloseTo(-0.5);
  });
});

describe("LatexContent", () => {
  it("splits text, inline and block formulas", () => {
    const c = LatexContent.create("Seja $x^2$ tal que $$\\int_0^1 x\\,dx$$ vale?");
    expect(c.segments().map((s) => s.kind)).toEqual(["text", "inline", "text", "block", "text"]);
    expect(c.hasFormula).toBe(true);
  });
  it("rejects unbalanced delimiters but allows escaped dollars and Brazilian currency R$", () => {
    expect(() => LatexContent.create("custa $5")).toThrow();
    expect(() => LatexContent.create("custa \\$5")).not.toThrow();
    const brl = LatexContent.create("Um salário de R$ 1.500,00 com reajuste de $i = 10\\%$ resulta em R$1.650,00.");
    expect(brl.hasFormula).toBe(true);
    expect(brl.segments()).toEqual([
      { kind: "text", value: "Um salário de R$ 1.500,00 com reajuste de " },
      { kind: "inline", value: "i = 10\\%" },
      { kind: "text", value: " resulta em R$1.650,00." },
    ]);
  });
});

describe("ExamSessionConfig", () => {
  it("validates count and feedbackMode and prioritizes pasted syllabus text", () => {
    expect(() => ExamSessionConfig.create({ questionCount: 0, feedbackMode: "immediate" })).toThrow(/positive integer/);
    const cfg = ExamSessionConfig.create({
      questionCount: 5,
      feedbackMode: "end_of_exam",
      selectedTopicIds: ["da-atos", "da-atos"],
      rawSyllabusText: "  Atos Administrativos  ",
    });
    expect(cfg.selectedTopicIds).toEqual(["da-atos"]);
    expect(cfg.usesSyllabusText).toBe(true);
    expect(cfg.with({ rawSyllabusText: "" }).usesSyllabusText).toBe(false);
  });
});

describe("ExamQuestion", () => {
  const base = {
    id: "q1", board: "FCC", year: 2024, organ: "TCE-GO", role: "Auditor", discipline: "Matemática",
    topicIds: ["t1"], statement: "Quanto é $1+1$?", alternatives: alts(["1", "2", "3"]),
    answer: "B" as AlternativeLetter, status: "extracted" as const,
  };
  it("requires an answer present in the alternatives", () => {
    expect(() => ExamQuestion.create({ ...base, answer: "E" })).toThrow(/Answer key/);
  });
  it("lists distractors and supports immutable updates", () => {
    const q = ExamQuestion.create(base);
    expect(q.distractorLetters).toEqual(["A", "C"]);
    expect(q.with({ status: "approved" }).status).toBe("approved");
    expect(q.status).toBe("extracted");
  });
});

describe("SyllabusNode", () => {
  const tree = new SyllabusNode({ id: "r", title: "R", children: [
    new SyllabusNode({ id: "a", title: "A", children: [new SyllabusNode({ id: "a1", title: "A1" })] }),
    new SyllabusNode({ id: "b", title: "B" }),
  ] });
  it("expands a parent selection to descendants", () => {
    expect([...SyllabusNode.expandSelection([tree], ["a"])].sort()).toEqual(["a", "a1"]);
    expect(tree.find("a1")?.isLeaf).toBe(true);
  });
});

describe("LlmProviderProfile", () => {
  const p = { id: "1", name: "OR", kind: "openrouter" as const, baseUrl: "https://openrouter.ai/api/v1/",
    apiKey: "k", modelId: "meta/x:free", role: "generator" as const };
  it("normalizes url and detects free tier", () => {
    const profile = LlmProviderProfile.create(p);
    expect(profile.baseUrl).toBe("https://openrouter.ai/api/v1");
    expect(profile.isFreeTier).toBe(true);
    expect(profile.requiresApiKey).toBe(true);
  });
  it("rejects invalid url", () => {
    expect(() => LlmProviderProfile.create({ ...p, baseUrl: "ftp://x" })).toThrow(/baseUrl/);
  });
});
