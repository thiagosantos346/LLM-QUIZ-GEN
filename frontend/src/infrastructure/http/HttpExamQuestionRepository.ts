// SPDX-License-Identifier: AGPL-3.0-only

import {
  ALTERNATIVE_LETTERS,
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
import { ApiHttpError, readApiErrorDetail, resolveDefaultBaseUrl, resolveFetch } from "./apiClient";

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
  readonly discipline?: string | null;
  readonly edital_topic_id?: string | null;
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

function sanitizeLatexForDomain(raw: string): string {
  const masked = raw.replace(/\\\$/g, "\\\u0000").replace(/R\$(?=\s?\d)/g, "R\u0000");
  const blockCount = (masked.match(/\$\$/g) ?? []).length;
  let safe = raw;
  if (blockCount % 2 !== 0) {
    safe = safe.replace(/\$\$/g, "\\$\\$");
  }
  const maskedSingle = safe
    .replace(/\\\$/g, "\\\u0000")
    .replace(/R\$(?=\s?\d)/g, "R\u0000")
    .replace(/\$\$/g, "");
  if ((maskedSingle.match(/\$/g) ?? []).length % 2 !== 0) {
    safe = safe.replace(/(?<!\\)\$(?!\$)/g, "\\$");
  }
  return safe;
}

export function mapBackendQuestion(dto: BackendQuestionDto): ExamQuestion {
  const validLetters = new Set<string>(ALTERNATIVE_LETTERS);
  const rawEntries: Array<{ letter: AlternativeLetter; text: string }> = [];
  const seenTexts = new Set<string>();

  for (const key of Object.keys(dto.alternatives ?? {}).sort()) {
    const upper = key.trim().toUpperCase();
    if (!validLetters.has(upper)) continue;
    const text = sanitizeLatexForDomain((dto.alternatives[key] ?? "").trim());
    if (!text) continue;
    const norm = text.toLowerCase().replace(/\s+/g, " ");
    if (seenTexts.has(norm)) continue;
    seenTexts.add(norm);
    rawEntries.push({ letter: upper as AlternativeLetter, text });
  }

  let incompleteWarning: string | undefined;
  if (rawEntries.length < 2) {
    incompleteWarning =
      "Alternativas incompletas na extração original — revise o PDF ou reimporte a prova.";
    const used = new Set<string>(rawEntries.map((e) => e.letter));
    for (const fallbackLetter of ALTERNATIVE_LETTERS) {
      if (rawEntries.length >= 2) break;
      if (used.has(fallbackLetter)) continue;
      used.add(fallbackLetter);
      rawEntries.push({
        letter: fallbackLetter,
        text: `(Alternativa ${fallbackLetter} não extraída — revise o PDF original)`,
      });
    }
  }

  const alternatives = AlternativeSet.create(rawEntries);
  const normalizedAnswer = dto.answer?.trim().toUpperCase() as AlternativeLetter | undefined;
  const hasAnswerKey = Boolean(
    normalizedAnswer &&
      alternatives.has(normalizedAnswer) &&
      dto.status !== "pendente_gabarito" &&
      dto.status !== "anulada"
  );
  const answer = (
    normalizedAnswer && alternatives.has(normalizedAnswer)
      ? normalizedAnswer
      : rawEntries[0]!.letter
  ) as AlternativeLetter;

  const statement = sanitizeLatexForDomain(
    (dto.statement ?? "").trim() || "(Enunciado não extraído — revise o PDF original)"
  );
  const explanationParts = [dto.visual_description, incompleteWarning].filter(
    (part): part is string => Boolean(part && part.trim())
  );

  return ExamQuestion.create({
    id: dto.uid,
    board: dto.board || "Desconhecida",
    year: dto.year ?? new Date().getFullYear(),
    organ: dto.organ ?? "Concurso",
    role: dto.role ?? "Cargo Geral",
    discipline: dto.discipline?.trim() || "Extraída (PDF/Web)",
    topicIds: dto.edital_topic_id ? [dto.edital_topic_id] : [],
    associatedText: dto.associated_text ?? undefined,
    statement,
    images: (dto.assets ?? []).map((a) => ({
      src: normalizeAssetUrl(a.url),
      alt: a.alt_text ?? dto.visual_description ?? `Figura ${a.filename}`,
    })),
    alternatives,
    answer,
    hasAnswerKey,
    status: incompleteWarning ? "extracted" : (STATUS_MAP[dto.status] ?? "extracted"),
    origin: "real",
    explanation: explanationParts.length > 0 ? explanationParts.join(" · ") : undefined,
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
    this.fetchFn = resolveFetch(options.fetchImpl);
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
    const url = `${this.baseUrl}/api/v1/questions/${encodeURIComponent(id)}`;
    let resp: Response;
    try {
      resp = await this.fetchFn(url);
      this.offline = false;
    } catch (err) {
      this.offline = true;
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Falha de rede em ${url}: ${msg}`;
      return null;
    }
    if (!resp.ok) return null;
    try {
      const dto = (await resp.json()) as BackendQuestionDto;
      return mapBackendQuestion(dto);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Erro ao processar resposta de ${url}: ${msg}`;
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
      let skipped = 0;
      for (const dto of dtos) {
        try {
          await this.fallback.save(mapBackendQuestion(dto));
        } catch {
          skipped += 1;
        }
      }
      this.apiError =
        skipped > 0
          ? `Aviso: ${skipped} questão(ões) de ${url} não puderam ser carregadas por formato inválido.`
          : null;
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
    this.fetchFn = resolveFetch(options.fetchImpl);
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
      return data.questions.map((dto) => mapBackendQuestion(dto));
    } catch {
      return this.fallback.extract(file.name, onProgress);
    }
  }
}
