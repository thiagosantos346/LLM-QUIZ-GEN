// SPDX-License-Identifier: AGPL-3.0-only

import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import { QuestionQualityAuditChain } from "@/application";
import { AlternativeSet, ExamQuestion, GeneratedItemAudit, type AlternativeLetter } from "@/domain";

const feature = loadFeature("./tests/bdd/quality-audit.feature");

const build = (texts: string[], answer: AlternativeLetter) =>
  ExamQuestion.create({
    id: "bdd", board: "FGV", year: 2024, organ: "O", role: "R", discipline: "D", topicIds: [],
    statement: "Enunciado", status: "generated", answer,
    alternatives: AlternativeSet.create(texts.map((text, i) => ({ letter: "ABCDE"[i] as AlternativeLetter, text }))),
  });

defineFeature(feature, (test) => {
  test("Gabarito significativamente mais longo que os distratores", ({ given, when, then }) => {
    let question: ExamQuestion;
    let audit: GeneratedItemAudit;
    given(/^uma questão cujo gabarito "([A-E])" é muito mais longo que as demais alternativas$/, () => {
      question = build(["curta", "curta 2", "uma alternativa muito mais longa e detalhada que todas as demais"], "C");
    });
    when(/^executo a cadeia de auditoria com Blind Solver respondendo "([A-E])"$/, async (l: string) => {
      audit = await QuestionQualityAuditChain.default({ blindSolve: async () => l as AlternativeLetter }).run(question);
    });
    then("o viés de tamanho deve ser detectado e o item deve ser reprovado", () => {
      expect(audit.lengthBiasDetected).toBe(true);
      expect(audit.approved).toBe(false);
    });
  });

  test("Item equilibrado aprovado", ({ given, when, then }) => {
    let question: ExamQuestion;
    let audit: GeneratedItemAudit;
    given(/^uma questão com alternativas de tamanho equilibrado e gabarito "([A-E])"$/, (l: string) => {
      question = build(["opção alfa", "opção beta", "opção gama"], l as AlternativeLetter);
    });
    when(/^executo a cadeia de auditoria com Blind Solver respondendo "([A-E])"$/, async (l: string) => {
      audit = await QuestionQualityAuditChain.default({ blindSolve: async () => l as AlternativeLetter }).run(question);
    });
    then("o item deve ser aprovado sem viés de tamanho", () => {
      expect(audit.approved).toBe(true);
      expect(audit.lengthBiasDetected).toBe(false);
    });
  });
});
