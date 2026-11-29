// SPDX-License-Identifier: AGPL-3.0-only

import type {
  ExamQuestion, IProviderConfigRepository, IQuestionRepository, ISyllabusRepository, LlmProviderProfile,
  QuestionFilter, SyllabusNode,
} from "@/domain";
import { delay } from "../delay";
import { SYLLABUS_TREE, seedProviderProfiles, seedQuestions } from "../fixtures/seed";

export interface InMemoryOptions {
  readonly latencyMs?: number;
}

export class InMemoryExamQuestionRepository implements IQuestionRepository {
  private readonly store = new Map<string, ExamQuestion>();
  private readonly latency: number;

  constructor(seed: readonly ExamQuestion[] = seedQuestions(), options: InMemoryOptions = {}) {
    seed.forEach((q) => this.store.set(q.id, q));
    this.latency = options.latencyMs ?? 120;
  }

  async save(question: ExamQuestion): Promise<void> {
    await delay(this.latency);
    this.store.set(question.id, question);
  }

  async findById(id: string): Promise<ExamQuestion | null> {
    await delay(this.latency);
    return this.store.get(id) ?? null;
  }

  async list(filter: QuestionFilter = {}): Promise<readonly ExamQuestion[]> {
    await delay(this.latency);
    return [...this.store.values()].filter(
      (q) =>
        (!filter.board || q.board.toLowerCase() === filter.board.toLowerCase()) &&
        (!filter.year || q.year === filter.year) &&
        (!filter.status || q.status === filter.status) &&
        (!filter.topicIds?.length || q.topicIds.some((t) => filter.topicIds!.includes(t)))
    );
  }
}

export class InMemorySyllabusRepository implements ISyllabusRepository {
  constructor(
    private readonly tree: readonly SyllabusNode[] = SYLLABUS_TREE,
    private readonly latency = 80
  ) {}

  async getTree(): Promise<readonly SyllabusNode[]> {
    await delay(this.latency);
    return this.tree;
  }
}

export class InMemoryProviderConfigRepository implements IProviderConfigRepository {
  private readonly store = new Map<string, LlmProviderProfile>();
  private activeId: string | null;
  private readonly latency: number;

  constructor(seed: readonly LlmProviderProfile[] = seedProviderProfiles(), options: InMemoryOptions = {}) {
    seed.forEach((p) => this.store.set(p.id, p));
    this.activeId = seed[0]?.id ?? null;
    this.latency = options.latencyMs ?? 60;
  }

  async list() {
    await delay(this.latency);
    return [...this.store.values()];
  }

  async save(profile: LlmProviderProfile) {
    await delay(this.latency);
    this.store.set(profile.id, profile);
  }

  async remove(id: string) {
    await delay(this.latency);
    this.store.delete(id);
    if (this.activeId === id) this.activeId = null;
  }

  async getActiveId() {
    await delay(this.latency);
    return this.activeId;
  }

  async setActiveId(id: string) {
    await delay(this.latency);
    this.activeId = id;
  }
}
