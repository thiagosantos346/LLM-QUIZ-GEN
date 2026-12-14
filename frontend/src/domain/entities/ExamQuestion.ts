// SPDX-License-Identifier: AGPL-3.0-only

import { AlternativeSet, type AlternativeLetter } from "../value-objects/AlternativeSet";
import { LatexContent } from "../value-objects/LatexContent";

export type QuestionStatus = "extracted" | "reviewed" | "generated" | "approved" | "rejected";
export type QuestionOrigin = "real" | "generated";

export interface QuestionImage {
  readonly src: string;
  readonly alt: string;
}

export interface ExamQuestionProps {
  readonly id: string;
  readonly board: string;
  readonly year: number;
  readonly organ: string;
  readonly role: string;
  readonly discipline: string;
  readonly topicIds: readonly string[];
  readonly associatedText?: string;
  readonly statement: string;
  readonly images?: readonly QuestionImage[];
  readonly alternatives: AlternativeSet;
  readonly answer: AlternativeLetter;
  /** False when the question was imported without an official answer key (pendente_gabarito). */
  readonly hasAnswerKey?: boolean;
  readonly status: QuestionStatus;
  readonly origin?: QuestionOrigin;
  readonly explanation?: string;
}

/** Entity: board-agnostic exam question. */
export class ExamQuestion {
  readonly id: string;
  readonly board: string;
  readonly year: number;
  readonly organ: string;
  readonly role: string;
  readonly discipline: string;
  readonly topicIds: readonly string[];
  readonly associatedText?: string;
  readonly statement: LatexContent;
  readonly images: readonly QuestionImage[];
  readonly alternatives: AlternativeSet;
  readonly answer: AlternativeLetter;
  readonly hasAnswerKey: boolean;
  readonly status: QuestionStatus;
  readonly origin: QuestionOrigin;
  readonly explanation?: string;

  private constructor(p: ExamQuestionProps) {
    this.id = p.id;
    this.board = p.board;
    this.year = p.year;
    this.organ = p.organ;
    this.role = p.role;
    this.discipline = p.discipline;
    this.topicIds = p.topicIds;
    this.associatedText = p.associatedText;
    this.statement = LatexContent.create(p.statement);
    this.images = p.images ?? [];
    this.alternatives = p.alternatives;
    this.answer = p.answer;
    this.hasAnswerKey = p.hasAnswerKey ?? true;
    this.status = p.status;
    this.origin = p.origin ?? "real";
    this.explanation = p.explanation;
  }

  static create(props: ExamQuestionProps): ExamQuestion {
    if (!props.id.trim()) throw new Error("Question id is required.");
    if (!props.statement.trim()) throw new Error("Question statement cannot be empty.");
    if (!props.alternatives.has(props.answer)) {
      throw new Error("Answer key must reference an existing alternative.");
    }
    return new ExamQuestion(props);
  }

  with(changes: Partial<ExamQuestionProps>): ExamQuestion {
    return ExamQuestion.create({
      id: this.id,
      board: this.board,
      year: this.year,
      organ: this.organ,
      role: this.role,
      discipline: this.discipline,
      topicIds: this.topicIds,
      associatedText: this.associatedText,
      statement: this.statement.raw,
      images: this.images,
      alternatives: this.alternatives,
      answer: this.answer,
      hasAnswerKey: this.hasAnswerKey,
      status: this.status,
      origin: this.origin,
      explanation: this.explanation,
      ...changes,
    });
  }

  get distractorLetters(): readonly AlternativeLetter[] {
    return this.alternatives.letters.filter((l) => l !== this.answer);
  }
}
