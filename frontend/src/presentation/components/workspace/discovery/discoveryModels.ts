// SPDX-License-Identifier: AGPL-3.0-only

import type { StoredPdfDocumentDto } from "@/infrastructure";

export type DiscoveryMode = "fill_gaps" | "enrich" | "custom";
export type GapStatusFilter = "ALL" | "GAP" | "LOW";

export interface TopicGapDto {
  readonly topic_id: string;
  readonly title: string;
  readonly parent_title: string | null;
  readonly question_count: number;
  readonly status: "GAP" | "LOW" | "COVERED";
}

export interface GapAxisGroup {
  readonly axisTitle: string;
  readonly totalInAxis: number;
  readonly gapCount: number;
  readonly lowCount: number;
  readonly items: readonly TopicGapDto[];
}

export interface NoticeGapReportDto {
  readonly notice_id: string;
  readonly notice_title: string;
  readonly total_topics: number;
  readonly gap_count: number;
  readonly low_count: number;
  readonly covered_count: number;
  readonly topics: readonly TopicGapDto[];
}

export interface DiscoveredCandidateDto {
  readonly external_id: string;
  readonly slug: string;
  readonly title: string;
  readonly organization: string;
  readonly year: number | null;
  readonly board: string;
  readonly page_url: string;
  readonly relevance_score: number;
  readonly relevance_reason: string;
  readonly target_topics: readonly string[];
  readonly already_in_vault: boolean;
}

export interface DiscoveryResultDto {
  readonly notice_id: string;
  readonly notice_title: string;
  readonly queries_executed: readonly string[];
  readonly candidates: readonly DiscoveredCandidateDto[];
  readonly model_used?: string | null;
}

export interface ImportFeedback {
  readonly status: "imported" | "error";
  readonly detail: string;
  readonly paired?: boolean;
}

export interface DiscoveryCacheEntry {
  readonly result: DiscoveryResultDto;
  readonly savedAt: string;
  readonly openedSlugs: Record<string, boolean>;
  readonly importStatusBySlug: Record<string, ImportFeedback>;
}

const DISCOVERY_CACHE_PREFIX = "llm-quiz-gen:mcp-discovery:v1:";

export function classifyExamAndKeyPair(
  docs: readonly StoredPdfDocumentDto[]
): { exam: StoredPdfDocumentDto; key: StoredPdfDocumentDto } | null {
  if (docs.length !== 2) return null;
  const [a, b] = docs as [StoredPdfDocumentDto, StoredPdfDocumentDto];
  if (a.detected_kind === "EXAM" && b.detected_kind === "ANSWER_KEY") return { exam: a, key: b };
  if (b.detected_kind === "EXAM" && a.detected_kind === "ANSWER_KEY") return { exam: b, key: a };
  const isKeyName = (name: string) => /gabarit|\bgab\b/i.test(name);
  if (isKeyName(a.filename) && !isKeyName(b.filename)) return { exam: b, key: a };
  if (isKeyName(b.filename) && !isKeyName(a.filename)) return { exam: a, key: b };
  if (a.page_count !== b.page_count) {
    return a.page_count > b.page_count ? { exam: a, key: b } : { exam: b, key: a };
  }
  return null;
}

export function groupGapTopicsByAxis(
  allTopics: readonly TopicGapDto[],
  gapTopics: readonly TopicGapDto[],
  gapFilter: GapStatusFilter,
  gapSearch: string
): readonly GapAxisGroup[] {
  const totalByAxis = new Map<string, number>();
  for (const t of allTopics) {
    const axis = (t.parent_title ?? t.title).trim();
    totalByAxis.set(axis, (totalByAxis.get(axis) ?? 0) + 1);
  }

  const q = gapSearch.trim().toLowerCase();
  const map = new Map<string, TopicGapDto[]>();
  for (const t of gapTopics) {
    if (gapFilter !== "ALL" && t.status !== gapFilter) continue;
    const axis = (t.parent_title ?? t.title).trim();
    if (q && !axis.toLowerCase().includes(q) && !t.title.toLowerCase().includes(q)) {
      continue;
    }
    const list = map.get(axis);
    if (list) list.push(t);
    else map.set(axis, [t]);
  }

  const groups: GapAxisGroup[] = [];
  for (const [axisTitle, items] of map.entries()) {
    const gapCount = items.filter((i) => i.status === "GAP").length;
    const lowCount = items.filter((i) => i.status === "LOW").length;
    const sortedItems = [...items].sort(
      (a, b) => a.question_count - b.question_count || a.title.localeCompare(b.title)
    );
    groups.push({
      axisTitle,
      totalInAxis: totalByAxis.get(axisTitle) ?? items.length,
      gapCount,
      lowCount,
      items: sortedItems,
    });
  }
  return groups.sort(
    (a, b) =>
      b.gapCount - a.gapCount ||
      b.items.length - a.items.length ||
      a.axisTitle.localeCompare(b.axisTitle)
  );
}

export function readDiscoveryCache(noticeId: string): DiscoveryCacheEntry | null {
  if (!noticeId || typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(`${DISCOVERY_CACHE_PREFIX}${noticeId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<DiscoveryCacheEntry>;
    if (!parsed.result || !Array.isArray(parsed.result.candidates)) return null;
    return {
      result: parsed.result,
      savedAt: typeof parsed.savedAt === "string" ? parsed.savedAt : "",
      openedSlugs:
        parsed.openedSlugs && typeof parsed.openedSlugs === "object" ? parsed.openedSlugs : {},
      importStatusBySlug:
        parsed.importStatusBySlug && typeof parsed.importStatusBySlug === "object"
          ? parsed.importStatusBySlug
          : {},
    };
  } catch {
    return null;
  }
}

export function writeDiscoveryCache(noticeId: string, entry: DiscoveryCacheEntry): void {
  if (!noticeId || typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${DISCOVERY_CACHE_PREFIX}${noticeId}`, JSON.stringify(entry));
  } catch {
    // Ignore storage quota errors
  }
}

export function formatSavedTimestamp(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}
