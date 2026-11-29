// SPDX-License-Identifier: AGPL-3.0-only

import type { Question, QuestionRepositoryPort } from "@/domain";

export class RegisterQuestionUseCase {
  constructor(private readonly repository: QuestionRepositoryPort) {}

  async execute(question: Question): Promise<Question> {
    if (!question.statement.trim()) {
      throw new Error("Question statement cannot be empty.");
    }

    const correctCount = question.alternatives.filter((alt) => alt.isCorrect).length;
    if (correctCount !== 1) {
      throw new Error("Question must have exactly one correct alternative.");
    }

    await this.repository.save(question);
    return question;
  }
}
