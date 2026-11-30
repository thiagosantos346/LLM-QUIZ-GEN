// SPDX-License-Identifier: AGPL-3.0-only

import type { IQuestionRepository } from "@/domain";

export class ClearQuestionBankUseCase {
  constructor(private readonly questions: IQuestionRepository) {}

  async execute(): Promise<void> {
    await this.questions.clearAll();
  }
}
