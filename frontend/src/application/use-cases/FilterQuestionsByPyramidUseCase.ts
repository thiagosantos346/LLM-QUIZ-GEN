// SPDX-License-Identifier: AGPL-3.0-only

import {
  SyllabusNode, type ExamQuestion, type IQuestionRepository, type ISyllabusRepository, type QuestionStatus,
} from "@/domain";

export interface PyramidFilterInput {
  readonly selectedTopicIds: readonly string[];
  readonly board?: string;
  readonly year?: number;
  readonly status?: QuestionStatus;
}

export interface QuestionMatch {
  readonly question: ExamQuestion;
  /** Fraction (0..1) of the question topics covered by the selected pyramid nodes. */
  readonly adherence: number;
  readonly matchedTopicIds: readonly string[];
}

export class FilterQuestionsByPyramidUseCase {
  constructor(
    private readonly questions: IQuestionRepository,
    private readonly syllabus: ISyllabusRepository
  ) {}

  async execute(input: PyramidFilterInput): Promise<readonly QuestionMatch[]> {
    const { selectedTopicIds, ...filter } = input;
    const all = await this.questions.list(filter);
    if (selectedTopicIds.length === 0) {
      return all.map((question) => ({ question, adherence: 1, matchedTopicIds: question.topicIds }));
    }
    const expanded = SyllabusNode.expandSelection(await this.syllabus.getTree(), selectedTopicIds);
    return all
      .map((question) => {
        const matched = question.topicIds.filter((t) => expanded.has(t));
        return {
          question,
          matchedTopicIds: matched,
          adherence: question.topicIds.length === 0 ? 0 : matched.length / question.topicIds.length,
        };
      })
      .filter((m) => m.matchedTopicIds.length > 0)
      .sort((a, b) => b.adherence - a.adherence || b.matchedTopicIds.length - a.matchedTopicIds.length);
  }
}
