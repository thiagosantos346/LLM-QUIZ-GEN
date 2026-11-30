// SPDX-License-Identifier: AGPL-3.0-only

import { resolveDefaultBaseUrl } from "./apiClient";

export interface RagTopicQueryDto {
  readonly topic_id: string;
  readonly title: string;
  readonly keywords?: readonly string[];
  readonly parent_axis?: string;
}

export interface RagTopicAdherenceDto {
  readonly topic_id: string;
  readonly title: string;
  readonly score: number;
}

export interface RagMatchDto {
  readonly question_uid: string;
  readonly overall_score: number;
  readonly vector_score: number;
  readonly lexical_score: number;
  readonly matched_topics: readonly RagTopicAdherenceDto[];
  readonly is_pyramid_question: boolean;
}

/**
 * HTTP gateway to `/api/v1/rag/match-syllabus` with graceful `null` fallback when offline.
 */
export class HttpRagCuratorGateway {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
  }

  async matchSyllabus(
    topics: readonly RagTopicQueryDto[],
    options: { board?: string; year?: number; pyramidOnly?: boolean } = {}
  ): Promise<ReadonlyMap<string, RagMatchDto> | null> {
    if (topics.length === 0) return null;
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/rag/match-syllabus`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topics,
          board: options.board,
          year: options.year,
          apenas_piramide: options.pyramidOnly ?? false,
        }),
      });
      if (!resp.ok) return null;
      const items = (await resp.json()) as RagMatchDto[];
      return new Map(items.map((item) => [item.question_uid, item]));
    } catch {
      return null;
    }
  }
}
