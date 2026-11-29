// SPDX-License-Identifier: AGPL-3.0-only

import type {
  DistractorErrorEntry,
  ExamAttemptRecord,
  IExamAttemptRepository,
  TopicBreakdown,
} from "@/domain";

export interface AttemptSummary {
  readonly id: string;
  readonly editalId?: string;
  readonly editalTitle: string;
  readonly board: string;
  readonly finishedAt: string;
  readonly durationSeconds: number;
  readonly totalQuestions: number;
  readonly correctCount: number;
  readonly accuracyPercentage: number;
  readonly record: ExamAttemptRecord;
}

export interface PerformanceAnalytics {
  readonly totalExams: number;
  readonly totalQuestions: number;
  readonly totalCorrect: number;
  readonly averageAccuracy: number;
  readonly averageSecondsPerQuestion: number;
  /** Ordered ascending by accuracyPercentage (weakest topics first). */
  readonly topicPerformance: readonly TopicBreakdown[];
  readonly attemptHistory: readonly AttemptSummary[];
  /** Ordered descending by count. */
  readonly cognitiveTrapRanking: readonly DistractorErrorEntry[];
}

export class GetPerformanceAnalyticsUseCase {
  constructor(private readonly attempts: IExamAttemptRepository) {}

  async execute(editalId?: string): Promise<PerformanceAnalytics> {
    const records = await this.attempts.list(editalId);
    const totalExams = records.length;
    const totalQuestions = records.reduce((s, r) => s + r.totalQuestions, 0);
    const totalCorrect = records.reduce((s, r) => s + r.correctCount, 0);
    const totalDuration = records.reduce((s, r) => s + r.durationSeconds, 0);

    const averageAccuracy =
      totalQuestions === 0 ? 0 : Math.round((totalCorrect / totalQuestions) * 100);
    const averageSecondsPerQuestion =
      totalQuestions === 0 ? 0 : Math.round(totalDuration / totalQuestions);

    const topicMap = new Map<string, { title: string; total: number; correct: number }>();
    const trapMap = new Map<string, number>();

    for (const r of records) {
      for (const t of r.breakdownByTopic) {
        const cur = topicMap.get(t.topicId) ?? { title: t.topicTitle, total: 0, correct: 0 };
        topicMap.set(t.topicId, {
          title: t.topicTitle || cur.title,
          total: cur.total + t.total,
          correct: cur.correct + t.correct,
        });
      }
      for (const e of r.distractorErrors) {
        trapMap.set(e.cognitiveError, (trapMap.get(e.cognitiveError) ?? 0) + e.count);
      }
    }

    const topicPerformance: TopicBreakdown[] = [...topicMap.entries()]
      .map(([topicId, t]) => ({
        topicId,
        topicTitle: t.title,
        total: t.total,
        correct: t.correct,
        accuracyPercentage: t.total === 0 ? 0 : Math.round((t.correct / t.total) * 100),
      }))
      .sort((a, b) => a.accuracyPercentage - b.accuracyPercentage || b.total - a.total);

    const cognitiveTrapRanking: DistractorErrorEntry[] = [...trapMap.entries()]
      .map(([cognitiveError, count]) => ({ cognitiveError, count }))
      .sort((a, b) => b.count - a.count);

    const attemptHistory: AttemptSummary[] = [...records]
      .sort((a, b) => b.finishedAt.localeCompare(a.finishedAt))
      .map((r) => ({
        id: r.id,
        editalId: r.editalId,
        editalTitle: r.editalTitle ?? "Estudo Livre",
        board: r.board ?? "Misto",
        finishedAt: r.finishedAt,
        durationSeconds: r.durationSeconds,
        totalQuestions: r.totalQuestions,
        correctCount: r.correctCount,
        accuracyPercentage: r.accuracyPercentage,
        record: r,
      }));

    return {
      totalExams,
      totalQuestions,
      totalCorrect,
      averageAccuracy,
      averageSecondsPerQuestion,
      topicPerformance,
      attemptHistory,
      cognitiveTrapRanking,
    };
  }
}
