// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useState } from "react";
import type { PublicNotice } from "@/domain";
import type { StoredPdfDocumentDto } from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";
import { DiscoveryGapsTree } from "./discovery/DiscoveryGapsTree";
import {
  classifyExamAndKeyPair,
  formatSavedTimestamp,
  readDiscoveryCache,
  writeDiscoveryCache,
  type DiscoveredCandidateDto,
  type DiscoveryMode,
  type DiscoveryResultDto,
  type GapAxisGroup,
  type ImportFeedback,
  type NoticeGapReportDto,
} from "./discovery/discoveryModels";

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
  const { vault, intelligence } = useServices();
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
  const [resultSavedAt, setResultSavedAt] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const [importingSlug, setImportingSlug] = useState<string | null>(null);
  const [openedSlugs, setOpenedSlugs] = useState<Record<string, boolean>>({});
  const [pendingDocBySlug, setPendingDocBySlug] = useState<Record<string, StoredPdfDocumentDto>>(
    {}
  );
  const [importStatusBySlug, setImportStatusBySlug] = useState<Record<string, ImportFeedback>>({});

  useEffect(() => {
    if (!noticeId && notices[0]?.id) {
      setNoticeId(notices[0].id);
    }
  }, [notices, noticeId]);

  const loadGaps = useCallback(
    async (id: string) => {
      if (!id) {
        setGapReport(null);
        return;
      }
      setLoadingGaps(true);
      setError(null);
      try {
        const data = (await intelligence.getNoticeGaps(id)) as unknown as NoticeGapReportDto;
        setGapReport(data);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Falha ao analisar lacunas do edital.");
        setGapReport(null);
      } finally {
        setLoadingGaps(false);
      }
    },
    [intelligence]
  );

  useEffect(() => {
    setSelectedTopicIds([]);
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
      await intelligence.streamDiscoverySearch(
        noticeId,
        {
          mode,
          selected_topic_ids: selectedTopicIds,
          preferred_boards: selectedBoards,
          custom_query: mode === "custom" ? customQuery.trim() : null,
          min_questions_per_topic: 5,
          max_results: 25,
        },
        (evt) => {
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
        }
      );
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
          <DiscoveryGapsTree
            key={noticeId}
            allTopics={gapReport?.topics ?? []}
            loading={loadingGaps}
            selectedTopicIds={selectedTopicIds}
            onToggleTopic={toggleTopic}
            onToggleAxisGroup={toggleAxisGroup}
            onClearSelection={() => setSelectedTopicIds([])}
          />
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
