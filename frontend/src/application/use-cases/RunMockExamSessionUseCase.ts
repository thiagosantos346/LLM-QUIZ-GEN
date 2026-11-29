// SPDX-License-Identifier: AGPL-3.0-only

import type {
  AlternativeLetter, DistractorJustification, ExamQuestion, IQuestionGeneratorGateway, IQuestionRepository,
} from "@/domain";

export interface SessionItemResult {
  readonly questionId: string;
  readonly chosen: AlternativeLetter | null;
  readonly correct: AlternativeLetter;
  readonly isCorrect: boolean;
  /** Cognitive-error diagnosis for the chosen distractor, when wrong. */
  readonly diagnosis: DistractorJustification | null;
  readonly explanation?: string;
}

export interface SessionResult {
  readonly score: number;
  readonly total: number;
  readonly items: readonly SessionItemResult[];
}

export class ExamSession {
  private readonly answers = new Map<string, AlternativeLetter>();
  private readonly strikes = new Map<string, Set<AlternativeLetter>>();
  private finished = false;
  private readonly startedAt: number;

  constructor(
    readonly questions: readonly ExamQuestion[],
    readonly durationSeconds: number,
    private readonly clock: () => number,
    private readonly justifications: ReadonlyMap<string, readonly DistractorJustification[]> = new Map()
  ) {
    this.startedAt = clock();
  }

  remainingSeconds(): number {
    const elapsed = Math.floor((this.clock() - this.startedAt) / 1000);
    return Math.max(0, this.durationSeconds - elapsed);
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
    this.strikes.get(questionId)?.delete(letter);
    this.answers.set(questionId, letter);
  }

  answerOf(questionId: string): AlternativeLetter | null {
    return this.answers.get(questionId) ?? null;
  }

  /** Strikes through (or restores) a distractor. Striking the selected answer clears the answer. */
  toggleStrike(questionId: string, letter: AlternativeLetter): void {
    this.assertOpen();
    if (!this.question(questionId).alternatives.has(letter)) throw new Error("Invalid alternative.");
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

  finish(): SessionResult {
    this.finished = true;
    const items = this.questions.map((q): SessionItemResult => {
      const chosen = this.answers.get(q.id) ?? null;
      const isCorrect = chosen === q.answer;
      const diagnosis = chosen && !isCorrect
        ? (this.justifications.get(q.id)?.find((j) => j.letter === chosen) ?? null)
        : null;
      return { questionId: q.id, chosen, correct: q.answer, isCorrect, diagnosis, explanation: q.explanation };
    });
    return { score: items.filter((i) => i.isCorrect).length, total: items.length, items };
  }
}

export interface StartSessionInput {
  readonly questionIds: readonly string[];
  readonly durationSeconds: number;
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
    return new ExamSession(loaded, input.durationSeconds, this.clock, just);
  }
}
