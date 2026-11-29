// SPDX-License-Identifier: AGPL-3.0-only

import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import {
  BuildMockExamUseCase,
  RunMockExamSessionUseCase,
  type ExamSession,
  type MockExamPlan,
  type SessionItemResult,
} from "@/application";
import { ExamSessionConfig, type AlternativeLetter, type FeedbackMode } from "@/domain";
import {
  FakeQuestionGeneratorGateway,
  InMemoryExamQuestionRepository,
  InMemorySyllabusRepository,
} from "@/infrastructure";
import { SEED_JUSTIFICATIONS, SYLLABUS_TREE, seedQuestions } from "../fixtures/seed";

const feature = loadFeature("./tests/bdd/mock-exam-builder.feature");
const fast = { latencyMs: 0 };

defineFeature(feature, (test) => {
  test("Montagem por texto colado do edital respeitando o limite disponível", ({
    given,
    when,
    then,
  }) => {
    let builder: BuildMockExamUseCase;
    let plan: MockExamPlan;
    let requestedCount: number;

    given("o banco de questões e o edital carregados no montador", () => {
      builder = new BuildMockExamUseCase(
        new InMemoryExamQuestionRepository(seedQuestions(), fast),
        new InMemorySyllabusRepository(SYLLABUS_TREE, 0)
      );
    });

    when(
      /^colo o texto de edital "([^"]*)" solicitando (\d+) questões$/,
      async (rawSyllabusText: string, qty: string) => {
        requestedCount = Number(qty);
        plan = await builder.execute(
          ExamSessionConfig.create({
            questionCount: requestedCount,
            feedbackMode: "end_of_exam",
            rawSyllabusText,
          })
        );
      }
    );

    then(
      "o plano deve selecionar os tópicos correspondentes com 100% de cobertura e limitar ao total disponível",
      () => {
        expect(plan.coverage).toBe(1);
        expect(plan.matchedTopicIds).toEqual(expect.arrayContaining(["da-atos", "rl-prob"]));
        expect(plan.questions.length).toBeLessThanOrEqual(requestedCount);
        expect(plan.questions.length).toBe(Math.min(requestedCount, plan.availableCount));
      }
    );
  });

  test("Bloqueio de gabarito no modo prova real (end_of_exam)", ({ given, when, then }) => {
    let session: ExamSession;
    let qId: string;

    given(
      /^uma sessão de simulado no modo "([^"]*)" com a questão "([^"]*)"$/,
      async (mode: string, id: string) => {
        qId = id;
        session = await new RunMockExamSessionUseCase(
          new InMemoryExamQuestionRepository(seedQuestions(), fast),
          new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS })
        ).start({ questionIds: [id], durationSeconds: 120, feedbackMode: mode as FeedbackMode });
      }
    );

    when(/^marco a alternativa "([A-E])" sem finalizar a prova$/, (letter: string) => {
      session.answer(qId, letter as AlternativeLetter);
    });

    then("o feedback da questão deve permanecer oculto até a finalização", () => {
      expect(session.getFeedback(qId)).toBeNull();
      const result = session.finish();
      expect(result.items[0]?.correct).toBe("C");
      expect(session.getFeedback(qId)?.correct).toBe("C");
    });
  });

  test("Liberação imediata no modo treino ativo (immediate)", ({ given, when, then }) => {
    let session: ExamSession;
    let qId: string;
    let feedback: SessionItemResult | null;

    given(
      /^uma sessão de simulado no modo "([^"]*)" com a questão "([^"]*)"$/,
      async (mode: string, id: string) => {
        qId = id;
        session = await new RunMockExamSessionUseCase(
          new InMemoryExamQuestionRepository(seedQuestions(), fast),
          new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS })
        ).start({ questionIds: [id], durationSeconds: 120, feedbackMode: mode as FeedbackMode });
      }
    );

    when(/^marco a alternativa "([A-E])" e confirmo a resposta$/, (letter: string) => {
      session.answer(qId, letter as AlternativeLetter);
      feedback = session.confirmAnswer(qId);
    });

    then(
      /^o sistema deve revelar imediatamente o gabarito "([A-E])" e o diagnóstico "([^"]*)"$/,
      (correct: string, errorName: string) => {
        expect(feedback).not.toBeNull();
        expect(feedback?.correct).toBe(correct);
        expect(feedback?.diagnosis?.cognitiveError).toBe(errorName);
      }
    );
  });
});
