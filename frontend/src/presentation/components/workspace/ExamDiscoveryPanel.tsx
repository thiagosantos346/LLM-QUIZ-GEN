// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { PublicNotice } from "@/domain";
import type { StoredPdfDocumentDto } from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";

type DiscoveryMode = "fill_gaps" | "enrich" | "custom";

type GapStatusFilter = "ALL" | "GAP" | "LOW";

interface GapAxisGroup {
  readonly axisTitle: string;
  readonly totalInAxis: number;
  readonly gapCount: number;
  readonly lowCount: number;
  readonly items: readonly TopicGapDto[];
}

interface TopicGapDto {
  readonly topic_id: string;
  readonly title: string;
  readonly parent_title: string | null;
  readonly question_count: number;
  readonly status: "GAP" | "LOW" | "COVERED";
}

interface NoticeGapReportDto {
  readonly notice_id: string;
  readonly notice_title: string;
  readonly total_topics: number;
  readonly gap_count: number;
  readonly low_count: number;
  readonly covered_count: number;
  readonly topics: readonly TopicGapDto[];
}

interface DiscoveredCandidateDto {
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

interface DiscoveryResultDto {
  readonly notice_id: string;
  readonly notice_title: string;
  readonly queries_executed: readonly string[];
  readonly candidates: readonly DiscoveredCandidateDto[];
  readonly model_used?: string | null;
}

interface ImportFeedback {
  readonly status: "imported" | "error";
  readonly detail: string;
  readonly paired?: boolean;
}

function classifyExamAndKeyPair(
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

interface DiscoveryCacheEntry {
  readonly result: DiscoveryResultDto;
  readonly savedAt: string;
  readonly openedSlugs: Record<string, boolean>;
  readonly importStatusBySlug: Record<string, ImportFeedback>;
}

const DISCOVERY_CACHE_PREFIX = "llm-quiz-gen:mcp-discovery:v1:";

function readDiscoveryCache(noticeId: string): DiscoveryCacheEntry | null {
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

function writeDiscoveryCache(noticeId: string, entry: DiscoveryCacheEntry): void {
  if (!noticeId || typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`${DISCOVERY_CACHE_PREFIX}${noticeId}`, JSON.stringify(entry));
  } catch {
    // Ignore storage quota errors
  }
}

function formatSavedTimestamp(iso: string): string {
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

const BOARD_OPTIONS = ["FGV", "FCC", "CEBRASPE", "VUNESP", "IBFC", "FUMARC"] as const;

export interface ExamDiscoveryPanelProps {
  readonly notices: readonly PublicNotice[];
  readonly onImported: () => Promise<void> | void;
  readonly onGoToPairs?: () => void;
  readonly onNotify?: (kind: "success" | "error", message: string) => void;
}

export function ExamDiscoveryPanel({
  notices,
  onImported,
  onGoToPairs,
  onNotify,
}: ExamDiscoveryPanelProps) {
  const { vault } = useServices();
  const [noticeId, setNoticeId] = useState<string>(notices[0]?.id ?? "");
  const [mode, setMode] = useState<DiscoveryMode>("fill_gaps");
  const [selectedBoards, setSelectedBoards] = useState<readonly string[]>(["FGV", "FCC"]);
  const [customQuery, setCustomQuery] = useState("");
  const [selectedTopicIds, setSelectedTopicIds] = useState<readonly string[]>([]);

  const [gapReport, setGapReport] = useState<NoticeGapReportDto | null>(null);
  const [loadingGaps, setLoadingGaps] = useState(false);
  const [gapFilter, setGapFilter] = useState<GapStatusFilter>("ALL");
  const [gapSearch, setGapSearch] = useState("");
  const [expandedAxes, setExpandedAxes] = useState<Record<string, boolean>>({});

  const [searching, setSearching] = useState(false);
  const [searchProgress, setSearchProgress] = useState<{
    percent: number;
    stage: string;
  } | null>(null);
  const [result, setResult] = useState<DiscoveryResultDto | null>(null);
  const [resultSavedAt, setResultSavedAt] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const [importingSlug, setImportingSlug] = useState<string | null>(null);
  const [openedSlugs, setOpenedSlugs] = useState<Record<string, boolean>>({});
  const [pendingDocBySlug, setPendingDocBySlug] = useState<Record<string, StoredPdfDocumentDto>>(
    {}
  );
  const [importStatusBySlug, setImportStatusBySlug] = useState<Record<string, ImportFeedback>>({});

  // Sync noticeId if notices list arrives asynchronously
  useEffect(() => {
    if (!noticeId && notices[0]?.id) {
      setNoticeId(notices[0].id);
    }
  }, [notices, noticeId]);

  const loadGaps = useCallback(async (id: string) => {
    if (!id) {
      setGapReport(null);
      return;
    }
    setLoadingGaps(true);
    setError(null);
    try {
      const resp = await fetch(`/api/v1/discovery/notices/${encodeURIComponent(id)}/gaps`);
      if (!resp.ok) {
        const body = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
      }
      const data = (await resp.json()) as NoticeGapReportDto;
      setGapReport(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao analisar lacunas do edital.");
      setGapReport(null);
    } finally {
      setLoadingGaps(false);
    }
  }, []);

  useEffect(() => {
    setSelectedTopicIds([]);
    setGapFilter("ALL");
    setGapSearch("");
    setExpandedAxes({});
    const cached = readDiscoveryCache(noticeId);
    if (cached) {
      setResult(cached.result);
      setResultSavedAt(cached.savedAt);
      setOpenedSlugs(cached.openedSlugs);
      setImportStatusBySlug(cached.importStatusBySlug);
    } else {
      setResult(null);
      setResultSavedAt("");
      setOpenedSlugs({});
      setImportStatusBySlug({});
    }
    void loadGaps(noticeId);
  }, [noticeId, loadGaps]);

  // Persist discovery result & per-card status whenever updated
  useEffect(() => {
    if (!noticeId || !result) return;
    writeDiscoveryCache(noticeId, {
      result,
      savedAt: resultSavedAt || new Date().toISOString(),
      openedSlugs,
      importStatusBySlug,
    });
  }, [noticeId, result, resultSavedAt, openedSlugs, importStatusBySlug]);

  const toggleBoard = (board: string) => {
    setSelectedBoards((prev) =>
      prev.includes(board) ? prev.filter((b) => b !== board) : [...prev, board]
    );
  };

  const toggleTopic = (topicId: string) => {
    setSelectedTopicIds((prev) =>
      prev.includes(topicId) ? prev.filter((id) => id !== topicId) : [...prev, topicId]
    );
  };

  const toggleAxisGroup = (group: GapAxisGroup) => {
    const ids = group.items.map((t) => t.topic_id);
    setSelectedTopicIds((prev) => {
      const allSelected = ids.every((id) => prev.includes(id));
      if (allSelected) {
        return prev.filter((id) => !ids.includes(id));
      }
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      return Array.from(next);
    });
  };

  const toggleAxisCollapse = (axisTitle: string) => {
    setExpandedAxes((prev) => ({ ...prev, [axisTitle]: !prev[axisTitle] }));
  };

  const handleSearch = async () => {
    if (!noticeId) return;
    if (mode === "custom" && !customQuery.trim()) {
      setError("Informe o tema ou cargo desejado para a busca personalizada.");
      return;
    }
    setSearching(true);
    setError(null);
    setResult(null);
    setSearchProgress({ percent: 5, stage: "Conectando ao motor IA + MCP da PCI Concursos…" });

    try {
      const resp = await fetch(
        `/api/v1/discovery/notices/${encodeURIComponent(noticeId)}/search?stream=true`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mode,
            selected_topic_ids: selectedTopicIds,
            preferred_boards: selectedBoards,
            custom_query: mode === "custom" ? customQuery.trim() : null,
            min_questions_per_topic: 5,
            max_results: 25,
          }),
        }
      );
      if (!resp.ok) {
        const body = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
      }

      const reader = resp.body?.getReader();
      if (!reader) {
        throw new Error("Resposta sem stream de progresso.");
      }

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
          try {
            const evt = JSON.parse(trimmed) as Record<string, unknown>;
            if (evt.event === "error") {
              throw new Error(String(evt.detail ?? "Falha na busca MCP."));
            }
            if (evt.event === "progress") {
              setSearchProgress({
                percent: Math.min(100, Math.max(0, Number(evt.percent ?? 0))),
                stage: String(evt.stage ?? "Consultando MCP…"),
              });
            } else if (evt.event === "done") {
              setSearchProgress({ percent: 100, stage: String(evt.stage ?? "Concluído") });
              const freshResult: DiscoveryResultDto = {
                notice_id: String(evt.notice_id ?? noticeId),
                notice_title: String(evt.notice_title ?? ""),
                queries_executed: Array.isArray(evt.queries_executed)
                  ? (evt.queries_executed as string[])
                  : [],
                candidates: Array.isArray(evt.candidates)
                  ? (evt.candidates as DiscoveredCandidateDto[])
                  : [],
                model_used: typeof evt.model_used === "string" ? evt.model_used : null,
              };
              const nowIso = new Date().toISOString();
              setResult(freshResult);
              setResultSavedAt(nowIso);
              writeDiscoveryCache(noticeId, {
                result: freshResult,
                savedAt: nowIso,
                openedSlugs,
                importStatusBySlug,
              });
            }
          } catch (parseErr) {
            if (parseErr instanceof Error && parseErr.message !== "Unexpected end of JSON input") {
              throw parseErr;
            }
          }
        }
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao buscar provas no MCP.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setSearching(false);
      setSearchProgress(null);
    }
  };

  const handleManualUploadForExam = async (slug: string, files: readonly File[]) => {
    if (files.length === 0) return;
    setImportingSlug(slug);
    try {
      const uploaded = await vault.uploadDocuments(files);
      let detail = "";
      let paired = false;

      // Combine with a previously uploaded single file on this same card if present
      const previousSingle = pendingDocBySlug[slug];
      const candidateDocs: readonly StoredPdfDocumentDto[] =
        uploaded.length === 1 && previousSingle && previousSingle.id !== uploaded[0]!.id
          ? [previousSingle, uploaded[0]!]
          : uploaded;

      const pairChoice = classifyExamAndKeyPair(candidateDocs);
      if (pairChoice) {
        await vault.createPair(pairChoice.exam.id, pairChoice.key.id);
        paired = true;
        setPendingDocBySlug((prev) => {
          const next = { ...prev };
          delete next[slug];
          return next;
        });
        detail = `Par reconhecido e criado em Pares Prontos: Prova (${pairChoice.exam.filename}) ↔ Gabarito (${pairChoice.key.filename}).`;
      } else if (uploaded.length === 1) {
        const doc = uploaded[0]!;
        setPendingDocBySlug((prev) => ({ ...prev, [slug]: doc }));
        const roleLabel =
          doc.detected_kind === "ANSWER_KEY"
            ? "Gabarito"
            : doc.detected_kind === "EXAM"
              ? "Prova"
              : "PDF";
        const missingLabel =
          doc.detected_kind === "ANSWER_KEY" ? "o caderno de prova" : "o gabarito";
        detail = `${roleLabel} reconhecido(a): ${doc.filename}. Envie agora ${missingLabel} neste mesmo card para parear automaticamente.`;
      } else {
        const matchReport = await vault.autoMatch();
        paired = matchReport.created_pairs.length > 0;
        const examCount = uploaded.filter((d) => d.detected_kind === "EXAM").length;
        const keyCount = uploaded.filter((d) => d.detected_kind === "ANSWER_KEY").length;
        detail = paired
          ? `${examCount} Prova(s) e ${keyCount} Gabarito(s) enviados · ${matchReport.created_pairs.length} par(es) criado(s) automaticamente em Pares Prontos.`
          : `${uploaded.length} PDF(s) enviado(s) (${examCount} prova(s), ${keyCount} gabarito(s)). Verifique em Pares Prontos ou Órfãos.`;
      }

      if (paired) {
        setResult((prev) =>
          prev
            ? {
                ...prev,
                candidates: prev.candidates.map((c) =>
                  c.slug === slug ? { ...c, already_in_vault: true } : c
                ),
              }
            : prev
        );
      }

      setImportStatusBySlug((prev) => ({
        ...prev,
        [slug]: { status: "imported", detail, paired },
      }));
      onNotify?.("success", detail);
      await onImported();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao enviar PDFs para o Cofre.";
      setImportStatusBySlug((prev) => ({
        ...prev,
        [slug]: { status: "error", detail: msg },
      }));
      onNotify?.("error", msg);
    } finally {
      setImportingSlug(null);
    }
  };

  const gapTopics = useMemo(
    () => (gapReport?.topics ?? []).filter((t) => t.status !== "COVERED"),
    [gapReport]
  );

  const groupedGaps = useMemo<readonly GapAxisGroup[]>(() => {
    const allTopics = gapReport?.topics ?? [];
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
  }, [gapReport, gapTopics, gapFilter, gapSearch]);

  const allExpanded =
    groupedGaps.length > 0 && groupedGaps.every((g) => Boolean(expandedAxes[g.axisTitle]));

  const toggleAllCollapse = () => {
    if (allExpanded) {
      setExpandedAxes({});
    } else {
      const next: Record<string, boolean> = {};
      for (const g of groupedGaps) next[g.axisTitle] = true;
      setExpandedAxes(next);
    }
  };

  if (notices.length === 0) {
    return (
      <div className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
        Cadastre primeiro um Edital em <strong>Editais</strong> para que a IA identifique lacunas e
        busque provas compatíveis no MCP da PCI Concursos.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <section className="space-y-4 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-sm font-bold text-slate-900">
              Busca Inteligente de Provas (IA + MCP PCI Concursos)
            </h3>
            <p className="text-xs text-slate-500">
              A IA analisa as lacunas do seu edital, planeja buscas estratégicas no servidor MCP da
              PCI Concursos e ranqueia as provas mais úteis para enriquecer o banco.
            </p>
          </div>
          {gapReport && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
              <span className="rounded-full bg-red-50 px-2.5 py-0.5 text-red-700 ring-1 ring-red-200">
                {gapReport.gap_count} lacuna(s) (0q)
              </span>
              <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-amber-800 ring-1 ring-amber-200">
                {gapReport.low_count} baixa cobertura
              </span>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-emerald-800 ring-1 ring-emerald-200">
                {gapReport.covered_count} coberto(s)
              </span>
            </div>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Edital-alvo
            <select
              aria-label="Edital para busca de provas"
              value={noticeId}
              onChange={(e) => setNoticeId(e.target.value)}
              className="w-full rounded-xl bg-slate-50 px-3 py-2 text-xs ring-1 ring-slate-200"
            >
              {notices.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.title}
                </option>
              ))}
            </select>
          </label>

          <div className="space-y-1 text-xs font-medium text-slate-600">
            <span>Objetivo da busca</span>
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { id: "fill_gaps", label: "Cobrir Lacunas" },
                  { id: "enrich", label: "Enriquecer Edital" },
                  { id: "custom", label: "Busca Personalizada" },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setMode(m.id)}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold transition ${
                    mode === m.id
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="space-y-1.5">
          <p className="text-xs font-medium text-slate-600">Bancas preferidas (opcional)</p>
          <div className="flex flex-wrap gap-1.5">
            {BOARD_OPTIONS.map((b) => {
              const active = selectedBoards.includes(b);
              return (
                <button
                  key={b}
                  type="button"
                  onClick={() => toggleBoard(b)}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ring-1 transition ${
                    active
                      ? "bg-indigo-100 text-indigo-800 ring-indigo-300"
                      : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {b}
                </button>
              );
            })}
          </div>
        </div>

        {mode === "custom" ? (
          <label className="block space-y-1 text-xs font-medium text-slate-600">
            Cargo, órgão ou foco desejado
            <input
              type="text"
              value={customQuery}
              onChange={(e) => setCustomQuery(e.target.value)}
              placeholder="Ex.: FGV Analista Controle Externo Tecnologia da Informação"
              className="w-full rounded-xl bg-slate-50 px-3 py-2 text-xs ring-1 ring-slate-200"
            />
          </label>
        ) : (
          <div className="space-y-2.5 rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-slate-800">
                  {loadingGaps
                    ? "Analisando lacunas do edital…"
                    : gapTopics.length > 0
                      ? `Tópicos prioritários sem cobertura suficiente (${gapTopics.length} em ${groupedGaps.length} eixo(s))`
                      : "Todos os tópicos possuem ≥ 5 questões — você ainda pode enriquecer o banco!"}
                </span>
              </div>
              <div className="flex items-center gap-3">
                {groupedGaps.length > 1 && (
                  <button
                    type="button"
                    onClick={toggleAllCollapse}
                    className="text-[11px] font-medium text-slate-600 hover:text-indigo-700 hover:underline"
                  >
                    {allExpanded ? "Recolher eixos" : "Expandir eixos"}
                  </button>
                )}
                {selectedTopicIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedTopicIds([])}
                    className="text-[11px] font-semibold text-indigo-600 hover:underline"
                  >
                    Limpar seleção ({selectedTopicIds.length})
                  </button>
                )}
              </div>
            </div>

            {gapTopics.length > 0 && (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filtrar cobertura">
                    {(
                      [
                        { id: "ALL", label: `Todos (${gapTopics.length})` },
                        {
                          id: "GAP",
                          label: `Sem questões 0q (${gapTopics.filter((t) => t.status === "GAP").length})`,
                        },
                        {
                          id: "LOW",
                          label: `Baixa <5q (${gapTopics.filter((t) => t.status === "LOW").length})`,
                        },
                      ] as const
                    ).map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setGapFilter(f.id)}
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold transition ${
                          gapFilter === f.id
                            ? "bg-indigo-600 text-white"
                            : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100"
                        }`}
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                  <input
                    type="search"
                    aria-label="Filtrar eixo ou subtópico"
                    value={gapSearch}
                    onChange={(e) => setGapSearch(e.target.value)}
                    placeholder="Filtrar eixo ou subtópico…"
                    className="w-full rounded-xl bg-white px-2.5 py-1 text-[11px] text-slate-700 ring-1 ring-slate-200 placeholder:text-slate-400 focus:outline-none focus:ring-indigo-400 sm:w-56"
                  />
                </div>

                {groupedGaps.length === 0 ? (
                  <p className="rounded-xl bg-white px-3 py-3 text-center text-[11px] text-slate-500 ring-1 ring-slate-200">
                    Nenhum eixo ou subtópico corresponde ao filtro atual.
                  </p>
                ) : (
                  <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                    {groupedGaps.map((group) => {
                      const isExpanded =
                        gapSearch.trim().length > 0 || Boolean(expandedAxes[group.axisTitle]);
                      const isCollapsed = !isExpanded;
                      const selectedInGroup = group.items.filter((t) =>
                        selectedTopicIds.includes(t.topic_id)
                      ).length;
                      const allGroupSelected =
                        group.items.length > 0 && selectedInGroup === group.items.length;

                      return (
                        <div
                          key={group.axisTitle}
                          className="overflow-hidden rounded-xl bg-white ring-1 ring-slate-200"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-100/70 px-3 py-2">
                            <div className="flex min-w-0 flex-1 items-center gap-2">
                              <input
                                type="checkbox"
                                aria-label={`Selecionar todos os subtópicos de ${group.axisTitle}`}
                                checked={allGroupSelected}
                                ref={(el) => {
                                  if (el) {
                                    el.indeterminate =
                                      selectedInGroup > 0 && selectedInGroup < group.items.length;
                                  }
                                }}
                                onChange={() => toggleAxisGroup(group)}
                                className="shrink-0 accent-indigo-600"
                              />
                              <button
                                type="button"
                                onClick={() => toggleAxisCollapse(group.axisTitle)}
                                aria-expanded={!isCollapsed}
                                className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                              >
                                <MaterialIcon
                                  name={isCollapsed ? "chevron_right" : "expand_more"}
                                  className="shrink-0 text-base text-slate-500"
                                />
                                <span className="truncate text-xs font-bold text-slate-800" title={group.axisTitle}>
                                  {group.axisTitle}
                                </span>
                              </button>
                            </div>
                            <div className="flex shrink-0 flex-wrap items-center gap-1 text-[10px] font-semibold">
                              {group.gapCount > 0 && (
                                <span className="rounded-full bg-red-50 px-2 py-0.5 text-red-700 ring-1 ring-red-200">
                                  {group.gapCount} sem questões
                                </span>
                              )}
                              {group.lowCount > 0 && (
                                <span className="rounded-full bg-amber-50 px-2 py-0.5 text-amber-800 ring-1 ring-amber-200">
                                  {group.lowCount} baixa
                                </span>
                              )}
                              <span className="rounded-full bg-white px-2 py-0.5 text-slate-500 ring-1 ring-slate-200">
                                {group.items.length}/{group.totalInAxis} pendente(s)
                              </span>
                            </div>
                          </div>

                          {!isCollapsed && (
                            <ul className="divide-y divide-slate-100 border-t border-slate-100 pl-5">
                              {group.items.map((t) => {
                                const checked = selectedTopicIds.includes(t.topic_id);
                                return (
                                  <li key={t.topic_id}>
                                    <label
                                      className={`flex cursor-pointer items-start justify-between gap-2 px-3 py-1.5 text-[11px] transition ${
                                        checked
                                          ? "bg-indigo-50/70 font-semibold text-indigo-950"
                                          : "hover:bg-slate-50"
                                      }`}
                                    >
                                      <span className="flex min-w-0 items-start gap-2">
                                        <input
                                          type="checkbox"
                                          checked={checked}
                                          onChange={() => toggleTopic(t.topic_id)}
                                          className="mt-0.5 shrink-0 accent-indigo-600"
                                        />
                                        <span className="leading-snug text-slate-700">
                                          {t.title}
                                        </span>
                                      </span>
                                      <span
                                        className={`shrink-0 rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ring-1 ${
                                          t.status === "GAP"
                                            ? "bg-red-50 text-red-700 ring-red-200"
                                            : "bg-amber-50 text-amber-800 ring-amber-200"
                                        }`}
                                      >
                                        {t.question_count}q
                                      </span>
                                    </label>
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={searching || !noticeId}
            onClick={() => void handleSearch()}
            className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <MaterialIcon name="travel_explore" className="text-base" />
            {searching
              ? `Buscando ${searchProgress?.percent ?? 0}%…`
              : "Buscar Provas com IA (MCP PCI)"}
          </button>
          <span className="text-[11px] text-slate-500">
            Fonte: servidor MCP oficial da PCI Concursos (<code>pesquisar_provas</code>)
          </span>
        </div>

        {searching && searchProgress && (
          <OperationProgressBar
            label={searchProgress.stage}
            percent={searchProgress.percent}
            ariaLabel="Progresso da busca de provas via MCP"
          />
        )}

        {error && (
          <p
            role="alert"
            className="rounded-xl bg-red-50 px-3 py-2 text-xs font-medium text-red-700 ring-1 ring-red-200"
          >
            {error}
          </p>
        )}
      </section>

      {result && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-slate-50 px-4 py-2.5 text-xs ring-1 ring-slate-200">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-bold text-slate-900">
                {result.candidates.length} prova(s) recomendada(s)
              </span>
              {result.model_used && (
                <span className="text-slate-500">· ranqueadas por {result.model_used}</span>
              )}
              {resultSavedAt && (
                <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700 ring-1 ring-indigo-200/80">
                  Salvo em {formatSavedTimestamp(resultSavedAt)}
                </span>
              )}
              <button
                type="button"
                disabled={searching}
                onClick={() => void handleSearch()}
                className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50 disabled:opacity-50"
              >
                <MaterialIcon name="refresh" className="text-xs" />
                Atualizar busca
              </button>
            </div>
            {result.queries_executed.length > 0 && (
              <div className="flex flex-wrap items-center gap-1">
                <span className="text-[11px] text-slate-500">Consultas MCP:</span>
                {result.queries_executed.map((q) => (
                  <span
                    key={q}
                    className="rounded-full bg-white px-2 py-0.5 text-[10px] font-medium text-slate-700 ring-1 ring-slate-200"
                  >
                    {q}
                  </span>
                ))}
              </div>
            )}
          </div>

          {result.candidates.length > 0 && (
            <p className="rounded-xl bg-indigo-50/70 px-3.5 py-2 text-[11px] text-indigo-900 ring-1 ring-indigo-200/70">
              <strong>Como importar:</strong> o site da PCI Concursos exige verificação humana no
              navegador para liberar os PDFs. Clique em <strong>1. Baixar na PCI</strong> para
              salvar a prova e o gabarito e depois em <strong>2. Enviar PDFs ao Cofre</strong> no
              próprio card.
            </p>
          )}

          {result.candidates.length === 0 ? (
            <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
              Nenhuma prova encontrada no MCP para os filtros atuais. Tente ampliar as bancas ou
              usar a Busca Personalizada.
            </p>
          ) : (
            <div className="space-y-2.5">
              {result.candidates.map((exam) => {
                const isImporting = importingSlug === exam.slug;
                const fb = importStatusBySlug[exam.slug];
                return (
                  <article
                    key={exam.slug}
                    className="space-y-2 rounded-2xl bg-white p-4 text-xs shadow-sm ring-1 ring-slate-200"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="rounded-full bg-indigo-100 px-2 py-0.5 font-mono text-[11px] font-bold text-indigo-800">
                            {exam.relevance_score}% aderência
                          </span>
                          {exam.board && (
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 font-semibold text-slate-700">
                              {exam.board}
                            </span>
                          )}
                          {exam.year && (
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
                              {exam.year}
                            </span>
                          )}
                          {exam.organization && (
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
                              {exam.organization}
                            </span>
                          )}
                          {exam.already_in_vault && (
                            <span className="rounded-full bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-800">
                              Já no Cofre
                            </span>
                          )}
                        </div>
                        <h4 className="text-sm font-bold text-slate-900">{exam.title}</h4>
                        <p className="text-slate-600">{exam.relevance_reason}</p>
                        {exam.target_topics.length > 0 && (
                          <div className="flex flex-wrap gap-1 pt-0.5">
                            {exam.target_topics.map((topic) => (
                              <span
                                key={topic}
                                className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700"
                              >
                                {topic}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <a
                          href={exam.page_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={() =>
                            setOpenedSlugs((prev) => ({ ...prev, [exam.slug]: true }))
                          }
                          className={`inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                            openedSlugs[exam.slug]
                              ? "bg-slate-100 text-slate-700 ring-1 ring-slate-300 hover:bg-slate-200"
                              : "bg-indigo-600 text-white hover:bg-indigo-700"
                          }`}
                        >
                          <MaterialIcon name="open_in_new" className="text-sm" />
                          {openedSlugs[exam.slug] ? "1. Aberta na PCI ✓" : "1. Baixar na PCI"}
                        </a>
                        <label
                          className={`relative inline-flex cursor-pointer items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                            isImporting || importingSlug !== null
                              ? "pointer-events-none opacity-50"
                              : ""
                          } ${
                            fb?.paired
                              ? "bg-emerald-100 text-emerald-900 ring-1 ring-emerald-300 hover:bg-emerald-200"
                              : openedSlugs[exam.slug]
                                ? "bg-emerald-600 text-white hover:bg-emerald-700"
                                : "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-300 hover:bg-emerald-100"
                          }`}
                        >
                          <MaterialIcon
                            name={fb?.paired ? "check_circle" : "upload_file"}
                            className="text-sm"
                          />
                          <span>
                            {isImporting
                              ? "Enviando e pareando…"
                              : fb?.paired
                                ? "2. Pareado no Cofre ✓"
                                : "2. Enviar PDFs ao Cofre"}
                          </span>
                          <input
                            type="file"
                            multiple
                            accept="application/pdf,.pdf"
                            disabled={isImporting || importingSlug !== null}
                            className="hidden"
                            onChange={(e) => {
                              const picked = Array.from(e.target.files ?? []);
                              e.currentTarget.value = "";
                              void handleManualUploadForExam(exam.slug, picked);
                            }}
                          />
                        </label>
                      </div>
                    </div>

                    {isImporting && (
                      <OperationProgressBar
                        label="Enviando PDFs da prova e gabarito para o Cofre…"
                        detail={exam.title}
                        tone="emerald"
                        expectedSeconds={8}
                      />
                    )}

                    {fb && (
                      <div
                        role="status"
                        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-[11px] ring-1 ${
                          fb.status === "imported"
                            ? "bg-emerald-50 text-emerald-900 ring-emerald-200"
                            : "bg-red-50 text-red-800 ring-red-200"
                        }`}
                      >
                        <span>{fb.detail}</span>
                        {fb.paired && onGoToPairs && (
                          <button
                            type="button"
                            onClick={onGoToPairs}
                            className="shrink-0 rounded-full bg-emerald-600 px-2.5 py-1 text-[10px] font-semibold text-white hover:bg-emerald-700"
                          >
                            Ver em Pares Prontos →
                          </button>
                        )}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
