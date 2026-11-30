// SPDX-License-Identifier: AGPL-3.0-only

import {
  AlternativeSet,
  ExamQuestion,
  LlmProviderProfile,
  type AlternativeLetter,
  type DistractorJustification,
  type GenerationRequest,
  type IProviderConfigRepository,
  type IQuestionGeneratorGateway,
  type PipelineRole,
  type ProviderKind,
} from "@/domain";
import { FakeQuestionGeneratorGateway } from "../gateways/FakeQuestionGeneratorGateway";
import { InMemoryProviderConfigRepository } from "../repositories/InMemoryRepositories";
import { resolveDefaultBaseUrl } from "./apiClient";

export interface BackendDraftDto {
  readonly id: string;
  readonly board: string;
  readonly bloom_level: string;
  readonly topic: string;
  readonly stem: string;
  readonly alternatives: Readonly<Record<string, string>>;
  readonly correct_option: string;
  readonly evidence_quote: string;
  readonly distractor_diagnostics: ReadonlyArray<{
    readonly letter: string;
    readonly trap_type: string;
    readonly explanation: string;
  }>;
  readonly audit_report?: {
    readonly approved: boolean;
    readonly blind_solver_passed: boolean;
    readonly blind_solver_notes: string;
  } | null;
}

export interface BackendProviderDto {
  readonly id: string;
  readonly name: string;
  readonly kind: string;
  readonly base_url: string;
  readonly model_id: string;
  readonly role: string;
  readonly is_active: boolean;
}

function mapDraftToQuestion(dto: BackendDraftDto, topicIds: readonly string[]): ExamQuestion {
  const letters = Object.keys(dto.alternatives).sort() as AlternativeLetter[];
  return ExamQuestion.create({
    id: dto.id,
    board: dto.board,
    year: new Date().getFullYear(),
    organ: "IA Auditada",
    role: dto.topic,
    discipline: dto.topic,
    topicIds,
    statement: dto.stem,
    alternatives: AlternativeSet.create(
      letters.map((letter) => ({ letter, text: dto.alternatives[letter] ?? "" }))
    ),
    answer: dto.correct_option as AlternativeLetter,
    status: dto.audit_report?.approved ? "approved" : "generated",
    origin: "generated",
    explanation: `Evidência: ${dto.evidence_quote}`,
  });
}

/**
 * HTTP adapter for `IQuestionGeneratorGateway` calling FastAPI `/api/v1/generations`
 * with automatic fallback to `FakeQuestionGeneratorGateway` when offline.
 */
export class HttpQuestionGeneratorGateway implements IQuestionGeneratorGateway {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly fallback: FakeQuestionGeneratorGateway;
  private readonly diagnostics = new Map<string, readonly DistractorJustification[]>();
  private readonly blindResults = new Map<string, boolean>();

  constructor(
    options: {
      baseUrl?: string;
      fetchImpl?: typeof fetch;
      fallback?: FakeQuestionGeneratorGateway;
    } = {}
  ) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
    this.fallback = options.fallback ?? new FakeQuestionGeneratorGateway();
  }

  private cacheDraftMeta(dto: BackendDraftDto): void {
    this.diagnostics.set(
      dto.id,
      dto.distractor_diagnostics.map((d) => ({
        letter: d.letter as AlternativeLetter,
        cognitiveError: d.trap_type,
        rationale: d.explanation,
      }))
    );
    if (dto.audit_report) {
      this.blindResults.set(dto.id, dto.audit_report.blind_solver_passed);
    }
  }

  async generate(request: GenerationRequest): Promise<readonly ExamQuestion[]> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/generations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          board: request.board,
          topic: request.topicIds.join(", ") || "Geral",
          bloom_level: request.bloomLevel,
          quantity: request.quantity,
        }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const dtos = (await resp.json()) as BackendDraftDto[];
      return dtos.map((dto) => {
        this.cacheDraftMeta(dto);
        return mapDraftToQuestion(dto, request.topicIds);
      });
    } catch {
      return this.fallback.generate(request);
    }
  }

  async regenerateDistractors(
    question: ExamQuestion,
    letters: readonly AlternativeLetter[]
  ): Promise<ExamQuestion> {
    try {
      const resp = await this.fetchFn(
        `${this.baseUrl}/api/v1/generations/${encodeURIComponent(question.id)}/regenerate-distractors`,
        { method: "POST" }
      );
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const dto = (await resp.json()) as BackendDraftDto;
      this.cacheDraftMeta(dto);
      return mapDraftToQuestion(dto, question.topicIds);
    } catch {
      return this.fallback.regenerateDistractors(question, letters);
    }
  }

  async explainDistractors(question: ExamQuestion): Promise<readonly DistractorJustification[]> {
    const cached = this.diagnostics.get(question.id);
    if (cached) return cached;
    return this.fallback.explainDistractors(question);
  }

  async blindSolve(question: ExamQuestion): Promise<AlternativeLetter | null> {
    const passed = this.blindResults.get(question.id);
    if (passed !== undefined) {
      return passed ? question.answer : (question.distractorLetters[0] ?? null);
    }
    return this.fallback.blindSolve(question);
  }
}

/**
 * HTTP adapter for `IProviderConfigRepository` syncing with FastAPI `/api/v1/providers`
 * with automatic fallback to `InMemoryProviderConfigRepository` when offline.
 */
export class HttpProviderConfigRepository implements IProviderConfigRepository {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly fallback: InMemoryProviderConfigRepository;

  constructor(
    options: {
      baseUrl?: string;
      fetchImpl?: typeof fetch;
      fallback?: InMemoryProviderConfigRepository;
    } = {}
  ) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
    this.fallback = options.fallback ?? new InMemoryProviderConfigRepository();
  }

  async list(): Promise<readonly LlmProviderProfile[]> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/providers`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const dtos = (await resp.json()) as BackendProviderDto[];
      for (const dto of dtos) {
        const prof = LlmProviderProfile.create({
          id: dto.id,
          name: dto.name,
          kind: dto.kind as ProviderKind,
          baseUrl: dto.base_url,
          apiKey: "",
          modelId: dto.model_id,
          role: (dto.role === "blind_solver" || dto.role === "auditor"
            ? dto.role
            : "generator") as PipelineRole,
        });
        await this.fallback.save(prof);
        if (dto.is_active) await this.fallback.setActiveId(prof.id);
      }
    } catch {
      // Backend offline — fall back to in-memory profiles
    }
    return this.fallback.list();
  }

  async save(profile: LlmProviderProfile): Promise<void> {
    await this.fallback.save(profile);
    try {
      await this.fetchFn(`${this.baseUrl}/api/v1/providers`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: profile.id,
          name: profile.name,
          kind: profile.kind,
          base_url: profile.baseUrl,
          api_key: profile.apiKey,
          model_id: profile.modelId,
          role: "vision_enricher",
          is_active: false,
        }),
      });
    } catch {
      // Offline fallback already saved
    }
  }

  async remove(id: string): Promise<void> {
    await this.fallback.remove(id);
    try {
      await this.fetchFn(`${this.baseUrl}/api/v1/providers/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
    } catch {
      // Offline fallback already removed
    }
  }

  async getActiveId(): Promise<string | null> {
    return this.fallback.getActiveId();
  }

  async setActiveId(id: string): Promise<void> {
    await this.fallback.setActiveId(id);
    try {
      await this.fetchFn(
        `${this.baseUrl}/api/v1/providers/${encodeURIComponent(id)}/activate`,
        { method: "POST" }
      );
    } catch {
      // Offline fallback already activated
    }
  }
}
