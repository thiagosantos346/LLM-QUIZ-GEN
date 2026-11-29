// SPDX-License-Identifier: AGPL-3.0-only

import type {
  AlternativeLetter,
  DistractorJustification,
  ExamQuestion,
  FeedbackMode,
  IQuestionGeneratorGateway,
  IQuestionRepository,
} from "@/domain";
import { feedbackStrategyFor, type IFeedbackStrategy } from "../session/FeedbackStrategy";

export interface SessionItemResult {
  readonly questionId: string;
  readonly chosen: AlternativeLetter | null;
  readonly correct: AlternativeLetter;
  readonly isCorrect: boolean;
  /** Cognitive-error diagnosis for the chosen distractor, when wrong. */
  readonly diagnosis: DistractorJustification | null;
  readonly explanation?: string;
}

export interface TopicPerformance {
  readonly topicId: string;
  readonly total: number;
  readonly correct: number;
}

export interface SessionResult {
  readonly score: number;
  readonly total: number;
  readonly items: readonly SessionItemResult[];
  readonly topicStats: readonly TopicPerformance[];
}

export class ExamSession {
  private readonly answers = new Map<string, AlternativeLetter>();
  private readonly strikes = new Map<string, Set<AlternativeLetter>>();
  private readonly confirmed = new Set<string>();
  private finished = false;
  private readonly startedAt: number;
  private pausedAt: number | null = null;
  private pausedMs = 0;

  constructor(
    readonly questions: readonly ExamQuestion[],
    readonly durationSeconds: number,
    private readonly clock: () => number,
    private readonly justifications: ReadonlyMap<string, readonly DistractorJustification[]> = new Map(),
    private readonly feedbackStrategy: IFeedbackStrategy = feedbackStrategyFor("end_of_exam")
  ) {
    this.startedAt = clock();
  }

  get feedbackMode(): FeedbackMode {
    return this.feedbackStrategy.mode;
  }

  get requiresConfirmation(): boolean {
    return this.feedbackStrategy.requiresConfirmation;
  }

  get isPaused(): boolean {
    return this.pausedAt !== null;
  }

  get isFinished(): boolean {
    return this.finished;
  }

  pause(): void {
    if (!this.finished && this.pausedAt === null) {
      this.pausedAt = this.clock();
    }
  }

  resume(): void {
    if (!this.finished && this.pausedAt !== null) {
      this.pausedMs += Math.max(0, this.clock() - this.pausedAt);
      this.pausedAt = null;
    }
  }

  remainingSeconds(): number {
    const now = this.pausedAt ?? this.clock();
    const elapsed = Math.floor((now - this.startedAt - this.pausedMs) / 1000);
    return Math.max(0, this.durationSeconds - Math.max(0, elapsed));
  }

  get isExpired(): boolean {
    return this.remainingSeconds() === 0;
  }

  private question(id: string): ExamQuestion {
    const q = this.questions.find((x) => x.id === id);
    if (!q) throw new Error(`Question ${id} is not part of this session.`);
    return q;
  }

  private assertOpen(): void {
    if (this.finished || this.isExpired) throw new Error("Session is closed.");
  }

  answer(questionId: string, letter: AlternativeLetter): void {
    this.assertOpen();
    if (!this.question(questionId).alternatives.has(letter)) throw new Error("Invalid alternative.");
    if (this.feedbackStrategy.requiresConfirmation && this.confirmed.has(questionId)) {
      throw new Error("Question answer is already confirmed.");
    }
    this.strikes.get(questionId)?.delete(letter);
    this.answers.set(questionId, letter);
  }

  answerOf(questionId: string): AlternativeLetter | null {
    return this.answers.get(questionId) ?? null;
  }

  isConfirmed(questionId: string): boolean {
    return this.confirmed.has(questionId);
  }

  confirmAnswer(questionId: string): SessionItemResult | null {
    this.assertOpen();
    this.question(questionId);
    if (!this.answers.has(questionId)) {
      throw new Error("Select an alternative before confirming.");
    }
    this.confirmed.add(questionId);
    return this.getFeedback(questionId);
  }

  /**
   * Returns feedback only when permitted by the active FeedbackStrategy.
   * Guarantees that `end_of_exam` never leaks the answer key before `finish()`.
   */
  getFeedback(questionId: string): SessionItemResult | null {
    const q = this.question(questionId);
    const visible = this.feedbackStrategy.isFeedbackVisible({
      confirmed: this.confirmed.has(questionId),
      finished: this.finished,
    });
    if (!visible) return null;
    return this.buildItemResult(q);
  }

  /** Strikes through (or restores) a distractor. Striking the selected answer clears the answer. */
  toggleStrike(questionId: string, letter: AlternativeLetter): void {
    this.assertOpen();
    if (!this.question(questionId).alternatives.has(letter)) throw new Error("Invalid alternative.");
    if (this.feedbackStrategy.requiresConfirmation && this.confirmed.has(questionId)) {
      throw new Error("Question answer is already confirmed.");
    }
    const set = this.strikes.get(questionId) ?? new Set<AlternativeLetter>();
    if (set.has(letter)) set.delete(letter);
    else {
      set.add(letter);
      if (this.answers.get(questionId) === letter) this.answers.delete(questionId);
    }
    this.strikes.set(questionId, set);
  }

  struckOf(questionId: string): readonly AlternativeLetter[] {
    return [...(this.strikes.get(questionId) ?? [])];
  }

  private buildItemResult(q: ExamQuestion): SessionItemResult {
    const chosen = this.answers.get(q.id) ?? null;
    const isCorrect = chosen === q.answer;
    const diagnosis =
      chosen && !isCorrect
        ? (this.justifications.get(q.id)?.find((j) => j.letter === chosen) ?? null)
        : null;
    return {
      questionId: q.id,
      chosen,
      correct: q.answer,
      isCorrect,
      diagnosis,
      explanation: q.explanation,
    };
  }

  finish(): SessionResult {
    this.finished = true;
    this.pausedAt = null;
    const items = this.questions.map((q) => this.buildItemResult(q));
    const topicMap = new Map<string, { total: number; correct: number }>();
    this.questions.forEach((q, idx) => {
      const ok = items[idx]!.isCorrect;
      for (const topicId of q.topicIds) {
        const current = topicMap.get(topicId) ?? { total: 0, correct: 0 };
        topicMap.set(topicId, {
          total: current.total + 1,
          correct: current.correct + (ok ? 1 : 0),
        });
      }
    });
    const topicStats = [...topicMap.entries()].map(([topicId, s]) => ({
      topicId,
      total: s.total,
      correct: s.correct,
    }));
    return {
      score: items.filter((i) => i.isCorrect).length,
      total: items.length,
      items,
      topicStats,
    };
  }
}

export interface StartSessionInput {
  readonly questionIds: readonly string[];
  readonly durationSeconds: number;
  readonly feedbackMode?: FeedbackMode;
}

export class RunMockExamSessionUseCase {
  constructor(
    private readonly questions: IQuestionRepository,
    private readonly gateway: IQuestionGeneratorGateway,
    private readonly clock: () => number = () => Date.now()
  ) {}

  async start(input: StartSessionInput): Promise<ExamSession> {
    if (input.questionIds.length === 0) throw new Error("Select at least one question.");
    if (input.durationSeconds <= 0) throw new Error("Duration must be positive.");
    const loaded: ExamQuestion[] = [];
    for (const id of input.questionIds) {
      const q = await this.questions.findById(id);
      if (!q) throw new Error(`Question ${id} not found.`);
      loaded.push(q);
    }
    const just = new Map<string, readonly DistractorJustification[]>();
    for (const q of loaded) just.set(q.id, await this.gateway.explainDistractors(q));
    return new ExamSession(
      loaded,
      input.durationSeconds,
      this.clock,
      just,
      feedbackStrategyFor(input.feedbackMode ?? "end_of_exam")
    );
  }
}
