// SPDX-License-Identifier: AGPL-3.0-only

import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import {
  FilterQuestionsByPyramidUseCase, RunMockExamSessionUseCase, type ExamSession, type QuestionMatch,
} from "@/application";
import type { AlternativeLetter } from "@/domain";
import {
  FakeQuestionGeneratorGateway, InMemoryExamQuestionRepository, InMemorySyllabusRepository,
} from "@/infrastructure";
import { SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedQuestions } from "../fixtures/seed";

const feature = loadFeature("./tests/bdd/pyramid-exam.feature");
const fast = { latencyMs: 0 };

defineFeature(feature, (test) => {
  test("Selecionar um tópico pai ativa seus subtópicos", ({ given, when, then }) => {
    let uc: FilterQuestionsByPyramidUseCase;
    let result: readonly QuestionMatch[];
    given("o banco de questões mockado e o edital carregados", () => {
      uc = new FilterQuestionsByPyramidUseCase(
        new InMemoryExamQuestionRepository(seedQuestions(), fast), new InMemorySyllabusRepository(SYLLABUS_TREE, 0)
      );
    });
    when(/^seleciono o tópico "([^"]*)" na pirâmide$/, async (title: string) => {
      const node = SYLLABUS_TREE.find((n) => n.title === title)!;
      result = await uc.execute({ selectedTopicIds: [node.id] });
    });
    then("devo ver somente questões de Direito Administrativo ordenadas por aderência", () => {
      expect(result.length).toBeGreaterThan(0);
      expect(result.every((r) => r.question.discipline === "Direito Administrativo")).toBe(true);
      const adherences = result.map((r) => r.adherence);
      expect(adherences).toEqual([...adherences].sort((a, b) => b - a));
    });
  });

  test("Erro em simulado gera diagnóstico do distrator", ({ given, when, then }) => {
    let session: ExamSession;
    let result: ReturnType<ExamSession["finish"]>;
    given(/^uma sessão de simulado com a questão "([^"]*)"$/, async (id: string) => {
      session = await new RunMockExamSessionUseCase(
        new InMemoryExamQuestionRepository(seedQuestions(), fast),
        new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS })
      ).start({ questionIds: [id], durationSeconds: 60 });
    });
    when(/^marco a alternativa "([A-E])" e finalizo o simulado$/, (letter: string) => {
      session.answer(session.questions[0]!.id, letter as AlternativeLetter);
      result = session.finish();
    });
    then(/^o resultado deve apontar o erro cognitivo "([^"]*)"$/, (error: string) => {
      expect(result.items[0]!.diagnosis?.cognitiveError).toBe(error);
    });
  });
});
