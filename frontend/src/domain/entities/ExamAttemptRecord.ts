// SPDX-License-Identifier: AGPL-3.0-only

import type { AlternativeLetter } from "../value-objects/AlternativeSet";

export interface AttemptQuestionResult {
  readonly questionId: string;
  readonly topicIds: readonly string[];
  readonly board: string;
  readonly chosen: AlternativeLetter | null;
  readonly correct: AlternativeLetter;
  readonly isCorrect: boolean;
  readonly cognitiveError?: string;
  readonly distractorRationale?: string;
}

export interface TopicBreakdown {
  readonly topicId: string;
  readonly topicTitle: string;
  readonly total: number;
  readonly correct: number;
  readonly accuracyPercentage: number;
}

export interface DistractorErrorEntry {
  readonly cognitiveError: string;
  readonly count: number;
}

export interface ExamAttemptRecordProps {
  readonly id: string;
  readonly editalId?: string;
  readonly editalTitle?: string;
  readonly board?: string;
  readonly finishedAt: string;
  readonly durationSeconds: number;
  readonly questionResults: readonly AttemptQuestionResult[];
  readonly breakdownByTopic: readonly TopicBreakdown[];
  readonly distractorErrors: readonly DistractorErrorEntry[];
}

/** Entity: persisted record of a completed mock exam attempt. */
export class ExamAttemptRecord {
  readonly id: string;
  readonly editalId?: string;
  readonly editalTitle?: string;
  readonly board?: string;
  readonly finishedAt: string;
  readonly durationSeconds: number;
  readonly questionResults: readonly AttemptQuestionResult[];
  readonly breakdownByTopic: readonly TopicBreakdown[];
  readonly distractorErrors: readonly DistractorErrorEntry[];

  private constructor(p: ExamAttemptRecordProps) {
    this.id = p.id;
    this.editalId = p.editalId;
    this.editalTitle = p.editalTitle;
    this.board = p.board;
    this.finishedAt = p.finishedAt;
    this.durationSeconds = p.durationSeconds;
    this.questionResults = p.questionResults;
    this.breakdownByTopic = p.breakdownByTopic;
    this.distractorErrors = p.distractorErrors;
  }

  static create(props: ExamAttemptRecordProps): ExamAttemptRecord {
    if (!props.id.trim()) throw new Error("Attempt id is required.");
    if (props.durationSeconds < 0) throw new Error("Duration cannot be negative.");
    return new ExamAttemptRecord(props);
  }

  get totalQuestions(): number {
    return this.questionResults.length;
  }

  get correctCount(): number {
    return this.questionResults.filter((r) => r.isCorrect).length;
  }

  get accuracyPercentage(): number {
    if (this.totalQuestions === 0) return 0;
    return Math.round((this.correctCount / this.totalQuestions) * 100);
  }
}
