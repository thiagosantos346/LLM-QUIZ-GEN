// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamAttemptRecord } from "../entities/ExamAttemptRecord";
import type { ExamQuestion, QuestionStatus } from "../entities/ExamQuestion";
import type { PublicNotice } from "../entities/PublicNotice";
import type { SyllabusNode } from "../entities/SyllabusNode";
import type { DistractorJustification } from "../entities/GeneratedItemAudit";
import type { LlmProviderProfile } from "../entities/LlmProviderProfile";
import type { AlternativeLetter } from "../value-objects/AlternativeSet";

export interface QuestionFilter {
  readonly board?: string;
  readonly year?: number;
  readonly status?: QuestionStatus;
  readonly topicIds?: readonly string[];
}

export interface IQuestionRepository {
  save(question: ExamQuestion): Promise<void>;
  findById(id: string): Promise<ExamQuestion | null>;
  list(filter?: QuestionFilter): Promise<readonly ExamQuestion[]>;
  clearAll(): Promise<void>;
}

export interface ISyllabusRepository {
  getTree(): Promise<readonly SyllabusNode[]>;
}

export interface IProviderConfigRepository {
  list(): Promise<readonly LlmProviderProfile[]>;
  save(profile: LlmProviderProfile): Promise<void>;
  remove(id: string): Promise<void>;
  getActiveId(): Promise<string | null>;
  setActiveId(id: string): Promise<void>;
}

export interface IPublicNoticeRepository {
  list(): Promise<readonly PublicNotice[]>;
  findById(id: string): Promise<PublicNotice | null>;
  save(notice: PublicNotice): Promise<void>;
  remove(id: string): Promise<void>;
}

export interface IExamAttemptRepository {
  list(editalId?: string): Promise<readonly ExamAttemptRecord[]>;
  findById(id: string): Promise<ExamAttemptRecord | null>;
  save(attempt: ExamAttemptRecord): Promise<void>;
}

export interface GenerationRequest {
  readonly board: string;
  readonly topicIds: readonly string[];
  readonly bloomLevel: BloomLevel;
  readonly quantity: number;
  readonly systemPrompt: string;
  readonly alternativeCount: number;
}

export type BloomLevel = "remember" | "understand" | "apply" | "analyze" | "evaluate" | "create";

export interface IQuestionGeneratorGateway {
  generate(request: GenerationRequest): Promise<readonly ExamQuestion[]>;
  regenerateDistractors(
    question: ExamQuestion,
    letters: readonly AlternativeLetter[]
  ): Promise<ExamQuestion>;
  explainDistractors(question: ExamQuestion): Promise<readonly DistractorJustification[]>;
  /** Solves the question without access to the answer key. */
  blindSolve(question: ExamQuestion): Promise<AlternativeLetter | null>;
}

