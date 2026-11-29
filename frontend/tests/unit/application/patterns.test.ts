// SPDX-License-Identifier: AGPL-3.0-only

import { describe, expect, it } from "vitest";
import {
  BlindSolverValidator, CaricatureDistractorValidator, CebraspeStyleStrategy, ExamBoardStyleRegistry,
  LengthBiasValidator, QuestionQualityAuditChain,
} from "@/application";
import { AlternativeSet, ExamQuestion, type AlternativeLetter } from "@/domain";

const make = (texts: string[], answer: AlternativeLetter) =>
  ExamQuestion.create({
    id: "q", board: "FCC", year: 2024, organ: "O", role: "R", discipline: "D", topicIds: [],
    statement: "Enunciado", status: "generated", answer,
    alternatives: AlternativeSet.create(texts.map((text, i) => ({ letter: "ABCDE"[i] as AlternativeLetter, text }))),
  });

describe("Strategy: board styles", () => {
  const registry = new ExamBoardStyleRegistry();
  it("provides five boards with proper alternative counts", () => {
    expect(registry.all().map((s) => s.boardId)).toEqual(["FCC", "FGV", "CEBRASPE", "VERBENA", "ENEM"]);
    expect(registry.get("CEBRASPE").alternativeCount).toBe(2);
    expect(registry.get("VERBENA").alternativeCount).toBe(4);
    expect(registry.get("FGV").alternativeCount).toBe(5);
  });
  it("builds prompt and request", () => {
    const s = new CebraspeStyleStrategy();
    const req = s.toRequest({ topicTitles: ["Atos"], bloomLevel: "apply", quantity: 3, topicIds: ["t"] });
    expect(req.board).toBe("CEBRASPE");
    expect(req.systemPrompt).toContain("aplicar");
    expect(req.systemPrompt).toContain("Certo/Errado");
    expect(req.alternativeCount).toBe(2);
  });
});

describe("Chain of Responsibility: quality audit", () => {
  const solver = (letter: AlternativeLetter | null) => ({ blindSolve: async () => letter });

  it("flags the correct answer being the longest", async () => {
    const q = make(["curta", "curta 2", "uma alternativa muito mais longa e detalhada que as demais"], "C");
    const audit = await QuestionQualityAuditChain.default(solver("C")).run(q);
    expect(audit.lengthBiasDetected).toBe(true);
    expect(audit.approved).toBe(false);
    expect(audit.findings[0]?.validator).toBe("LengthBiasValidator");
  });

  it("passes a balanced item", async () => {
    const q = make(["opção alfa", "opção beta", "opção gama", "opção delta"], "B");
    const audit = await QuestionQualityAuditChain.default(solver("B")).run(q);
    expect(audit.approved).toBe(true);
    expect(audit.blindSolver).toEqual({ passed: true, chosen: "B", expected: "B" });
  });

  it("flags caricature distractors", async () => {
    const q = make(["Depende do caso", "Nunca se aplica", "Em regra se aplica"], "A");
    const audit = await new QuestionQualityAuditChain([new CaricatureDistractorValidator()]).run(q);
    expect(audit.weakDistractors()).toEqual(["B"]);
    expect(audit.approved).toBe(true);
  });

  it("rejects when blind solver disagrees and chain order is preserved", async () => {
    const q = make(["opção alfa", "opção beta", "opção gama"], "A");
    const audit = await new QuestionQualityAuditChain([
      new LengthBiasValidator(), new BlindSolverValidator(solver("C")),
    ]).run(q);
    expect(audit.blindSolver?.passed).toBe(false);
    expect(audit.approved).toBe(false);
  });

  it("requires at least one handler", () => {
    expect(() => new QuestionQualityAuditChain([])).toThrow();
  });
});
