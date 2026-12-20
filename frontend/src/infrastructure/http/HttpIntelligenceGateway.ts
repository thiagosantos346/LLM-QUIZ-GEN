// SPDX-License-Identifier: AGPL-3.0-only

import { resolveDefaultBaseUrl, resolveFetch } from "./apiClient";

export interface RestructureProgressEvent {
  readonly percent: number;
  readonly stage: string;
  readonly current: number;
  readonly total: number;
}

export interface BoardDnaProfileRequest {
  readonly board: string;
  readonly topic?: string | null;
  readonly use_llm?: boolean;
}

export interface QuestionXrayRequest {
  readonly question_uid?: string | null;
  readonly raw_text?: string | null;
  readonly board_hint?: string;
}

export interface ClassifyNoticeRequest {
  readonly board?: string | null;
  readonly batch_limit?: number;
  readonly force?: boolean;
}

export interface DiscoverySearchRequest {
  readonly mode: "fill_gaps" | "enrich" | "custom";
  readonly selected_topic_ids: readonly string[];
  readonly preferred_boards: readonly string[];
  readonly custom_query: string | null;
  readonly min_questions_per_topic?: number;
  readonly max_results?: number;
}

export interface IIntelligenceGateway {
  listBoardDnaBoards(): Promise<unknown[]>;
  listBoardDnaMethodologies(): Promise<unknown[]>;
  getBoardDnaProfile(req: BoardDnaProfileRequest): Promise<Record<string, unknown>>;
  analyzeQuestionDna(req: QuestionXrayRequest): Promise<Record<string, unknown>>;
  getNoticeGaps(noticeId: string): Promise<Record<string, unknown>>;
  streamDiscoverySearch(
    noticeId: string,
    req: DiscoverySearchRequest,
    onEvent: (evt: Record<string, unknown>) => void
  ): Promise<void>;
  getNoticeClassifications(
    noticeId: string,
    board?: string | null
  ): Promise<Record<string, unknown> | null>;
  classifyNoticeQuestions(
    noticeId: string,
    req: ClassifyNoticeRequest
  ): Promise<Record<string, unknown>>;
  streamRestructureNotice(
    noticeId: string,
    onProgress: (evt: RestructureProgressEvent) => void
  ): Promise<void>;
}

async function readNdjsonStream(
  resp: Response,
  onObject: (evt: Record<string, unknown>) => void
): Promise<void> {
  const reader = resp.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(trimmed) as Record<string, unknown>;
      } catch {
        continue;
      }
      onObject(parsed);
    }
  }
}

export class HttpIntelligenceGateway implements IIntelligenceGateway {
  private readonly baseUrl: string;
  private readonly customFetch?: typeof fetch;

  constructor(baseUrl: string = resolveDefaultBaseUrl(), fetchFn?: typeof fetch) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.customFetch = fetchFn;
  }

  private doFetch(input: string, init?: RequestInit): Promise<Response> {
    const fn = this.customFetch ?? resolveFetch();
    return fn(`${this.baseUrl}${input}`, init);
  }

  async listBoardDnaBoards(): Promise<unknown[]> {
    const resp = await this.doFetch("/api/v1/board-dna/boards");
    if (!resp.ok) return [];
    const data = await resp.json().catch(() => []);
    return Array.isArray(data) ? data : [];
  }

  async listBoardDnaMethodologies(): Promise<unknown[]> {
    const resp = await this.doFetch("/api/v1/board-dna/methodologies");
    if (!resp.ok) return [];
    const data = await resp.json().catch(() => []);
    return Array.isArray(data) ? data : [];
  }

  async getBoardDnaProfile(req: BoardDnaProfileRequest): Promise<Record<string, unknown>> {
    const resp = await this.doFetch("/api/v1/board-dna/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    const body = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
    if (!resp.ok) {
      throw new Error(String(body.detail ?? `Erro HTTP ${resp.status}`));
    }
    return body;
  }

  async analyzeQuestionDna(req: QuestionXrayRequest): Promise<Record<string, unknown>> {
    const resp = await this.doFetch("/api/v1/board-dna/analyze-question", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    const body = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
    if (!resp.ok) {
      throw new Error(String(body.detail ?? `Erro HTTP ${resp.status}`));
    }
    return body;
  }

  async getNoticeGaps(noticeId: string): Promise<Record<string, unknown>> {
    const resp = await this.doFetch(
      `/api/v1/discovery/notices/${encodeURIComponent(noticeId)}/gaps`
    );
    const body = (await resp.json().catch(() => ({}))) as Record<string, unknown>;
    if (!resp.ok) {
      throw new Error(String(body.detail ?? `Erro HTTP ${resp.status}`));
    }
    return body;
  }

  async streamDiscoverySearch(
    noticeId: string,
    req: DiscoverySearchRequest,
    onEvent: (evt: Record<string, unknown>) => void
  ): Promise<void> {
    const resp = await this.doFetch(
      `/api/v1/discovery/notices/${encodeURIComponent(noticeId)}/search?stream=true`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      }
    );
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string };
      throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
    }
    if (!resp.body) {
      throw new Error("Resposta sem stream de progresso.");
    }
    await readNdjsonStream(resp, onEvent);
  }

  async getNoticeClassifications(
    noticeId: string,
    board?: string | null
  ): Promise<Record<string, unknown> | null> {
    const qs = board ? `?board=${encodeURIComponent(board)}` : "";
    const resp = await this.doFetch(
      `/api/v1/public-notices/${encodeURIComponent(noticeId)}/classifications${qs}`
    );
    if (!resp.ok) return null;
    return (await resp.json().catch(() => null)) as Record<string, unknown> | null;
  }

  async classifyNoticeQuestions(
    noticeId: string,
    req: ClassifyNoticeRequest
  ): Promise<Record<string, unknown>> {
    const resp = await this.doFetch(
      `/api/v1/public-notices/${encodeURIComponent(noticeId)}/classify`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(req),
      }
    );
    const data = (await resp.json().catch(() => null)) as Record<string, unknown> | null;
    if (!resp.ok || !data) {
      throw new Error(String(data?.detail ?? `Falha HTTP ${resp.status} ao classificar com IA.`));
    }
    return data;
  }

  async streamRestructureNotice(
    noticeId: string,
    onProgress: (evt: RestructureProgressEvent) => void
  ): Promise<void> {
    const resp = await this.doFetch(
      `/api/v1/public-notices/${encodeURIComponent(noticeId)}/restructure?stream=true`,
      { method: "POST" }
    );
    if (!resp.ok) {
      const body = (await resp.json().catch(() => ({}))) as { detail?: string };
      throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
    }
    await readNdjsonStream(resp, (evt) => {
      onProgress({
        percent: Math.min(100, Math.max(0, Number(evt.percent ?? 0))),
        stage: String(evt.stage ?? "Estruturando com IA…"),
        current: Number(evt.current ?? 0),
        total: Number(evt.total ?? 0),
      });
    });
  }
}
