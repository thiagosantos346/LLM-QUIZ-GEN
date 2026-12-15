// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useState } from "react";
import type { PublicNotice } from "@/domain";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";

type DiscoveryMode = "fill_gaps" | "enrich" | "custom";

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
  readonly status: "imported" | "antibot_blocked" | "no_pdfs_found" | "error";
  readonly detail: string;
  readonly page_url?: string;
}

const BOARD_OPTIONS = ["FGV", "FCC", "CEBRASPE", "VUNESP", "IBFC", "FUMARC"] as const;

export interface ExamDiscoveryPanelProps {
  readonly notices: readonly PublicNotice[];
  readonly onImported: () => Promise<void> | void;
  readonly onNotify?: (kind: "success" | "error", message: string) => void;
}

export function ExamDiscoveryPanel({
  notices,
  onImported,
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

  const [searching, setSearching] = useState(false);
  const [searchProgress, setSearchProgress] = useState<{
    percent: number;
    stage: string;
  } | null>(null);
  const [result, setResult] = useState<DiscoveryResultDto | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [importingSlug, setImportingSlug] = useState<string | null>(null);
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
    setResult(null);
    void loadGaps(noticeId);
  }, [noticeId, loadGaps]);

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
              setResult({
                notice_id: String(evt.notice_id ?? noticeId),
                notice_title: String(evt.notice_title ?? ""),
                queries_executed: Array.isArray(evt.queries_executed)
                  ? (evt.queries_executed as string[])
                  : [],
                candidates: Array.isArray(evt.candidates)
                  ? (evt.candidates as DiscoveredCandidateDto[])
                  : [],
                model_used: typeof evt.model_used === "string" ? evt.model_used : null,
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

  const handleImport = async (exam: DiscoveredCandidateDto) => {
    setImportingSlug(exam.slug);
    setError(null);
    try {
      const resp = await fetch("/api/v1/discovery/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          external_id: exam.external_id,
          slug: exam.slug,
          title: exam.title,
          organization: exam.organization,
          year: exam.year,
          board: exam.board,
          page_url: exam.page_url,
        }),
      });
      const body = (await resp.json().catch(() => ({}))) as {
        status?: "imported" | "antibot_blocked" | "no_pdfs_found";
        imported_count?: number;
        detail?: string;
        page_url?: string;
      };
      if (!resp.ok) {
        throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
      }
      const status = body.status ?? "no_pdfs_found";
      setImportStatusBySlug((prev) => ({
        ...prev,
        [exam.slug]: {
          status,
          detail: body.detail ?? "",
          page_url: body.page_url ?? exam.page_url,
        },
      }));
      if (status === "imported" && (body.imported_count ?? 0) > 0) {
        onNotify?.("success", body.detail ?? "PDFs importados para o Cofre.");
        await onImported();
      } else {
        onNotify?.("error", body.detail ?? "Download automático indisponível; abra a página na PCI.");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao importar PDFs da prova.";
      setImportStatusBySlug((prev) => ({
        ...prev,
        [exam.slug]: { status: "error", detail: msg, page_url: exam.page_url },
      }));
      onNotify?.("error", msg);
    } finally {
      setImportingSlug(null);
    }
  };

  const handleManualUploadForExam = async (slug: string, fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setImportingSlug(slug);
    try {
      const uploaded = await vault.uploadDocuments(Array.from(fileList));
      setImportStatusBySlug((prev) => ({
        ...prev,
        [slug]: {
          status: "imported",
          detail: `${uploaded.length} PDF(s) enviado(s) ao Cofre com sucesso.`,
        },
      }));
      onNotify?.("success", `${uploaded.length} PDF(s) enviado(s) ao Cofre.`);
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

  if (notices.length === 0) {
    return (
      <div className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
        Cadastre primeiro um Edital em <strong>Editais</strong> para que a IA identifique lacunas e
        busque provas compatíveis no MCP da PCI Concursos.
      </div>
    );
  }

  const gapTopics = (gapReport?.topics ?? []).filter((t) => t.status !== "COVERED");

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
          <div className="space-y-2 rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700">
                {loadingGaps
                  ? "Analisando lacunas do edital…"
                  : gapTopics.length > 0
                    ? `Tópicos prioritários sem cobertura suficiente (${gapTopics.length})`
                    : "Todos os tópicos possuem ≥ 5 questões — você ainda pode enriquecer o banco!"}
              </span>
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
            {gapTopics.length > 0 && (
              <div className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto pr-1">
                {gapTopics.map((t) => {
                  const checked = selectedTopicIds.includes(t.topic_id);
                  return (
                    <label
                      key={t.topic_id}
                      className={`flex cursor-pointer items-center gap-1.5 rounded-xl px-2.5 py-1 text-[11px] ring-1 transition ${
                        checked
                          ? "bg-indigo-100 font-semibold text-indigo-900 ring-indigo-300"
                          : t.status === "GAP"
                            ? "bg-red-50/70 text-red-800 ring-red-200"
                            : "bg-amber-50/70 text-amber-900 ring-amber-200"
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleTopic(t.topic_id)}
                        className="accent-indigo-600"
                      />
                      <span className="max-w-[260px] truncate" title={t.title}>
                        {t.title}
                      </span>
                      <span className="font-mono text-[10px] opacity-80">({t.question_count}q)</span>
                    </label>
                  );
                })}
              </div>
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
            <div>
              <span className="font-bold text-slate-900">
                {result.candidates.length} prova(s) recomendada(s)
              </span>
              {result.model_used && (
                <span className="ml-2 text-slate-500">· ranqueadas por {result.model_used}</span>
              )}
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
                        <button
                          type="button"
                          disabled={isImporting || importingSlug !== null}
                          onClick={() => void handleImport(exam)}
                          className="inline-flex items-center gap-1 rounded-full bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <MaterialIcon name="cloud_download" className="text-sm" />
                          {isImporting ? "Importando…" : "Baixar p/ Cofre"}
                        </button>
                        <a
                          href={exam.page_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50"
                        >
                          <MaterialIcon name="open_in_new" className="text-sm" />
                          Abrir na PCI
                        </a>
                      </div>
                    </div>

                    {isImporting && (
                      <OperationProgressBar
                        label="Baixando prova e gabarito para o Cofre de PDFs…"
                        detail={exam.title}
                        tone="emerald"
                        expectedSeconds={10}
                      />
                    )}

                    {fb && (
                      <div
                        role="status"
                        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-[11px] ring-1 ${
                          fb.status === "imported"
                            ? "bg-emerald-50 text-emerald-900 ring-emerald-200"
                            : fb.status === "antibot_blocked"
                              ? "bg-amber-50 text-amber-900 ring-amber-200"
                              : "bg-red-50 text-red-800 ring-red-200"
                        }`}
                      >
                        <span className="min-w-0 flex-1">{fb.detail}</span>
                        {fb.status === "antibot_blocked" && (
                          <div className="flex shrink-0 flex-wrap items-center gap-2">
                            {fb.page_url && (
                              <a
                                href={fb.page_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="rounded-full bg-amber-100 px-2.5 py-1 font-semibold text-amber-950 hover:bg-amber-200"
                              >
                                1. Abrir na PCI →
                              </a>
                            )}
                            <label className="cursor-pointer rounded-full bg-indigo-600 px-2.5 py-1 font-semibold text-white hover:bg-indigo-700">
                              2. Enviar PDFs baixados
                              <input
                                type="file"
                                multiple
                                accept="application/pdf,.pdf"
                                className="sr-only"
                                onChange={(e) => {
                                  void handleManualUploadForExam(exam.slug, e.target.files);
                                  e.currentTarget.value = "";
                                }}
                              />
                            </label>
                          </div>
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
