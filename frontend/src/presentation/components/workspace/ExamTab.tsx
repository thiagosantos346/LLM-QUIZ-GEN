// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ExamSession, MockExamPlan, SessionResult } from "@/application";
import {
  ExamSessionConfig,
  type FeedbackMode,
  type PublicNotice,
  type SourceFilter,
  type SyllabusNode,
} from "@/domain";
import { useServices } from "../../composition/services";
import { useAsyncData } from "../../hooks/useAsyncData";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";
import { ActiveExamRunner } from "./exam/ActiveExamRunner";

const fieldCls = "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

const SOURCE_LABELS: Readonly<Record<SourceFilter, string>> = {
  all: "Reais + IA",
  real_only: "Só reais",
  generated_only: "Só IA",
};

function buildExamLabel(params: {
  noticeTitle?: string;
  selectionMode: "topics" | "syllabus_text";
  selectedTopicIds: readonly string[];
  rawSyllabusText: string;
  topicTitles: ReadonlyMap<string, string>;
  board: string;
  year: string;
  sourceFilter: SourceFilter;
  feedbackMode: FeedbackMode;
  actualCount: number;
}): string {
  const parts: string[] = [];
  if (params.noticeTitle) parts.push(params.noticeTitle);
  if (params.selectionMode === "syllabus_text" && params.rawSyllabusText.trim()) {
    const firstLine = params.rawSyllabusText.trim().split(/[\n;•]+/)[0]?.trim() ?? "Edital colado";
    parts.push(firstLine.length > 42 ? `${firstLine.slice(0, 42)}…` : firstLine);
  } else if (params.selectedTopicIds.length > 0) {
    const names = params.selectedTopicIds.map((id) => params.topicTitles.get(id) ?? id);
    const summary =
      names.length <= 2 ? names.join(", ") : `${names.slice(0, 2).join(", ")} (+${names.length - 2})`;
    parts.push(summary);
  } else {
    parts.push("Todos os tópicos");
  }
  parts.push(params.board ? `Banca: ${params.board}` : "Todas as bancas");
  if (params.year) parts.push(`Ano: ${params.year}`);
  parts.push(SOURCE_LABELS[params.sourceFilter]);
  parts.push(`${params.actualCount}q`);
  parts.push(params.feedbackMode === "immediate" ? "Treino ativo" : "Modo Prova");
  return parts.join(" · ");
}

function collectTitles(nodes: readonly SyllabusNode[]): ReadonlyMap<string, string> {
  const map = new Map<string, string>();
  const visit = (n: SyllabusNode) => {
    map.set(n.id, n.title);
    n.children.forEach(visit);
  };
  nodes.forEach(visit);
  return map;
}



export interface ExamTabProps {
  readonly focusMode: boolean;
  readonly onFocusModeChange: (focus: boolean) => void;
  readonly bankRevision: number;
  readonly notices: readonly PublicNotice[];
  readonly onAttemptRecorded: () => void;
}

export function ExamTab({
  focusMode,
  onFocusModeChange,
  bankRevision,
  notices,
  onAttemptRecorded,
}: ExamTabProps) {
  const { buildExam, exam, syllabus, questions, recordAttempt, intelligence } = useServices();
  const [selectedNoticeId, setSelectedNoticeId] = useState<string>("");
  const [selectionMode, setSelectionMode] = useState<"topics" | "syllabus_text">("topics");
  const [selectedTopics, setSelectedTopics] = useState<readonly string[]>([]);
  const [rawSyllabusText, setRawSyllabusText] = useState("");
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>("all");
  const [board, setBoard] = useState("");
  const [year, setYear] = useState("");
  const [questionCount, setQuestionCount] = useState(5);
  const [minutes, setMinutes] = useState(15);
  const [feedbackMode, setFeedbackMode] = useState<FeedbackMode>("end_of_exam");
  const [session, setSession] = useState<ExamSession | null>(null);
  const [activeExamLabel, setActiveExamLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [clsSummary, setClsSummary] = useState<{
    total: number;
    classified: number;
    matched: number;
    pending: number;
    map: ReadonlyMap<string, string | null>;
    modelUsed?: string;
  } | null>(null);
  const [classifying, setClassifying] = useState(false);
  const [clsError, setClsError] = useState<string | null>(null);
  const [expandedAxes, setExpandedAxes] = useState<ReadonlySet<string>>(() => new Set());

  const toggleExpandAxis = (id: string) =>
    setExpandedAxes((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const selectedNotice = useMemo(
    () => notices.find((n) => n.id === selectedNoticeId) ?? null,
    [notices, selectedNoticeId]
  );

  useEffect(() => {
    let cancelled = false;
    setClsError(null);
    if (!selectedNotice) {
      setClsSummary(null);
      return;
    }
    const noticeId = selectedNotice.id;
    const applyData = (data: Record<string, unknown>) => {
      const entries = Object.entries(
        ((data.classifications as Record<string, string | null> | undefined) ?? {})
      );
      setClsSummary({
        total: Number(data.total_questions ?? 0),
        classified: Number(data.classified_count ?? 0),
        matched: Number(data.matched_count ?? 0),
        pending: Number(data.pending_count ?? 0),
        map: new Map(entries),
        modelUsed: typeof data.model_used === "string" ? data.model_used : undefined,
      });
    };

    const loadAndAutoClassify = async () => {
      try {
        const data = await intelligence.getNoticeClassifications(noticeId, board || null);
        if (!data || cancelled) return;
        applyData(data);

        // Automatically classify ALL pending questions in smooth live batches (120/batch)
        let pendingCount = Number(data.pending_count ?? 0);
        if (pendingCount > 0) {
          setClassifying(true);
          try {
            while (!cancelled && pendingCount > 0) {
              let clsData: Record<string, unknown>;
              try {
                clsData = await intelligence.classifyNoticeQuestions(noticeId, {
                  board: board || null,
                  batch_limit: 120,
                  force: false,
                });
              } catch (err) {
                if (!cancelled) {
                  setClsError(
                    err instanceof Error ? err.message : "Falha ao classificar com IA."
                  );
                }
                break;
              }
              if (cancelled) break;
              applyData(clsData);
              const nextPending = Number(clsData.pending_count ?? 0);
              const newly = Number(clsData.newly_classified ?? 0);
              if (nextPending >= pendingCount && newly === 0) break;
              pendingCount = nextPending;
            }
          } finally {
            if (!cancelled) setClassifying(false);
          }
        }
      } catch {
        if (!cancelled) setClsSummary(null);
      }
    };

    void loadAndAutoClassify();
    return () => {
      cancelled = true;
    };
  }, [selectedNotice, board, bankRevision, intelligence]);

  const runLlmClassification = async (force = false) => {
    if (!selectedNotice) return;
    const noticeId = selectedNotice.id;
    setClassifying(true);
    setClsError(null);
    let isFirst = true;
    let remaining = force ? (clsSummary?.total ?? 1) : (clsSummary?.pending ?? 1);
    let retries = 0;
    try {
      while (remaining > 0) {
        let data: Record<string, unknown>;
        try {
          data = await intelligence.classifyNoticeQuestions(noticeId, {
            board: board || null,
            batch_limit: 120,
            force: force && isFirst,
          });
          isFirst = false;
        } catch (err) {
          isFirst = false;
          if (retries < 1) {
            retries += 1;
            continue;
          }
          throw err;
        }
        retries = 0;
        const entries = Object.entries(
          (data.classifications ?? {}) as Record<string, string | null>
        );
        const nextPending = Number(data.pending_count ?? 0);
        const newly = Number(data.newly_classified ?? 0);
        setClsSummary({
          total: Number(data.total_questions ?? 0),
          classified: Number(data.classified_count ?? 0),
          matched: Number(data.matched_count ?? 0),
          pending: nextPending,
          map: new Map(entries),
          modelUsed: typeof data.model_used === "string" ? data.model_used : undefined,
        });
        if (nextPending >= remaining && newly === 0) break;
        remaining = nextPending;
      }
    } catch (e) {
      setClsError(e instanceof Error ? e.message : "Erro ao classificar com IA.");
    } finally {
      setClassifying(false);
    }
  };

  const llmMap = clsSummary && clsSummary.classified > 0 ? clsSummary.map : undefined;

  const loadMeta = useCallback(async () => {
    const noticeNodes = selectedNotice?.extractedNodes;
    const [defaultTree, all, counts] = await Promise.all([
      syllabus.getTree(),
      questions.list(),
      buildExam.topicCounts(
        {
          sourceFilter,
          board: board || undefined,
          year: year ? Number(year) : undefined,
        },
        noticeNodes,
        llmMap
      ),
    ]);
    return {
      tree: noticeNodes ?? defaultTree,
      counts,
      boards: [...new Set(all.map((q) => q.board))],
      years: [...new Set(all.map((q) => q.year))].sort((a, b) => b - a),
      rev: bankRevision,
    };
  }, [syllabus, questions, buildExam, sourceFilter, board, year, bankRevision, selectedNotice, llmMap]);

  const meta = useAsyncData(loadMeta);
  const topicTitles = useMemo(() => {
    const allNodes = [
      ...(meta.data?.tree ?? []),
      ...notices.flatMap((n) => n.extractedNodes),
    ];
    return collectTitles(allNodes);
  }, [meta.data?.tree, notices]);

  const config = useMemo(
    () =>
      ExamSessionConfig.create({
        questionCount: Math.max(1, questionCount || 1),
        feedbackMode,
        sourceFilter,
        selectedTopicIds: selectionMode === "topics" ? selectedTopics : [],
        rawSyllabusText: selectionMode === "syllabus_text" ? rawSyllabusText : "",
        board: board || undefined,
        year: year ? Number(year) : undefined,
      }),
    [questionCount, feedbackMode, sourceFilter, selectionMode, selectedTopics, rawSyllabusText, board, year]
  );

  const loadPreview = useCallback(
    () => buildExam.preview(config, selectedNotice?.extractedNodes, llmMap),
    [buildExam, config, selectedNotice, llmMap]
  );
  const preview = useAsyncData(loadPreview);
  const plan: MockExamPlan | undefined = preview.data;

  const handleFinished = useCallback(
    (s: ExamSession, r: SessionResult) => {
      onFocusModeChange(false);
      void recordAttempt
        .execute({
          session: s,
          result: r,
          editalId: selectedNotice?.id,
          editalTitle: selectedNotice?.title,
          board: board || undefined,
          topicTitles,
        })
        .then(onAttemptRecorded);
    },
    [onFocusModeChange, recordAttempt, selectedNotice, board, topicTitles, onAttemptRecorded]
  );

  if (session) {
    return (
      <ActiveExamRunner
        session={session}
        focusMode={focusMode}
        topicTitles={topicTitles}
        examLabel={activeExamLabel}
        onToggleFocusMode={() => onFocusModeChange(!focusMode)}
        onFinished={handleFinished}
        onNewExam={() => {
          setSession(null);
          onFocusModeChange(false);
        }}
        onRestoreWorkspace={() => {
          setSession(null);
          onFocusModeChange(false);
        }}
      />
    );
  }

  const toggleTopic = (id: string) =>
    setSelectedTopics((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  const start = async () => {
    setError(null);
    setStarting(true);
    try {
      const built = await buildExam.execute(config, selectedNotice?.extractedNodes, llmMap);
      if (built.questions.length === 0) {
        setError("Nenhuma questão disponível para os critérios escolhidos.");
        return;
      }
      const started = await exam.start({
        questionIds: built.questions.map((q) => q.id),
        durationSeconds: Math.max(1, minutes) * 60,
        feedbackMode,
      });
      setActiveExamLabel(
        buildExamLabel({
          noticeTitle: selectedNotice?.title,
          selectionMode,
          selectedTopicIds: selectedTopics,
          rawSyllabusText,
          topicTitles,
          board,
          year,
          sourceFilter,
          feedbackMode,
          actualCount: built.questions.length,
        })
      );
      setSession(started);
      onFocusModeChange(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível iniciar o simulado.");
    } finally {
      setStarting(false);
    }
  };

  const renderTopicNodes = (nodes: readonly SyllabusNode[], depth = 0) => (
    <ul className={depth > 0 ? "ml-5 mt-1 space-y-0.5 border-l border-slate-200 pl-3" : "space-y-1"}>
      {nodes.map((node) => {
        const count = meta.data?.counts.get(node.id) ?? 0;
        const checked = selectedTopics.includes(node.id);
        const hasChildren = node.children.length > 0;
        const isExpanded = !selectedNotice || expandedAxes.has(node.id);
        return (
          <li key={node.id}>
            <div className="flex items-center gap-1 rounded-lg px-1.5 py-1 hover:bg-slate-50">
              {selectedNotice && hasChildren ? (
                <button
                  type="button"
                  onClick={() => toggleExpandAxis(node.id)}
                  aria-expanded={isExpanded}
                  aria-label={`${isExpanded ? "Recolher" : "Expandir"} subtópicos de ${node.title}`}
                  className="flex size-6 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
                >
                  <MaterialIcon name={isExpanded ? "expand_more" : "chevron_right"} className="text-base" />
                </button>
              ) : selectedNotice && depth === 0 ? (
                <span className="size-6 shrink-0" aria-hidden="true" />
              ) : null}
              <label className="flex min-w-0 flex-1 cursor-pointer items-center justify-between gap-2 text-sm">
                <span className="flex min-w-0 items-center gap-2 text-slate-700">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleTopic(node.id)}
                    className="shrink-0 accent-indigo-600"
                  />
                  <span className={depth === 0 ? "font-medium text-slate-800" : "text-xs text-slate-600"}>
                    {node.title}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {selectedNotice && hasChildren && (
                    <span className="hidden rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700 sm:inline">
                      {node.children.length} subtópicos
                    </span>
                  )}
                  <span
                    className={`rounded-full px-2 py-0.5 font-mono text-xs ${
                      count > 0 ? "bg-slate-100 text-slate-700" : "bg-slate-50 text-slate-400"
                    }`}
                  >
                    {count}
                  </span>
                </span>
              </label>
            </div>
            {hasChildren && isExpanded && renderTopicNodes(node.children, depth + 1)}
          </li>
        );
      })}
    </ul>
  );

  const availableCount = plan?.availableCount ?? 0;

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <section aria-label="Configurador de Simulado" className="space-y-5 rounded-3xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-display text-lg font-bold text-slate-900">Configurador de Simulado</h3>
            <p className="text-xs text-slate-500">Monte sua prova a partir do Banco de Questões Disponíveis.</p>
          </div>
          <span data-testid="available-questions-badge" className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
            Disponíveis: {availableCount}
          </span>
        </div>

        <label className="block space-y-1 text-xs font-medium text-slate-600">
          Vincular ao Edital
          <select
            aria-label="Vincular ao Edital"
            className={fieldCls}
            value={selectedNoticeId}
            onChange={(e) => {
              setSelectedNoticeId(e.target.value);
              setSelectedTopics([]);
              setExpandedAxes(new Set());
            }}
          >
            <option value="">Nenhum / Estudo Livre</option>
            {notices.map((n) => (
              <option key={n.id} value={n.id}>
                {n.title}
              </option>
            ))}
          </select>
        </label>

        {selectedNotice && !classifying && !clsError && clsSummary && clsSummary.pending === 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-slate-50/80 px-4 py-2 text-xs text-slate-600">
            <span>
              Classificação por IA concluída ({clsSummary.matched} de {clsSummary.total} questões compatíveis com este edital)
            </span>
            <button
              type="button"
              onClick={() => void runLlmClassification(true)}
              className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-[11px] font-semibold text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50"
            >
              <MaterialIcon name="refresh" className="text-sm" />
              Reclassificar subtópicos
            </button>
          </div>
        )}

        {selectedNotice && (classifying || clsError || (clsSummary && clsSummary.pending > 0)) && (() => {
          const total = clsSummary?.total ?? 0;
          const classified = clsSummary?.classified ?? 0;
          const matched = clsSummary?.matched ?? 0;
          const pending = clsSummary?.pending ?? 0;
          const pct = total > 0 ? Math.min(100, Math.round((classified / total) * 100)) : 0;
          return (
            <div className="space-y-2 rounded-2xl border border-indigo-200/80 bg-indigo-50/60 px-4 py-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-indigo-900">
                  {classifying
                    ? `Classificando banco com IA… ${pct}%`
                    : `Classificação por IA (${pct}% concluída)`}
                  {clsSummary?.modelUsed ? ` · ${clsSummary.modelUsed}` : ""}
                </p>
                <span className="font-mono text-[11px] font-semibold text-indigo-700">
                  {classified}/{total} analisadas · {matched} deste edital
                  {pending > 0 ? ` · faltam ${pending}` : ""}
                </span>
              </div>
              <div
                role="progressbar"
                aria-valuenow={pct}
                aria-valuemin={0}
                aria-valuemax={100}
                className="h-2 w-full overflow-hidden rounded-full bg-indigo-100"
              >
                <div
                  className={`h-full rounded-full bg-indigo-600 transition-all duration-300 ${
                    classifying ? "animate-pulse" : ""
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
              {clsError && <p className="text-[11px] font-medium text-red-700">{clsError}</p>}
              {!classifying && pending > 0 && (
                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => void runLlmClassification(false)}
                    className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    <MaterialIcon name="auto_awesome" className="text-sm" />
                    Continuar classificação ({pending} restantes)
                  </button>
                </div>
              )}
            </div>
          );
        })()}

        <div className="space-y-3">
          <div className="flex gap-2" role="group" aria-label="Modo de seleção de conteúdo">
            <button
              type="button"
              aria-pressed={selectionMode === "topics"}
              onClick={() => setSelectionMode("topics")}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold ${
                selectionMode === "topics" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Por Tópicos do Banco
            </button>
            <button
              type="button"
              aria-pressed={selectionMode === "syllabus_text"}
              onClick={() => setSelectionMode("syllabus_text")}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold ${
                selectionMode === "syllabus_text" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Colar Texto do Edital
            </button>
          </div>

          {selectionMode === "topics" ? (
            <div className="rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
              {renderTopicNodes(meta.data?.tree ?? [])}
            </div>
          ) : (
            <div className="space-y-2">
              <label className="block text-xs font-medium text-slate-600">
                Cole os tópicos do edital (um por linha ou separados por ponto e vírgula)
                <textarea
                  rows={4}
                  value={rawSyllabusText}
                  onChange={(e) => setRawSyllabusText(e.target.value)}
                  placeholder="Ex.: Atos Administrativos; Licitações e Contratos (Lei 14.133); Probabilidade"
                  className={`${fieldCls} mt-1`}
                />
              </label>
              {plan && plan.coverage !== null && (
                <p data-testid="syllabus-coverage" className="text-xs text-indigo-700">
                  Cobertura do edital: <b>{Math.round(plan.coverage * 100)}%</b> · {plan.matchedTopicIds.length} tópico(s) identificado(s)
                </p>
              )}
            </div>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Origem
            <select aria-label="Origem das questões" className={fieldCls} value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value as SourceFilter)}>
              <option value="all">Misto</option>
              <option value="real_only">Somente Reais de Concurso</option>
              <option value="generated_only">Somente Geradas (Auditadas)</option>
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Banca
            <select aria-label="Banca do simulado" className={fieldCls} value={board} onChange={(e) => setBoard(e.target.value)}>
              <option value="">Todas</option>
              {(meta.data?.boards ?? []).map((b) => <option key={b} value={b}>{b}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Ano
            <select aria-label="Ano do simulado" className={fieldCls} value={year} onChange={(e) => setYear(e.target.value)}>
              <option value="">Todos</option>
              {(meta.data?.years ?? []).map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Quantidade
            <input type="number" min={1} max={Math.max(1, availableCount)} value={questionCount}
              onChange={(e) => setQuestionCount(Number(e.target.value))} className={fieldCls} />
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Duração (min)
            <input type="number" min={1} value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))} className={fieldCls} />
          </label>
        </div>

        <fieldset className="space-y-2">
          <legend className="text-xs font-medium text-slate-600">Modo de Feedback</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            <label className={`flex cursor-pointer items-start gap-2 rounded-2xl p-3 text-xs ring-1 ${
              feedbackMode === "immediate" ? "bg-indigo-50 ring-indigo-400" : "bg-slate-50 ring-slate-200"
            }`}>
              <input type="radio" name="feedbackMode" value="immediate" checked={feedbackMode === "immediate"}
                onChange={() => setFeedbackMode("immediate")} className="mt-0.5 accent-indigo-600" />
              <span>
                <strong className="block text-slate-800">Feedback Imediato (Treino Ativo)</strong>
                <span className="text-slate-500">Mostra gabarito e diagnóstico logo após confirmar cada questão.</span>
              </span>
            </label>
            <label className={`flex cursor-pointer items-start gap-2 rounded-2xl p-3 text-xs ring-1 ${
              feedbackMode === "end_of_exam" ? "bg-indigo-50 ring-indigo-400" : "bg-slate-50 ring-slate-200"
            }`}>
              <input type="radio" name="feedbackMode" value="end_of_exam" checked={feedbackMode === "end_of_exam"}
                onChange={() => setFeedbackMode("end_of_exam")} className="mt-0.5 accent-indigo-600" />
              <span>
                <strong className="block text-slate-800">Feedback Somente no Final (Modo Prova Real)</strong>
                <span className="text-slate-500">Permite revisar respostas e revela o resultado apenas ao finalizar.</span>
              </span>
            </label>
          </div>
        </fieldset>

        <button
          type="button"
          disabled={availableCount === 0 || starting}
          onClick={() => void start()}
          className="flex items-center gap-2 rounded-full bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          <MaterialIcon name="play_arrow" /> {starting ? "Preparando…" : "Iniciar Simulado (Modo Foco)"}
        </button>
        {starting && (
          <OperationProgressBar
            label="Montando simulado e selecionando questões…"
            detail={
              selectionMode === "syllabus_text"
                ? "Analisando aderência ao texto do edital informado"
                : `${questionCount} questão(ões) · ${selectedNotice?.title ?? "Estudo Livre"}`
            }
            expectedSeconds={6}
          />
        )}
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      </section>
    </div>
  );
}
