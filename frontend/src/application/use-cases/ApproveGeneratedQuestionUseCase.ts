// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamQuestion, IQuestionRepository } from "@/domain";
import type { AuditQuestionQualityUseCase } from "./AuditQuestionQualityUseCase";

/** Moves an audited generated question into the available question bank. */
export class ApproveGeneratedQuestionUseCase {
  constructor(
    private readonly audit: AuditQuestionQualityUseCase,
    private readonly questions: IQuestionRepository
  ) {}

  async execute(questionId: string): Promise<ExamQuestion> {
    const question = await this.questions.findById(questionId);
    if (!question) throw new Error(`Question ${questionId} not found.`);
    if (question.origin !== "generated") throw new Error("Only generated questions need approval.");
    const audit = await this.audit.execute(questionId);
    if (!audit.approved) throw new Error("Question failed the quality audit and cannot be approved.");
    const approved = question.with({ status: "approved" });
    await this.questions.save(approved);
    return approved;
  }
}
