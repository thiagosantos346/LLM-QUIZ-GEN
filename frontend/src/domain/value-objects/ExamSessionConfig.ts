// SPDX-License-Identifier: AGPL-3.0-only

export type FeedbackMode = "immediate" | "end_of_exam";
export type SourceFilter = "all" | "real_only" | "generated_only";

export interface ExamSessionConfigInput {
  readonly questionCount: number;
  readonly feedbackMode: FeedbackMode;
  readonly sourceFilter?: SourceFilter;
  readonly selectedTopicIds?: readonly string[];
  readonly rawSyllabusText?: string;
  readonly board?: string;
  readonly year?: number;
}

/** Value Object: validated configuration of a mock exam session. */
export class ExamSessionConfig {
  private constructor(
    readonly questionCount: number,
    readonly feedbackMode: FeedbackMode,
    readonly sourceFilter: SourceFilter,
    readonly selectedTopicIds: readonly string[],
    readonly rawSyllabusText: string,
    readonly board: string | undefined,
    readonly year: number | undefined
  ) {}

  static create(input: ExamSessionConfigInput): ExamSessionConfig {
    if (!Number.isInteger(input.questionCount) || input.questionCount < 1) {
      throw new Error("Question count must be a positive integer.");
    }
    if (input.feedbackMode !== "immediate" && input.feedbackMode !== "end_of_exam") {
      throw new Error("Invalid feedback mode.");
    }
    return new ExamSessionConfig(
      input.questionCount,
      input.feedbackMode,
      input.sourceFilter ?? "all",
      [...new Set(input.selectedTopicIds ?? [])],
      (input.rawSyllabusText ?? "").trim(),
      input.board?.trim() || undefined,
      input.year
    );
  }

  /** Pasted syllabus text takes precedence over manual topic selection. */
  get usesSyllabusText(): boolean {
    return this.rawSyllabusText.length > 0;
  }

  with(changes: Partial<ExamSessionConfigInput>): ExamSessionConfig {
    return ExamSessionConfig.create({
      questionCount: this.questionCount,
      feedbackMode: this.feedbackMode,
      sourceFilter: this.sourceFilter,
      selectedTopicIds: this.selectedTopicIds,
      rawSyllabusText: this.rawSyllabusText,
      board: this.board,
      year: this.year,
      ...changes,
    });
  }
}
