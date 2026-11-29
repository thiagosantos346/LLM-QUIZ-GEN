// SPDX-License-Identifier: AGPL-3.0-only

import type {
  BloomLevel, ExamQuestion, IQuestionGeneratorGateway, IQuestionRepository, ISyllabusRepository, SyllabusNode,
} from "@/domain";
import { ExamBoardStyleRegistry, type BoardId } from "../strategies/ExamBoardStyleStrategy";

export interface GenerateInput {
  readonly board: BoardId;
  readonly topicIds: readonly string[];
  readonly bloomLevel: BloomLevel;
  readonly quantity: number;
}

const titlesOf = (roots: readonly SyllabusNode[], ids: readonly string[]): string[] =>
  ids.flatMap((id) => {
    for (const r of roots) {
      const n = r.find(id);
      if (n) return [n.title];
    }
    return [];
  });

export class GenerateStyledQuestionsUseCase {
  constructor(
    private readonly gateway: IQuestionGeneratorGateway,
    private readonly questions: IQuestionRepository,
    private readonly syllabus: ISyllabusRepository,
    private readonly styles: ExamBoardStyleRegistry = new ExamBoardStyleRegistry()
  ) {}

  async execute(input: GenerateInput): Promise<readonly ExamQuestion[]> {
    if (!Number.isInteger(input.quantity) || input.quantity < 1 || input.quantity > 20) {
      throw new Error("Quantity must be an integer between 1 and 20.");
    }
    const strategy = this.styles.get(input.board);
    const topicTitles = titlesOf(await this.syllabus.getTree(), input.topicIds);
    const request = strategy.toRequest({ ...input, topicTitles });
    const generated = await this.gateway.generate(request);
    for (const q of generated) await this.questions.save(q);
    return generated;
  }
}
