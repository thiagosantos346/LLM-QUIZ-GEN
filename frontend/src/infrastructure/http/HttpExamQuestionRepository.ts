// SPDX-License-Identifier: AGPL-3.0-only

import {
  AlternativeSet,
  ExamQuestion,
  type AlternativeLetter,
  type IQuestionRepository,
  type QuestionFilter,
  type QuestionStatus,
} from "@/domain";
import type { IExamPdfExtractor, PdfExtractionProgress } from "@/application";
import { FakePdfExtractor } from "../gateways/FakePdfExtractor";
import { InMemoryExamQuestionRepository } from "../repositories/InMemoryRepositories";
import { ApiHttpError, readApiErrorDetail, resolveDefaultBaseUrl } from "./apiClient";

export interface BackendQuestionDto {
  readonly uid: string;
  readonly exam_uid: string;
  readonly original_number: number;
  readonly board: string;
  readonly year: number | null;
  readonly organ: string | null;
  readonly role: string | null;
  readonly associated_text: string | null;
  readonly statement: string;
  readonly alternatives: Readonly<Record<string, string>>;
  readonly answer: string | null;
  readonly status: string;
  readonly assets: ReadonlyArray<{
    readonly filename: string;
    readonly url: string;
    readonly alt_text?: string | null;
  }>;
  readonly visual_description?: string | null;
}

const STATUS_MAP: Readonly<Record<string, QuestionStatus>> = {
  valida: "reviewed",
  anulada: "rejected",
  alterada: "reviewed",
  pendente_gabarito: "extracted",
};

export function normalizeAssetUrl(url: string): string {
  const idx = url.indexOf("/assets/");
  if (idx >= 0) return url.slice(idx);
  return url.startsWith("/") ? url : `/assets/${url}`;
}

export function mapBackendQuestion(dto: BackendQuestionDto, _baseUrl: string): ExamQuestion {
  const letters = Object.keys(dto.alternatives).sort() as AlternativeLetter[];
  const alternatives = AlternativeSet.create(
    letters.map((letter) => ({ letter, text: dto.alternatives[letter] ?? "" }))
  );
  const answer = (
    dto.answer && alternatives.has(dto.answer as AlternativeLetter)
      ? dto.answer
      : letters[0]
  ) as AlternativeLetter;

  return ExamQuestion.create({
    id: dto.uid,
    board: dto.board || "Desconhecida",
    year: dto.year ?? new Date().getFullYear(),
    organ: dto.organ ?? "Concurso",
    role: dto.role ?? "Cargo Geral",
    discipline: "Extraída (PDF/Web)",
    topicIds: [],
    associatedText: dto.associated_text ?? undefined,
    statement: dto.statement,
    images: dto.assets.map((a) => ({
      src: normalizeAssetUrl(a.url),
      alt: a.alt_text ?? dto.visual_description ?? `Figura ${a.filename}`,
    })),
    alternatives,
    answer,
    status: STATUS_MAP[dto.status] ?? "extracted",
    origin: "real",
    explanation: dto.visual_description ?? undefined,
  });
}

export interface HttpRepositoryOptions {
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof fetch;
  readonly fallback?: InMemoryExamQuestionRepository;
}

/**
 * HTTP adapter for `IQuestionRepository` consuming the FastAPI backend
 * with automatic fallback to `InMemoryExamQuestionRepository` when offline.
 */
export class HttpExamQuestionRepository implements IQuestionRepository {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly fallback: InMemoryExamQuestionRepository;
  private offline = false;
  private apiError: string | null = null;

  constructor(options: HttpRepositoryOptions = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
    this.fallback = options.fallback ?? new InMemoryExamQuestionRepository([]);
  }

  get isOffline(): boolean {
    return this.offline;
  }

  get lastApiError(): string | null {
    return this.apiError;
  }

  async save(question: ExamQuestion): Promise<void> {
    await this.fallback.save(question);
  }

  async findById(id: string): Promise<ExamQuestion | null> {
    const local = await this.fallback.findById(id);
    if (local) return local;
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/questions/${encodeURIComponent(id)}`);
      this.offline = false;
      if (!resp.ok) return null;
      const dto = (await resp.json()) as BackendQuestionDto;
      return mapBackendQuestion(dto, this.baseUrl);
    } catch {
      this.offline = true;
      return null;
    }
  }

  async list(filter: QuestionFilter = {}): Promise<readonly ExamQuestion[]> {
    const params = new URLSearchParams();
    if (filter.board) params.set("board", filter.board);
    const qs = params.toString();
    const url = `${this.baseUrl}/api/v1/questions${qs ? `?${qs}` : ""}`;
    let resp: Response;
    try {
      resp = await this.fetchFn(url);
      this.offline = false;
    } catch (err) {
      this.offline = true;
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Falha de rede em ${url}: ${msg}`;
      return this.fallback.list(filter);
    }
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      this.apiError = new ApiHttpError(url, resp.status, detail).message;
      return this.fallback.list(filter);
    }
    try {
      const dtos = (await resp.json()) as BackendQuestionDto[];
      for (const dto of dtos) {
        await this.fallback.save(mapBackendQuestion(dto, this.baseUrl));
      }
      this.apiError = null;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Erro ao processar resposta de ${url}: ${msg}`;
    }
    return this.fallback.list(filter);
  }

  async clearAll(): Promise<void> {
    let resp: Response;
    try {
      resp = await this.fetchFn(`${this.baseUrl}/api/v1/questions?confirm=true`, {
        method: "DELETE",
      });
      this.offline = false;
    } catch {
      this.offline = true;
      await this.fallback.clearAll();
      return;
    }
    if (!resp.ok) {
      throw new Error(`Falha ao limpar banco de questões (HTTP ${resp.status}).`);
    }
    await this.fallback.clearAll();
  }
}

export class HttpPdfExtractor implements IExamPdfExtractor {
  private readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly fallback: FakePdfExtractor;

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch; fallback?: FakePdfExtractor } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
    this.fallback = options.fallback ?? new FakePdfExtractor();
  }

  async extract(
    fileName: string,
    onProgress: (p: PdfExtractionProgress) => void
  ): Promise<readonly ExamQuestion[]> {
    return this.fallback.extract(fileName, onProgress);
  }

  async extractFile(
    file: File,
    onProgress: (p: PdfExtractionProgress) => void,
    options: { board?: string; answerKeyFile?: File } = {}
  ): Promise<readonly ExamQuestion[]> {
    onProgress({ percent: 25, stage: "Enviando para API FastAPI" });
    try {
      const form = new FormData();
      form.append("exam_pdf", file);
      if (options.answerKeyFile) form.append("answer_key_pdf", options.answerKeyFile);
      if (options.board) form.append("board", options.board);

      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/extractions/pdf`, {
        method: "POST",
        body: form,
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      onProgress({ percent: 85, stage: "Processando questões extraídas" });
      const data = (await resp.json()) as { questions: BackendQuestionDto[] };
      onProgress({ percent: 100, stage: "Concluído" });
      return data.questions.map((dto) => mapBackendQuestion(dto, this.baseUrl));
    } catch {
      return this.fallback.extract(file.name, onProgress);
    }
  }
}
