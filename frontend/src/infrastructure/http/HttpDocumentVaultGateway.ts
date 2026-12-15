// SPDX-License-Identifier: AGPL-3.0-only

import { readApiErrorDetail, resolveDefaultBaseUrl, resolveFetch } from "./apiClient";
import type { BackendQuestionDto } from "./HttpExamQuestionRepository";

export type StoredDocumentKind = "EXAM" | "ANSWER_KEY" | "UNKNOWN";
export type StoredDocumentStatus = "UPLOADED" | "PAIRED" | "EXTRACTED";

export interface StoredPdfDocumentDto {
  readonly id: string;
  readonly filename: string;
  readonly sha256: string;
  readonly page_count: number;
  readonly detected_kind: StoredDocumentKind;
  readonly extracted_header_summary: string;
  readonly pair_id: string | null;
  readonly status: StoredDocumentStatus;
  readonly created_at: string;
}

export interface ExamAnswerPairDto {
  readonly id: string;
  readonly exam_doc_id: string;
  readonly answer_key_doc_id: string | null;
  readonly confidence_score: number;
  readonly match_reason: string;
  readonly is_confirmed: boolean;
  readonly created_at: string;
  readonly exam_document?: StoredPdfDocumentDto | null;
  readonly answer_key_document?: StoredPdfDocumentDto | null;
  readonly inspected_categories?: readonly ExamCategorySectionDto[] | null;
  readonly categories_inspected_at?: string | null;
}

export interface DocumentVaultListDto {
  readonly pairs: readonly ExamAnswerPairDto[];
  readonly orphan_exams: readonly StoredPdfDocumentDto[];
  readonly orphan_answer_keys: readonly StoredPdfDocumentDto[];
  readonly unknown_documents: readonly StoredPdfDocumentDto[];
  readonly all_documents: readonly StoredPdfDocumentDto[];
}

export interface AutoMatchReportDto {
  readonly created_pairs: readonly ExamAnswerPairDto[];
  readonly remaining_orphan_exams: number;
  readonly remaining_orphan_keys: number;
}

export interface ExamCategorySectionDto {
  readonly name: string;
  readonly start_question: number;
  readonly end_question: number;
  readonly question_count: number;
}

export interface PairExtractionResultDto {
  readonly pair_id: string;
  readonly exam_uid: string;
  readonly extracted_count: number;
  readonly labeled_count: number;
  readonly selected_categories: readonly string[];
  readonly questions: readonly BackendQuestionDto[];
}

export interface DualGenerateRequestDto {
  readonly mode: "EDITAL_TOPIC" | "CUSTOM_PROMPT";
  readonly public_notice_id?: string;
  readonly topic_id?: string;
  readonly prompt?: string;
  readonly banca?: string;
  readonly count?: number;
  readonly bloom_level?: string;
  readonly methodologies?: readonly string[];
  readonly use_web_research?: boolean;
}

export interface ReviewableQuestionDto {
  readonly question: BackendQuestionDto & {
    readonly edital_topic_id?: string | null;
    readonly discipline?: string | null;
    readonly adherence_score?: number | null;
    readonly review_status?: "PENDING_REVIEW" | "APPROVED" | "DISCARDED";
  };
  readonly evidence_quote?: string | null;
  readonly distractor_diagnostics: ReadonlyArray<{
    readonly letter: string;
    readonly trap_type: string;
    readonly explanation: string;
  }>;
  readonly audit_report?: {
    readonly approved: boolean;
    readonly blind_solver_passed: boolean;
    readonly blind_solver_notes: string;
    readonly length_bias_detected?: boolean;
    readonly weak_distractor_letters?: readonly string[];
  } | null;
}

export interface QuestionReviewPatchDto {
  readonly action: "APPROVE" | "EDIT" | "DISCARD";
  readonly statement?: string;
  readonly alternatives?: Readonly<Record<string, string>>;
  readonly answer?: string;
  readonly discipline?: string;
  readonly edital_topic_id?: string;
}

export interface UploadPoolProgress {
  readonly completed: number;
  readonly total: number;
  readonly failed: number;
  readonly currentFile: string;
  readonly percent: number;
}

export interface UploadPoolFailure {
  readonly filename: string;
  readonly reason: string;
}

export interface UploadPoolOptions {
  readonly concurrency?: number;
  readonly retries?: number;
  readonly retryDelayMs?: number;
  readonly onProgress?: (progress: UploadPoolProgress) => void;
  readonly onFileError?: (failure: UploadPoolFailure) => void;
}

export interface IDocumentVaultGateway {
  uploadDocuments(
    files: readonly File[],
    options?: UploadPoolOptions
  ): Promise<readonly StoredPdfDocumentDto[]>;
  listDocuments(): Promise<DocumentVaultListDto>;
  replaceDocument(docId: string, file: File): Promise<StoredPdfDocumentDto>;
  deleteDocument(docId: string): Promise<void>;
  autoMatch(): Promise<AutoMatchReportDto>;
  createPair(examDocId: string, answerKeyDocId?: string | null): Promise<ExamAnswerPairDto>;
  deletePair(pairId: string): Promise<void>;
  inspectCategories(
    pairId: string,
    options?: { readonly force?: boolean }
  ): Promise<readonly ExamCategorySectionDto[]>;
  extractPair(
    pairId: string,
    payload: { selected_categories: readonly string[]; public_notice_id?: string }
  ): Promise<PairExtractionResultDto>;
  generateDual(payload: DualGenerateRequestDto): Promise<readonly ReviewableQuestionDto[]>;
  listPendingReview(): Promise<readonly ReviewableQuestionDto[]>;
  reviewQuestion(uid: string, payload: QuestionReviewPatchDto): Promise<BackendQuestionDto>;
}

export class HttpDocumentVaultGateway implements IDocumentVaultGateway {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    this.fetchFn = resolveFetch(options.fetchImpl);
  }

  async uploadDocuments(
    files: readonly File[],
    options: UploadPoolOptions = {}
  ): Promise<readonly StoredPdfDocumentDto[]> {
    if (files.length === 0) return [];
    const concurrency = Math.max(1, Math.min(options.concurrency ?? 4, files.length));
    const maxRetries = Math.max(0, options.retries ?? 2);
    const retryDelayMs = Math.max(0, options.retryDelayMs ?? 150);

    const results: StoredPdfDocumentDto[] = [];
    const failures: UploadPoolFailure[] = [];
    let cursor = 0;
    let completed = 0;

    const uploadSingle = async (file: File): Promise<StoredPdfDocumentDto[]> => {
      let lastErr: unknown;
      for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
        let resp: Response;
        try {
          const form = new FormData();
          form.append("files", file);
          resp = await this.fetchFn(`${this.baseUrl}/api/v1/documents/upload`, {
            method: "POST",
            body: form,
          });
        } catch (err) {
          lastErr = err;
          if (attempt < maxRetries) {
            if (retryDelayMs > 0) {
              await new Promise((r) => setTimeout(r, retryDelayMs * (attempt + 1)));
            }
            continue;
          }
          break;
        }
        if (resp.ok) {
          return (await resp.json()) as StoredPdfDocumentDto[];
        }
        const detail = await readApiErrorDetail(resp);
        const err = new Error(
          `Erro no upload de ${file.name} (HTTP ${resp.status})${detail ? `: ${detail}` : ""}`
        );
        // Never retry 4xx client errors; retry only transient 5xx responses
        if (resp.status >= 500 && attempt < maxRetries) {
          lastErr = err;
          if (retryDelayMs > 0) {
            await new Promise((r) => setTimeout(r, retryDelayMs * (attempt + 1)));
          }
          continue;
        }
        throw err;
      }
      throw lastErr instanceof Error ? lastErr : new Error(String(lastErr));
    };

    const worker = async (): Promise<void> => {
      while (true) {
        const idx = cursor;
        cursor += 1;
        if (idx >= files.length) return;
        const file = files[idx]!;
        try {
          const uploaded = await uploadSingle(file);
          results.push(...uploaded);
        } catch (err) {
          const failure: UploadPoolFailure = {
            filename: file.name,
            reason: err instanceof Error ? err.message : String(err),
          };
          failures.push(failure);
          options.onFileError?.(failure);
        } finally {
          completed += 1;
          options.onProgress?.({
            completed,
            total: files.length,
            failed: failures.length,
            currentFile: file.name,
            percent: Math.round((completed / files.length) * 100),
          });
        }
      }
    };

    await Promise.all(Array.from({ length: concurrency }, () => worker()));
    if (results.length === 0 && failures.length > 0) {
      throw new Error(failures[0]!.reason);
    }
    return results;
  }

  async listDocuments(): Promise<DocumentVaultListDto> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/documents`);
      if (!resp.ok) {
        return {
          pairs: [],
          orphan_exams: [],
          orphan_answer_keys: [],
          unknown_documents: [],
          all_documents: [],
        };
      }
      return (await resp.json()) as DocumentVaultListDto;
    } catch {
      return {
        pairs: [],
        orphan_exams: [],
        orphan_answer_keys: [],
        unknown_documents: [],
        all_documents: [],
      };
    }
  }

  async replaceDocument(docId: string, file: File): Promise<StoredPdfDocumentDto> {
    const form = new FormData();
    form.append("file", file);
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/documents/${encodeURIComponent(docId)}/replace`,
      { method: "POST", body: form }
    );
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha ao substituir documento (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as StoredPdfDocumentDto;
  }

  async deleteDocument(docId: string): Promise<void> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/documents/${encodeURIComponent(docId)}`, {
      method: "DELETE",
    });
    if (!resp.ok) throw new Error(`Falha ao remover documento (HTTP ${resp.status}).`);
  }

  async autoMatch(): Promise<AutoMatchReportDto> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/documents/auto-match`, {
      method: "POST",
    });
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha no auto-pareamento (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as AutoMatchReportDto;
  }

  async createPair(examDocId: string, answerKeyDocId?: string | null): Promise<ExamAnswerPairDto> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/documents/pairs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        exam_doc_id: examDocId,
        answer_key_doc_id: answerKeyDocId ?? null,
      }),
    });
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha ao parear documentos (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as ExamAnswerPairDto;
  }

  async deletePair(pairId: string): Promise<void> {
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/documents/pairs/${encodeURIComponent(pairId)}`,
      { method: "DELETE" }
    );
    if (!resp.ok) throw new Error(`Falha ao desfazer par (HTTP ${resp.status}).`);
  }

  async inspectCategories(
    pairId: string,
    options?: { readonly force?: boolean }
  ): Promise<readonly ExamCategorySectionDto[]> {
    const qs = options?.force ? "?force=true" : "";
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/documents/pairs/${encodeURIComponent(pairId)}/categories${qs}`
    );
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha ao inspecionar categorias (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as ExamCategorySectionDto[];
  }

  async extractPair(
    pairId: string,
    payload: { selected_categories: readonly string[]; public_notice_id?: string }
  ): Promise<PairExtractionResultDto> {
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/documents/pairs/${encodeURIComponent(pairId)}/extract`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha na extração seletiva (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as PairExtractionResultDto;
  }

  async generateDual(payload: DualGenerateRequestDto): Promise<readonly ReviewableQuestionDto[]> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/questions/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha ao gerar questões (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as ReviewableQuestionDto[];
  }

  async listPendingReview(): Promise<readonly ReviewableQuestionDto[]> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/questions/pending-review`);
      if (!resp.ok) return [];
      return (await resp.json()) as ReviewableQuestionDto[];
    } catch {
      return [];
    }
  }

  async reviewQuestion(uid: string, payload: QuestionReviewPatchDto): Promise<BackendQuestionDto> {
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/questions/${encodeURIComponent(uid)}/review`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
    if (!resp.ok) {
      const detail = await readApiErrorDetail(resp);
      throw new Error(`Falha ao revisar questão (HTTP ${resp.status}): ${detail}`);
    }
    return (await resp.json()) as BackendQuestionDto;
  }
}

export class InMemoryDocumentVaultGateway implements IDocumentVaultGateway {
  private docs: StoredPdfDocumentDto[] = [];
  private pairs: ExamAnswerPairDto[] = [];
  private pending: ReviewableQuestionDto[] = [];
  private seq = 1;

  async uploadDocuments(
    files: readonly File[],
    options: UploadPoolOptions = {}
  ): Promise<readonly StoredPdfDocumentDto[]> {
    const created: StoredPdfDocumentDto[] = [];
    for (let i = 0; i < files.length; i += 1) {
      const f = files[i]!;
      const isKey = /gab(arito)?/i.test(f.name);
      const doc: StoredPdfDocumentDto = {
        id: `doc-${this.seq++}`,
        filename: f.name,
        sha256: `sha-${this.seq}`,
        page_count: isKey ? 2 : 12,
        detected_kind: isKey ? "ANSWER_KEY" : "EXAM",
        extracted_header_summary: `Cabeçalho extraído de ${f.name}`,
        pair_id: null,
        status: "UPLOADED",
        created_at: new Date().toISOString(),
      };
      this.docs.push(doc);
      created.push(doc);
      options.onProgress?.({
        completed: i + 1,
        total: files.length,
        failed: 0,
        currentFile: f.name,
        percent: Math.round(((i + 1) / files.length) * 100),
      });
    }
    return created;
  }

  async listDocuments(): Promise<DocumentVaultListDto> {
    const byId = new Map(this.docs.map((d) => [d.id, d]));
    return {
      pairs: this.pairs.map((p) => ({
        ...p,
        exam_document: byId.get(p.exam_doc_id) ?? null,
        answer_key_document: p.answer_key_doc_id ? (byId.get(p.answer_key_doc_id) ?? null) : null,
      })),
      orphan_exams: this.docs.filter((d) => d.pair_id === null && d.detected_kind === "EXAM"),
      orphan_answer_keys: this.docs.filter(
        (d) => d.pair_id === null && d.detected_kind === "ANSWER_KEY"
      ),
      unknown_documents: this.docs.filter(
        (d) => d.pair_id === null && d.detected_kind === "UNKNOWN"
      ),
      all_documents: [...this.docs],
    };
  }

  async replaceDocument(docId: string, file: File): Promise<StoredPdfDocumentDto> {
    const idx = this.docs.findIndex((d) => d.id === docId);
    if (idx < 0) throw new Error("Documento não encontrado.");
    const updated: StoredPdfDocumentDto = { ...this.docs[idx]!, filename: file.name };
    this.docs[idx] = updated;
    return updated;
  }

  async deleteDocument(docId: string): Promise<void> {
    const target = this.docs.find((d) => d.id === docId);
    if (target?.pair_id) {
      await this.deletePair(target.pair_id);
    }
    this.docs = this.docs.filter((d) => d.id !== docId);
  }

  async autoMatch(): Promise<AutoMatchReportDto> {
    const exams = this.docs.filter((d) => d.pair_id === null && d.detected_kind === "EXAM");
    const keys = this.docs.filter((d) => d.pair_id === null && d.detected_kind === "ANSWER_KEY");
    const created: ExamAnswerPairDto[] = [];
    const count = Math.min(exams.length, keys.length);
    for (let i = 0; i < count; i += 1) {
      created.push(await this.createPair(exams[i]!.id, keys[i]!.id));
    }
    return {
      created_pairs: created,
      remaining_orphan_exams: exams.length - count,
      remaining_orphan_keys: keys.length - count,
    };
  }

  async createPair(examDocId: string, answerKeyDocId?: string | null): Promise<ExamAnswerPairDto> {
    const pairId = `pair-${this.seq++}`;
    const pair: ExamAnswerPairDto = {
      id: pairId,
      exam_doc_id: examDocId,
      answer_key_doc_id: answerKeyDocId ?? null,
      confidence_score: 0.95,
      match_reason: answerKeyDocId ? "Pareamento confirmado (IA + Heurística)" : "Sem gabarito",
      is_confirmed: true,
      created_at: new Date().toISOString(),
    };
    this.pairs.push(pair);
    this.docs = this.docs.map((d) =>
      d.id === examDocId || d.id === answerKeyDocId
        ? { ...d, pair_id: pairId, status: "PAIRED" }
        : d
    );
    return pair;
  }

  async deletePair(pairId: string): Promise<void> {
    this.pairs = this.pairs.filter((p) => p.id !== pairId);
    this.docs = this.docs.map((d) =>
      d.pair_id === pairId ? { ...d, pair_id: null, status: "UPLOADED" } : d
    );
  }

  async inspectCategories(
    pairId: string,
    _options?: { readonly force?: boolean }
  ): Promise<readonly ExamCategorySectionDto[]> {
    const sections: ExamCategorySectionDto[] = [
      { name: "Língua Portuguesa", start_question: 1, end_question: 10, question_count: 10 },
      { name: "Tecnologia da Informação", start_question: 11, end_question: 40, question_count: 30 },
    ];
    const now = new Date().toISOString();
    this.pairs = this.pairs.map((p) =>
      p.id === pairId
        ? { ...p, inspected_categories: sections, categories_inspected_at: now }
        : p
    );
    return sections;
  }

  async extractPair(
    pairId: string,
    payload: { selected_categories: readonly string[]; public_notice_id?: string }
  ): Promise<PairExtractionResultDto> {
    this.docs = this.docs.map((d) => (d.pair_id === pairId ? { ...d, status: "EXTRACTED" } : d));
    return {
      pair_id: pairId,
      exam_uid: `exam-${pairId}`,
      extracted_count: 2,
      labeled_count: 2,
      selected_categories: payload.selected_categories,
      questions: [],
    };
  }

  async generateDual(payload: DualGenerateRequestDto): Promise<readonly ReviewableQuestionDto[]> {
    const count = payload.count ?? 1;
    const generated: ReviewableQuestionDto[] = [];
    for (let i = 0; i < count; i += 1) {
      const uid = `gen-rev-${this.seq++}`;
      const isCustom = payload.mode === "CUSTOM_PROMPT";
      const item: ReviewableQuestionDto = {
        question: {
          uid,
          exam_uid: `generated-${payload.mode.toLowerCase()}`,
          original_number: i + 1,
          board: payload.banca ?? "FCC",
          year: 2026,
          organ: "IA Curadoria",
          role: "Analista",
          associated_text: null,
          statement: isCustom
            ? `Questão sob medida (${payload.prompt?.slice(0, 60) ?? "Prompt"}) com fórmula $x = 2 + 2$.`
            : `Questão alinhada ao tópico ${payload.topic_id ?? "Edital"} no estilo ${payload.banca ?? "FCC"}.`,
          alternatives: {
            A: "Alternativa A fundamentada no texto-base.",
            B: "Alternativa B com distrator por inversão conceitual.",
            C: "Alternativa C com generalização indevida.",
            D: "Alternativa D com restrição de escopo.",
            E: "Alternativa E fora do contexto normativo.",
          },
          answer: "A",
          status: "valida",
          assets: [],
          edital_topic_id: payload.topic_id ?? null,
          discipline: isCustom ? "Prompt Livre" : "Tópico do Edital",
          review_status: "PENDING_REVIEW",
        },
        evidence_quote: "Trecho literal de evidência extraído da fonte.",
        distractor_diagnostics: [
          { letter: "B", trap_type: "Inversão conceitual", explanation: "Inverte a causa e o efeito." },
          { letter: "C", trap_type: "Generalização", explanation: "Amplia regra restritiva." },
          { letter: "D", trap_type: "Restrição", explanation: "Restringe hipótese prevista em norma." },
          { letter: "E", trap_type: "Fuga ao escopo", explanation: "Mistura conceitos de outro domínio." },
        ],
        audit_report: {
          approved: true,
          blind_solver_passed: true,
          blind_solver_notes: "Blind Solver respondeu A com alta confiança (bate com o gabarito).",
          length_bias_detected: false,
          weak_distractor_letters: [],
        },
      };
      this.pending.push(item);
      generated.push(item);
    }
    return generated;
  }

  async listPendingReview(): Promise<readonly ReviewableQuestionDto[]> {
    return [...this.pending];
  }

  async reviewQuestion(uid: string, payload: QuestionReviewPatchDto): Promise<BackendQuestionDto> {
    const idx = this.pending.findIndex((p) => p.question.uid === uid);
    if (idx < 0) throw new Error("Questão pendente não encontrada.");
    const cur = this.pending[idx]!;
    const updatedQ = {
      ...cur.question,
      statement: payload.statement ?? cur.question.statement,
      alternatives: payload.alternatives ?? cur.question.alternatives,
      answer: payload.answer ?? cur.question.answer,
      review_status:
        payload.action === "APPROVE"
          ? ("APPROVED" as const)
          : payload.action === "DISCARD"
            ? ("DISCARDED" as const)
            : ("PENDING_REVIEW" as const),
    };
    if (payload.action === "EDIT") {
      this.pending[idx] = { ...cur, question: updatedQ };
    } else {
      this.pending = this.pending.filter((p) => p.question.uid !== uid);
    }
    return updatedQ;
  }
}
