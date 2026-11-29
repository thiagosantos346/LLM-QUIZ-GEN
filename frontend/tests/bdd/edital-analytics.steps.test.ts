// SPDX-License-Identifier: AGPL-3.0-only

import { defineFeature, loadFeature } from "jest-cucumber";
import { expect } from "vitest";
import {
  GetPerformanceAnalyticsUseCase,
  RecordExamAttemptUseCase,
  RegisterPublicNoticeUseCase,
  RunMockExamSessionUseCase,
} from "@/application";
import type { AlternativeLetter, PublicNotice } from "@/domain";
import {
  FakeQuestionGeneratorGateway,
  InMemoryExamAttemptRepository,
  InMemoryExamQuestionRepository,
  InMemoryPublicNoticeRepository,
} from "@/infrastructure";
import { SEED_JUSTIFICATIONS, seedQuestions } from "../fixtures/seed";

const feature = loadFeature("./tests/bdd/edital-analytics.feature");
const fast = { latencyMs: 0 };

defineFeature(feature, (test) => {
  test("Cadastro de edital por texto colado e atualização imediata das estatísticas após finalizar a prova", ({
    given,
    when,
    and,
    then,
  }) => {
    let noticesRepo: InMemoryPublicNoticeRepository;
    let attemptsRepo: InMemoryExamAttemptRepository;
    let questionsRepo: InMemoryExamQuestionRepository;
    let gateway: FakeQuestionGeneratorGateway;
    let notice: PublicNotice;

    given("que o repositório de editais e de estatísticas estão limpos", () => {
      noticesRepo = new InMemoryPublicNoticeRepository([], fast);
      attemptsRepo = new InMemoryExamAttemptRepository([], fast);
      questionsRepo = new InMemoryExamQuestionRepository(seedQuestions(), fast);
      gateway = new FakeQuestionGeneratorGateway({ latencyMs: 0, justifications: SEED_JUSTIFICATIONS });
    });

    when(
      /^cadastro o edital "([^"]*)" com o bloco "([^"]*)" e texto "([^"]*)"$/,
      async (title: string, block: string, body: string) => {
        notice = await new RegisterPublicNoticeUseCase(noticesRepo).execute({
          title,
          rawText: `${block}\n${body}`,
        });
      }
    );

    and(
      /^realizo um simulado vinculado a esse edital respondendo "([A-E])" na questão "([^"]*)"$/,
      async (letter: string, questionId: string) => {
        const session = await new RunMockExamSessionUseCase(questionsRepo, gateway).start({
          questionIds: [questionId],
          durationSeconds: 120,
        });
        session.answer(questionId, letter as AlternativeLetter);
        const result = session.finish();
        await new RecordExamAttemptUseCase(attemptsRepo).execute({
          session,
          result,
          editalId: notice.id,
          editalTitle: notice.title,
          elapsedSeconds: 45,
        });
      }
    );

    then(
      /^as estatísticas do edital devem registrar (\d+) simulado, (\d+)% de acerto e a armadilha "([^"]*)"$/,
      async (exams: string, accuracy: string, trap: string) => {
        const analytics = await new GetPerformanceAnalyticsUseCase(attemptsRepo).execute(notice.id);
        expect(analytics.totalExams).toBe(Number(exams));
        expect(analytics.averageAccuracy).toBe(Number(accuracy));
        expect(analytics.cognitiveTrapRanking[0]?.cognitiveError).toBe(trap);
      }
    );
  });
});
