// SPDX-License-Identifier: AGPL-3.0-only

export type QuestionFormat = "multiple_choice" | "true_false";

export interface QuestionAlternative {
  readonly id: string;
  readonly label: string;
  readonly text: string;
  readonly isCorrect: boolean;
}

export interface Question {
  readonly id: string;
  readonly examTarget: string;
  readonly boardName: string;
  readonly discipline: string;
  readonly topic: string;
  readonly format: QuestionFormat;
  readonly statement: string;
  readonly alternatives: readonly QuestionAlternative[];
  readonly rationale: string;
}

export interface QuestionRepositoryPort {
  save(question: Question): Promise<void>;
  findById(id: string): Promise<Question | null>;
  listAll(): Promise<readonly Question[]>;
}
