// SPDX-License-Identifier: AGPL-3.0-only

import {
  ExamSessionConfig,
  SyllabusNode,
  type ExamQuestion,
  type IQuestionRepository,
  type ISyllabusRepository,
  type SourceFilter,
} from "@/domain";
import { SyllabusTextMatcherService } from "../services/SyllabusTextMatcherService";

export interface MockExamPlan {
  readonly questions: readonly ExamQuestion[];
  /** Questions matching the config before applying the requested count. */
  readonly availableCount: number;
  readonly matchedTopicIds: readonly string[];
  /** Only for syllabus-text mode. */
  readonly coverage: number | null;
  readonly unmatchedItems: readonly string[];
}

export interface AvailabilityFilter {
  readonly sourceFilter?: SourceFilter;
  readonly board?: string;
  readonly year?: number;
}

/** A question is usable in an exam if it is a real one (not rejected) or a generated one approved by the audit. */
const isAvailable = (q: ExamQuestion, source: SourceFilter): boolean => {
  const usable = q.origin === "real" ? q.status !== "rejected" : q.status === "approved";
  if (!usable) return false;
  return source === "all" || (source === "real_only" ? q.origin === "real" : q.origin === "generated");
};

export class BuildMockExamUseCase {
  constructor(
    private readonly questions: IQuestionRepository,
    private readonly syllabus: ISyllabusRepository,
    private readonly matcher: SyllabusTextMatcherService = new SyllabusTextMatcherService(),
    private readonly random: () => number = Math.random
  ) {}

  private async pool(filter: AvailabilityFilter): Promise<readonly ExamQuestion[]> {
    const all = await this.questions.list({ board: filter.board, year: filter.year });
    return all.filter((q) => isAvailable(q, filter.sourceFilter ?? "all"));
  }

  /**
   * Resolves which topic ids from `tree` a question belongs to:
   * 1. Persisted LLM semantic classifications (ground truth when available — including explicit NONE/null);
   * 2. Direct `topicIds` on the question;
   * 3. Lexical fallback only when no LLM classification exists for this notice yet.
   */
  private resolveQuestionTopics(
    q: ExamQuestion,
    tree: readonly SyllabusNode[],
    useLexicalFallback: boolean,
    llmClassifications?: ReadonlyMap<string, string | null>
  ): ReadonlySet<string> {
    if (llmClassifications && llmClassifications.size > 0) {
      if (llmClassifications.has(q.id)) {
        const assigned = llmClassifications.get(q.id);
        return assigned ? new Set([assigned]) : new Set();
      }
      // Notice already has LLM classifications: do not silently pollute with unverified lexical guesses
      return new Set(q.topicIds);
    }
    const set = new Set(q.topicIds);
    if (useLexicalFallback) {
      const text = `${q.discipline}\n${q.statement.raw}`;
      for (const id of this.matcher.matchQuestion(text, tree)) {
        set.add(id);
      }
    }
    return set;
  }

  /** Number of available questions per syllabus node (parents aggregate their descendants, no double counting). */
  async topicCounts(
    filter: AvailabilityFilter = {},
    customTree?: readonly SyllabusNode[],
    llmClassifications?: ReadonlyMap<string, string | null>
  ): Promise<ReadonlyMap<string, number>> {
    const pool = await this.pool(filter);
    const tree = customTree ?? (await this.syllabus.getTree());
    const useLexical = Boolean(customTree);
    const questionTopics = pool.map((q) =>
      this.resolveQuestionTopics(q, tree, useLexical, llmClassifications)
    );

    const counts = new Map<string, number>();
    const visit = (node: SyllabusNode) => {
      const ids = new Set(node.collectIds());
      counts.set(
        node.id,
        questionTopics.filter((topics) => [...topics].some((t) => ids.has(t))).length
      );
      node.children.forEach(visit);
    };
    tree.forEach(visit);
    return counts;
  }

  async preview(
    config: ExamSessionConfig,
    customTree?: readonly SyllabusNode[],
    llmClassifications?: ReadonlyMap<string, string | null>
  ): Promise<MockExamPlan> {
    const pool = await this.pool(config);
    const tree = customTree ?? (await this.syllabus.getTree());
    const useLexical = Boolean(customTree);
    let selection: ReadonlySet<string> | null = null;
    let matched: readonly string[] = [];
    let coverage: number | null = null;
    let unmatchedItems: readonly string[] = [];

    if (config.usesSyllabusText) {
      const available = new Set(
        pool.flatMap((q) => [
          ...this.resolveQuestionTopics(q, tree, useLexical, llmClassifications),
        ])
      );
      const m = this.matcher.match(config.rawSyllabusText, tree, available);
      matched = m.matchedTopicIds;
      coverage = m.coverage;
      unmatchedItems = m.unmatchedItems;
      selection = SyllabusNode.expandSelection(tree, matched);
    } else if (config.selectedTopicIds.length > 0) {
      matched = config.selectedTopicIds;
      selection = SyllabusNode.expandSelection(tree, matched);
    }

    const candidates = selection
      ? pool.filter((q) => {
          const topics = this.resolveQuestionTopics(q, tree, useLexical, llmClassifications);
          return [...topics].some((t) => selection.has(t));
        })
      : pool;
    return {
      questions: candidates,
      availableCount: candidates.length,
      matchedTopicIds: matched,
      coverage,
      unmatchedItems,
    };
  }

  /** Builds the exam: shuffled candidates truncated to min(requested, available). */
  async execute(
    config: ExamSessionConfig,
    customTree?: readonly SyllabusNode[],
    llmClassifications?: ReadonlyMap<string, string | null>
  ): Promise<MockExamPlan> {
    const plan = await this.preview(config, customTree, llmClassifications);
    const shuffled = [...plan.questions];
    for (let i = shuffled.length - 1; i > 0; i--) {
      const j = Math.floor(this.random() * (i + 1));
      [shuffled[i], shuffled[j]] = [shuffled[j]!, shuffled[i]!];
    }
    return { ...plan, questions: shuffled.slice(0, config.questionCount) };
  }
}
