// SPDX-License-Identifier: AGPL-3.0-only

import {
  ExamAttemptRecord,
  type AttemptQuestionResult,
  type DistractorErrorEntry,
  type IExamAttemptRepository,
  type TopicBreakdown,
} from "@/domain";
import { formatTopicLabel } from "../services/formatTopicLabel";
import type { ExamSession, SessionResult } from "./RunMockExamSessionUseCase";

export interface RecordExamAttemptInput {
  readonly session: ExamSession;
  readonly result: SessionResult;
  readonly editalId?: string;
  readonly editalTitle?: string;
  readonly board?: string;
  readonly elapsedSeconds?: number;
  readonly topicTitles?: ReadonlyMap<string, string>;
}

export class RecordExamAttemptUseCase {
  constructor(private readonly attempts: IExamAttemptRepository) {}

  async execute(input: RecordExamAttemptInput): Promise<ExamAttemptRecord> {
    const { session, result } = input;
    const questionResults: AttemptQuestionResult[] = session.questions.map((q, idx) => {
      const item = result.items[idx]!;
      return {
        questionId: q.id,
        topicIds: q.topicIds,
        board: q.board,
        chosen: item.chosen,
        correct: item.correct,
        isCorrect: item.isCorrect,
        cognitiveError: item.diagnosis?.cognitiveError,
        distractorRationale: item.diagnosis?.rationale,
      };
    });

    const breakdownByTopic: TopicBreakdown[] = result.topicStats.map((s) => ({
      topicId: s.topicId,
      topicTitle: formatTopicLabel(s.topicId, input.topicTitles),
      total: s.total,
      correct: s.correct,
      accuracyPercentage: s.total === 0 ? 0 : Math.round((s.correct / s.total) * 100),
    }));

    const errorCounts = new Map<string, number>();
    for (const r of questionResults) {
      if (!r.isCorrect && r.cognitiveError) {
        errorCounts.set(r.cognitiveError, (errorCounts.get(r.cognitiveError) ?? 0) + 1);
      }
    }
    const distractorErrors: DistractorErrorEntry[] = [...errorCounts.entries()]
      .map(([cognitiveError, count]) => ({ cognitiveError, count }))
      .sort((a, b) => b.count - a.count);

    const boards = new Set(session.questions.map((q) => q.board));
    const resolvedBoard = input.board || (boards.size === 1 ? [...boards][0] : "Misto");

    const elapsed =
      input.elapsedSeconds ?? Math.max(1, session.durationSeconds - session.remainingSeconds());

    const record = ExamAttemptRecord.create({
      id: `att-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
      editalId: input.editalId,
      editalTitle: input.editalTitle,
      board: resolvedBoard,
      finishedAt: new Date().toISOString(),
      durationSeconds: elapsed,
      questionResults,
      breakdownByTopic,
      distractorErrors,
    });

    await this.attempts.save(record);
    return record;
  }
}
