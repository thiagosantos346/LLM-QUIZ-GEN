// SPDX-License-Identifier: AGPL-3.0-only

import {
  ExamAttemptRecord,
  PublicNotice,
  SyllabusNode,
  type ExamAttemptRecordProps,
  type IExamAttemptRepository,
  type IPublicNoticeRepository,
} from "@/domain";
import { ApiHttpError, readApiErrorDetail, resolveDefaultBaseUrl, resolveFetch } from "./apiClient";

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

export interface BatchIngestionReportDto {
  readonly matched_pairs: ReadonlyArray<{
    readonly exam_filename: string;
    readonly answer_key_filename: string;
    readonly exam_uid: string;
    readonly question_count: number;
    readonly annulled_count: number;
    readonly match_score: number;
  }>;
  readonly unmatched_exams: ReadonlyArray<{
    readonly exam_filename: string;
    readonly exam_uid: string;
    readonly question_count: number;
  }>;
  readonly unmatched_answer_keys: ReadonlyArray<{
    readonly answer_key_filename: string;
    readonly entry_count: number;
    readonly file_id?: string;
  }>;
  readonly knowledge_materials: ReadonlyArray<{
    readonly filename: string;
    readonly source_id: string;
  }>;
  readonly failed_files?: ReadonlyArray<{
    readonly filename: string;
    readonly reason: string;
  }>;
}

export interface BatchJobStatusDto {
  readonly job_id: string;
  readonly status: "running" | "completed" | "failed";
  readonly total_files: number;
  readonly processed_files: number;
  readonly current_file: string;
  readonly current_step: string;
  readonly progress_percent: number;
  readonly report: BatchIngestionReportDto | null;
  readonly error: string | null;
}

export interface OrphanKeyDto {
  readonly file_id: string;
  readonly filename: string;
  readonly entry_count: number;
}

export interface ManualPairResponseDto {
  readonly exam_uid: string;
  readonly updated_count: number;
}

export class HttpPublicNoticeRepository implements IPublicNoticeRepository {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly cache = new Map<string, PublicNotice>();
  private offline = false;
  private apiError: string | null = null;

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    this.fetchFn = resolveFetch(options.fetchImpl);
  }

  get isOffline(): boolean {
    return this.offline;
  }

  get lastApiError(): string | null {
    return this.apiError;
  }

  async list(): Promise<readonly PublicNotice[]> {
    const url = `${this.baseUrl}/api/v1/public-notices`;
    let resp: Response;
    try {
      resp = await this.fetchFn(url);
      this.offline = false;
    } catch (err) {
      this.offline = true;
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Falha de rede em ${url}: ${msg}`;
      return [...this.cache.values()];
    }
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      this.apiError = new ApiHttpError(url, resp.status, detail).message;
      return [...this.cache.values()];
    }
    try {
      const items = (await resp.json()) as Array<{
        id: string;
        title: string;
        raw_text: string;
        extracted_nodes: PlainNode[];
        created_at: string;
      }>;
      this.cache.clear();
      for (const item of items) {
        const notice = PublicNotice.create({
          id: item.id,
          title: item.title,
          rawText: item.raw_text,
          extractedNodes: (item.extracted_nodes ?? []).map(deserializeNode),
          createdAt: item.created_at,
        });
        this.cache.set(notice.id, notice);
      }
      this.apiError = null;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Erro ao processar resposta de ${url}: ${msg}`;
    }
    return [...this.cache.values()];
  }

  async findById(id: string): Promise<PublicNotice | null> {
    if (this.cache.has(id)) return this.cache.get(id) ?? null;
    await this.list();
    return this.cache.get(id) ?? null;
  }

  async save(notice: PublicNotice): Promise<void> {
    this.cache.set(notice.id, notice);
    const url = `${this.baseUrl}/api/v1/public-notices`;
    let resp: Response;
    try {
      resp = await this.fetchFn(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: notice.id,
          title: notice.title,
          raw_text: notice.rawText,
          extracted_nodes: notice.extractedNodes.map(serializeNode),
          created_at: notice.createdAt,
        }),
      });
      this.offline = false;
    } catch (err) {
      this.offline = true;
      const msg = err instanceof Error ? err.message : String(err);
      this.apiError = `Falha de rede em ${url}: ${msg}`;
      return;
    }
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      this.apiError = new ApiHttpError(url, resp.status, detail).message;
      return;
    }
    this.apiError = null;
  }

  async remove(id: string): Promise<void> {
    this.cache.delete(id);
    try {
      await this.fetchFn(`${this.baseUrl}/api/v1/public-notices/${encodeURIComponent(id)}`, {
        method: "DELETE",
      });
    } catch {
      this.offline = true;
    }
  }
}

export class HttpExamAttemptRepository implements IExamAttemptRepository {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly cache = new Map<string, ExamAttemptRecord>();

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    this.fetchFn = resolveFetch(options.fetchImpl);
  }

  async list(editalId?: string): Promise<readonly ExamAttemptRecord[]> {
    try {
      const qs = editalId ? `?edital_id=${encodeURIComponent(editalId)}` : "";
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/attempts${qs}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const items = (await resp.json()) as Array<{
        id: string;
        edital_id?: string | null;
        edital_title?: string | null;
        board?: string | null;
        finished_at: string;
        duration_seconds: number;
        question_results: ExamAttemptRecordProps["questionResults"];
        breakdown_by_topic: ExamAttemptRecordProps["breakdownByTopic"];
        distractor_errors: ExamAttemptRecordProps["distractorErrors"];
      }>;
      for (const item of items) {
        this.cache.set(
          item.id,
          ExamAttemptRecord.create({
            id: item.id,
            editalId: item.edital_id ?? undefined,
            editalTitle: item.edital_title ?? undefined,
            board: item.board ?? undefined,
            finishedAt: item.finished_at,
            durationSeconds: item.duration_seconds,
            questionResults: item.question_results ?? [],
            breakdownByTopic: item.breakdown_by_topic ?? [],
            distractorErrors: item.distractor_errors ?? [],
          })
        );
      }
    } catch {
      // Offline: return cached attempts
    }
    const all = [...this.cache.values()];
    return editalId ? all.filter((a) => a.editalId === editalId) : all;
  }

  async findById(id: string): Promise<ExamAttemptRecord | null> {
    return this.cache.get(id) ?? null;
  }

  async save(attempt: ExamAttemptRecord): Promise<void> {
    this.cache.set(attempt.id, attempt);
    try {
      await this.fetchFn(`${this.baseUrl}/api/v1/attempts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: attempt.id,
          edital_id: attempt.editalId ?? null,
          edital_title: attempt.editalTitle ?? null,
          board: attempt.board ?? null,
          finished_at: attempt.finishedAt,
          duration_seconds: attempt.durationSeconds,
          question_results: attempt.questionResults,
          breakdown_by_topic: attempt.breakdownByTopic,
          distractor_errors: attempt.distractorErrors,
        }),
      });
    } catch {
      // Ignore network error when offline
    }
  }
}

export class HttpBatchExtractor {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;
  private readonly pollIntervalMs: number;
  private readonly maxChunkBytes: number;
  private readonly maxFilesPerChunk: number;

  constructor(
    options: {
      baseUrl?: string;
      fetchImpl?: typeof fetch;
      pollIntervalMs?: number;
      maxChunkBytes?: number;
      maxFilesPerChunk?: number;
    } = {}
  ) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    this.fetchFn = resolveFetch(options.fetchImpl);
    this.pollIntervalMs = options.pollIntervalMs ?? 600;
    this.maxChunkBytes = options.maxChunkBytes ?? 8 * 1024 * 1024;
    this.maxFilesPerChunk = options.maxFilesPerChunk ?? 12;
  }

  private splitIntoChunks(files: readonly File[]): File[][] {
    // Send exam booklets before answer keys so cross-chunk pairing matches pending SQLite exams
    const ordered = [...files].sort((a, b) => {
      const aKey = /gab(arito)?/i.test(a.name) ? 1 : 0;
      const bKey = /gab(arito)?/i.test(b.name) ? 1 : 0;
      return aKey - bKey;
    });
    const chunks: File[][] = [];
    let current: File[] = [];
    let currentBytes = 0;
    for (const file of ordered) {
      const size = file.size || 0;
      if (
        current.length > 0 &&
        (currentBytes + size > this.maxChunkBytes || current.length >= this.maxFilesPerChunk)
      ) {
        chunks.push(current);
        current = [];
        currentBytes = 0;
      }
      current.push(file);
      currentBytes += size;
    }
    if (current.length > 0) chunks.push(current);
    return chunks;
  }

  private async runSingleChunk(
    chunk: readonly File[],
    totalFiles: number,
    offsetFiles: number,
    onProgress?: (job: BatchJobStatusDto) => void
  ): Promise<BatchIngestionReportDto> {
    const form = new FormData();
    for (const file of chunk) {
      form.append("files", file);
    }
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/extractions/batch`, {
      method: "POST",
      body: form,
    });
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(
        `Falha ao enviar lote (HTTP ${resp.status})${detail ? `: ${detail}` : ""}.`
      );
    }
    const body = (await resp.json()) as BatchIngestionReportDto & { job_id?: string };
    if (!body.job_id) {
      return body;
    }

    const jobId = body.job_id;
    while (true) {
      const jobResp = await this.fetchFn(`${this.baseUrl}/api/v1/extractions/jobs/${jobId}`);
      if (!jobResp.ok) {
        throw new Error(`Falha ao consultar progresso do lote (HTTP ${jobResp.status}).`);
      }
      const job = (await jobResp.json()) as BatchJobStatusDto;
      const globalProcessed = Math.min(totalFiles, offsetFiles + job.processed_files);
      const globalPercent =
        totalFiles > 0 ? Math.min(100, Math.round((globalProcessed / totalFiles) * 100)) : job.progress_percent;
      onProgress?.({
        ...job,
        total_files: totalFiles,
        processed_files: globalProcessed,
        progress_percent: offsetFiles === 0 && chunk.length === totalFiles ? job.progress_percent : globalPercent,
      });
      if (job.status === "completed" && job.report) {
        return job.report;
      }
      if (job.status === "failed") {
        throw new Error(job.error ?? "Erro no processamento do lote.");
      }
      await new Promise((resolve) => setTimeout(resolve, this.pollIntervalMs));
    }
  }

  async extractBatch(
    files: readonly File[],
    onProgress?: (job: BatchJobStatusDto) => void
  ): Promise<BatchIngestionReportDto> {
    const chunks = this.splitIntoChunks(files);
    if (chunks.length <= 1) {
      return this.runSingleChunk(chunks[0] ?? [], files.length, 0, onProgress);
    }

    const matchedPairs: Array<BatchIngestionReportDto["matched_pairs"][number]> = [];
    const unmatchedExams: Array<BatchIngestionReportDto["unmatched_exams"][number]> = [];
    const unmatchedKeys: Array<BatchIngestionReportDto["unmatched_answer_keys"][number]> = [];
    const knowledgeMaterials: Array<BatchIngestionReportDto["knowledge_materials"][number]> = [];
    const failedFiles: Array<NonNullable<BatchIngestionReportDto["failed_files"]>[number]> = [];

    let offset = 0;
    for (const chunk of chunks) {
      const partial = await this.runSingleChunk(chunk, files.length, offset, onProgress);
      matchedPairs.push(...partial.matched_pairs);
      unmatchedExams.push(...partial.unmatched_exams);
      unmatchedKeys.push(...partial.unmatched_answer_keys);
      knowledgeMaterials.push(...partial.knowledge_materials);
      if (partial.failed_files) failedFiles.push(...partial.failed_files);
      offset += chunk.length;
    }

    const matchedExamUids = new Set(matchedPairs.map((p) => p.exam_uid));
    return {
      matched_pairs: matchedPairs,
      unmatched_exams: unmatchedExams.filter((u) => !matchedExamUids.has(u.exam_uid)),
      unmatched_answer_keys: unmatchedKeys,
      knowledge_materials: knowledgeMaterials,
      failed_files: failedFiles,
    };
  }

  async listOrphanKeys(): Promise<OrphanKeyDto[]> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/extractions/orphan-keys`);
      if (!resp.ok) return [];
      return (await resp.json()) as OrphanKeyDto[];
    } catch {
      return [];
    }
  }

  async pairManual(payload: {
    exam_uid: string;
    answer_key_file_id?: string;
    answer_key_text?: string;
  }): Promise<ManualPairResponseDto> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/extractions/pair`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      throw new Error(`Falha ao parear gabarito manualmente (HTTP ${resp.status}).`);
    }
    return (await resp.json()) as ManualPairResponseDto;
  }
}
