// SPDX-License-Identifier: AGPL-3.0-only

import type { Question, QuestionRepositoryPort } from "@/domain";

export class InMemoryQuestionRepository implements QuestionRepositoryPort {
  private readonly store = new Map<string, Question>();

  async save(question: Question): Promise<void> {
    this.store.set(question.id, question);
  }

  async findById(id: string): Promise<Question | null> {
    return this.store.get(id) ?? null;
  }

  async listAll(): Promise<readonly Question[]> {
    return Array.from(this.store.values());
  }
}
