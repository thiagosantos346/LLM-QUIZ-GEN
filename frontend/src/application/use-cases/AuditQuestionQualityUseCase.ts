// SPDX-License-Identifier: AGPL-3.0-only

import type {
  AlternativeLetter, ExamQuestion, GeneratedItemAudit, IQuestionGeneratorGateway, IQuestionRepository,
} from "@/domain";
import { QuestionQualityAuditChain } from "../audit/QuestionQualityAuditChain";

export class AuditQuestionQualityUseCase {
  constructor(
    private readonly chain: QuestionQualityAuditChain,
    private readonly questions: IQuestionRepository,
    private readonly gateway: IQuestionGeneratorGateway
  ) {}

  private async load(id: string): Promise<ExamQuestion> {
    const q = await this.questions.findById(id);
    if (!q) throw new Error(`Question ${id} not found.`);
    return q;
  }

  async execute(questionId: string): Promise<GeneratedItemAudit> {
    const question = await this.load(questionId);
    const justifications = await this.gateway.explainDistractors(question);
    return this.chain.run(question, justifications);
  }

  /** Regenerates the weak distractors flagged by the audit and re-audits the item. */
  async regenerateWeakDistractors(
    questionId: string
  ): Promise<{ question: ExamQuestion; audit: GeneratedItemAudit }> {
    const before = await this.execute(questionId);
    let letters: readonly AlternativeLetter[] = before.weakDistractors();
    if (letters.length === 0 && before.lengthBiasDetected) {
      letters = (await this.load(questionId)).distractorLetters;
    }
    if (letters.length === 0) {
      return { question: await this.load(questionId), audit: before };
    }
    const updated = await this.gateway.regenerateDistractors(await this.load(questionId), letters);
    await this.questions.save(updated);
    return { question: updated, audit: await this.execute(questionId) };
  }
}
