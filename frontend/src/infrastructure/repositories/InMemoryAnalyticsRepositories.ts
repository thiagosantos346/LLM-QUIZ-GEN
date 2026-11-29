// SPDX-License-Identifier: AGPL-3.0-only

import {
  ExamAttemptRecord,
  PublicNotice,
  SyllabusNode,
  type ExamAttemptRecordProps,
  type IExamAttemptRepository,
  type IPublicNoticeRepository,
} from "@/domain";
import { delay } from "../delay";
import { seedExamAttempts, seedPublicNotices } from "../fixtures/tceGoTiNotice";

interface PlainNode {
  readonly id: string;
  readonly title: string;
  readonly children: readonly PlainNode[];
}

const serializeNode = (n: SyllabusNode): PlainNode => ({
  id: n.id,
  title: n.title,
  children: n.children.map(serializeNode),
});

const deserializeNode = (p: PlainNode): SyllabusNode =>
  new SyllabusNode({
    id: p.id,
    title: p.title,
    children: (p.children ?? []).map(deserializeNode),
  });

export interface StorageOptions {
  readonly latencyMs?: number;
  readonly persist?: boolean;
}

const NOTICES_KEY = "llm-quiz-gen:notices:v1";
const ATTEMPTS_KEY = "llm-quiz-gen:attempts:v1";

function canUseStorage(persist?: boolean): boolean {
  return Boolean(persist) && typeof window !== "undefined" && typeof window.localStorage !== "undefined";
}

export class InMemoryPublicNoticeRepository implements IPublicNoticeRepository {
  private readonly store = new Map<string, PublicNotice>();
  private readonly latency: number;
  private readonly persist: boolean;

  constructor(seed: readonly PublicNotice[] = seedPublicNotices(), options: StorageOptions = {}) {
    this.latency = options.latencyMs ?? 60;
    this.persist = canUseStorage(options.persist);
    if (this.persist) {
      const saved = this.loadFromStorage();
      if (saved && saved.length > 0) {
        saved.forEach((n) => this.store.set(n.id, n));
        return;
      }
    }
    seed.forEach((n) => this.store.set(n.id, n));
  }

  private loadFromStorage(): PublicNotice[] | null {
    try {
      const raw = window.localStorage.getItem(NOTICES_KEY);
      if (!raw) return null;
      const arr = JSON.parse(raw) as Array<{
        id: string;
        title: string;
        rawText: string;
        extractedNodes: PlainNode[];
        createdAt: string;
      }>;
      return arr.map((item) =>
        PublicNotice.create({
          id: item.id,
          title: item.title,
          rawText: item.rawText,
          extractedNodes: item.extractedNodes.map(deserializeNode),
          createdAt: item.createdAt,
        })
      );
    } catch {
      return null;
    }
  }

  private flush(): void {
    if (!this.persist) return;
    try {
      const payload = [...this.store.values()].map((n) => ({
        id: n.id,
        title: n.title,
        rawText: n.rawText,
        extractedNodes: n.extractedNodes.map(serializeNode),
        createdAt: n.createdAt,
      }));
      window.localStorage.setItem(NOTICES_KEY, JSON.stringify(payload));
    } catch {
      // Ignore quota errors in browser storage
    }
  }

  async list(): Promise<readonly PublicNotice[]> {
    await delay(this.latency);
    return [...this.store.values()];
  }

  async findById(id: string): Promise<PublicNotice | null> {
    await delay(this.latency);
    return this.store.get(id) ?? null;
  }

  async save(notice: PublicNotice): Promise<void> {
    await delay(this.latency);
    this.store.set(notice.id, notice);
    this.flush();
  }

  async remove(id: string): Promise<void> {
    await delay(this.latency);
    this.store.delete(id);
    this.flush();
  }
}

export class InMemoryExamAttemptRepository implements IExamAttemptRepository {
  private readonly store = new Map<string, ExamAttemptRecord>();
  private readonly latency: number;
  private readonly persist: boolean;

  constructor(seed: readonly ExamAttemptRecord[] = seedExamAttempts(), options: StorageOptions = {}) {
    this.latency = options.latencyMs ?? 60;
    this.persist = canUseStorage(options.persist);
    if (this.persist) {
      const saved = this.loadFromStorage();
      if (saved && saved.length > 0) {
        saved.forEach((a) => this.store.set(a.id, a));
        return;
      }
    }
    seed.forEach((a) => this.store.set(a.id, a));
  }

  private loadFromStorage(): ExamAttemptRecord[] | null {
    try {
      const raw = window.localStorage.getItem(ATTEMPTS_KEY);
      if (!raw) return null;
      const arr = JSON.parse(raw) as ExamAttemptRecordProps[];
      return arr.map((p) => ExamAttemptRecord.create(p));
    } catch {
      return null;
    }
  }

  private flush(): void {
    if (!this.persist) return;
    try {
      const payload = [...this.store.values()].map((a) => ({
        id: a.id,
        editalId: a.editalId,
        editalTitle: a.editalTitle,
        board: a.board,
        finishedAt: a.finishedAt,
        durationSeconds: a.durationSeconds,
        questionResults: a.questionResults,
        breakdownByTopic: a.breakdownByTopic,
        distractorErrors: a.distractorErrors,
      }));
      window.localStorage.setItem(ATTEMPTS_KEY, JSON.stringify(payload));
    } catch {
      // Ignore quota errors in browser storage
    }
  }

  async list(editalId?: string): Promise<readonly ExamAttemptRecord[]> {
    await delay(this.latency);
    const all = [...this.store.values()];
    return editalId ? all.filter((a) => a.editalId === editalId) : all;
  }

  async findById(id: string): Promise<ExamAttemptRecord | null> {
    await delay(this.latency);
    return this.store.get(id) ?? null;
  }

  async save(attempt: ExamAttemptRecord): Promise<void> {
    await delay(this.latency);
    this.store.set(attempt.id, attempt);
    this.flush();
  }
}
