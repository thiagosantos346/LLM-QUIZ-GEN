// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";
import { formatTopicLabel, type ExamSession, type SessionItemResult, type SessionResult } from "@/application";
import type { AlternativeLetter } from "@/domain";
import { useServices } from "../../../composition/services";
import { MaterialIcon } from "../../shared/MaterialIcon";
import { RichContent } from "../../shared/RichContent";

const fmt = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

function FeedbackCard({ item }: { item: SessionItemResult }) {
  return (
    <div
      role="status"
      aria-label="Feedback da questão"
      className={`space-y-2 rounded-2xl p-4 text-sm ring-1 ${
        item.isCorrect ? "bg-emerald-50 text-emerald-950 ring-emerald-200" : "bg-red-50 text-red-950 ring-red-200"
      }`}
    >
      <p className="font-display font-bold">
        {item.isCorrect ? "Você acertou!" : "Você errou."} Gabarito: {item.correct}
      </p>
      {item.explanation && (
        <div>
          <b>Comentário: </b>
          <RichContent text={item.explanation} className="inline" />
        </div>
      )}
      {item.diagnosis && (
        <div role="note" className="rounded-xl bg-white p-3 text-sm ring-1 ring-red-200">
          <b>Diagnóstico do erro ({item.diagnosis.letter}): </b>
          {item.diagnosis.cognitiveError}.{" "}
          <RichContent text={item.diagnosis.rationale} className="inline" />
        </div>
      )}
    </div>
  );
}

function ExamReport({
  session,
  result,
  topicTitles,
  examLabel,
  onNewExam,
  onRestoreWorkspace,
}: {
  session: ExamSession;
  result: SessionResult;
  topicTitles: ReadonlyMap<string, string>;
  examLabel: string;
  onNewExam: () => void;
  onRestoreWorkspace: () => void;
}) {
  const { intelligence } = useServices();
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const totalPct = result.total > 0 ? Math.round((result.score / result.total) * 100) : 0;
  return (
    <section aria-label="Resultado do simulado" className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-3xl bg-indigo-600 p-6 text-white">
        <div className="space-y-1">
          <p className="text-sm opacity-80">Desempenho Geral</p>
          <p className="font-display text-4xl font-bold" data-testid="exam-score">
            {result.score}/{result.total}
          </p>
          {examLabel && (
            <p className="pt-1 text-xs text-indigo-100" data-testid="exam-report-label">
              {examLabel}
            </p>
          )}
        </div>
        <span
          data-testid="exam-percentage"
          className="flex shrink-0 items-center justify-center rounded-2xl bg-white/15 px-5 py-2.5 text-center font-display text-3xl font-bold text-white ring-1 ring-white/25"
        >
          {totalPct}%
        </span>
      </div>

      {result.topicStats.length > 0 && (
        <section aria-label="Desempenho por tópico" className="space-y-2 rounded-3xl bg-white p-5 ring-1 ring-slate-200">
          <h3 className="font-display text-sm font-bold text-slate-800">Desempenho por Tópico</h3>
          <ul className="grid gap-2 sm:grid-cols-2">
            {result.topicStats.map((t) => {
              const pct = Math.round((t.correct / t.total) * 100);
              return (
                <li key={t.topicId} className="flex items-center justify-between rounded-xl bg-slate-50 px-3 py-2 text-xs">
                  <span className="font-medium text-slate-700">{formatTopicLabel(t.topicId, topicTitles)}</span>
                  <span className="font-mono font-semibold text-indigo-700">
                    {t.correct}/{t.total} ({pct}%)
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {session.questions.map((q, i) => {
        const item = result.items[i]!;
        return (
          <article
            key={q.id}
            aria-label={`Gabarito comentado ${q.id}`}
            className={`space-y-2 rounded-3xl p-5 ring-1 ${
              item.isCorrect ? "bg-emerald-50 ring-emerald-200" : "bg-red-50 ring-red-200"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-display text-sm font-bold">
                Questão {i + 1} · {item.isCorrect ? "Acertou" : item.chosen ? "Errou" : "Em branco"}
              </h3>
              <button
                type="button"
                data-testid={`report-question-id-${q.id}`}
                title="Clique para copiar o label do simulado e o ID da questão"
                onClick={() => {
                  const payload = examLabel ? `${examLabel} - ${q.id}` : q.id;
                  const copy = async () => {
                    try {
                      if (navigator.clipboard?.writeText) {
                        await navigator.clipboard.writeText(payload);
                      } else {
                        throw new Error("Clipboard API unavailable");
                      }
                    } catch {
                      const ta = document.createElement("textarea");
                      ta.value = payload;
                      ta.style.position = "fixed";
                      ta.style.opacity = "0";
                      document.body.appendChild(ta);
                      ta.select();
                      document.execCommand("copy");
                      document.body.removeChild(ta);
                    }
                  };
                  void copy();
                  setCopiedId(q.id);
                  window.setTimeout(() => setCopiedId((cur) => (cur === q.id ? null : cur)), 1500);
                }}
                className={`inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-full px-3 py-0.5 text-left text-xs font-medium transition ${
                  copiedId === q.id
                    ? "bg-emerald-100 text-emerald-900 ring-1 ring-emerald-400"
                    : "bg-white/80 text-slate-700 ring-1 ring-slate-300 hover:bg-white"
                }`}
              >
                {examLabel && <span>{examLabel}</span>}
                {examLabel && <span className="text-slate-400">-</span>}
                <span className="font-mono font-semibold text-indigo-700">{q.id}</span>
              </button>
            </div>
            <RichContent text={q.statement.raw} className="text-sm" />
            <ul className="space-y-1.5 pt-1">
              {q.alternatives.items.map((a) => {
                const isCorrectAlt = a.letter === item.correct;
                const isChosenWrong = item.chosen === a.letter && !item.isCorrect;
                const isChosenCorrect = item.chosen === a.letter && item.isCorrect;
                return (
                  <li
                    key={a.letter}
                    className={`flex items-start gap-2 rounded-xl px-3 py-2 text-sm ring-1 ${
                      isCorrectAlt
                        ? "bg-emerald-100/90 text-emerald-950 ring-emerald-400"
                        : isChosenWrong
                        ? "bg-red-100/90 text-red-950 ring-red-400"
                        : "bg-white/80 text-slate-700 ring-slate-200"
                    }`}
                  >
                    <span className="shrink-0 font-display font-bold">{a.letter})</span>
                    <RichContent text={a.text.raw} className="min-w-0 flex-1" />
                    {isCorrectAlt && (
                      <span className="shrink-0 rounded-full bg-emerald-700 px-2 py-0.5 text-[11px] font-semibold text-white">
                        {isChosenCorrect ? "Acertou" : "Correta"}
                      </span>
                    )}
                    {isChosenWrong && (
                      <span className="shrink-0 rounded-full bg-red-600 px-2 py-0.5 text-[11px] font-semibold text-white">
                        Sua resposta
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
            <p className="text-xs text-slate-600">
              Sua resposta: <b>{item.chosen ?? "—"}</b> · Gabarito: <b>{item.correct}</b>
            </p>
            {item.explanation && (
              <div className="text-sm">
                <b>Comentário: </b>
                <RichContent text={item.explanation} className="inline" />
              </div>
            )}
            {item.diagnosis && (
              <div role="note" className="rounded-2xl bg-white p-3 text-sm ring-1 ring-red-200">
                <b>Diagnóstico do erro ({item.diagnosis.letter}): </b>
                {item.diagnosis.cognitiveError}.{" "}
                <RichContent text={item.diagnosis.rationale} className="inline" />
              </div>
            )}
          </article>
        );
      })}

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onNewExam}
          className="rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
        >
          Novo simulado
        </button>
        <button
          type="button"
          onClick={onRestoreWorkspace}
          className="rounded-full px-5 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
        >
          Restaurar Workspace
        </button>
      </div>
    </section>
  );
}

export function ActiveExamRunner({
  session,
  focusMode,
  topicTitles,
  examLabel,
  onToggleFocusMode,
  onFinished,
  onNewExam,
  onRestoreWorkspace,
}: {
  session: ExamSession;
  focusMode: boolean;
  topicTitles: ReadonlyMap<string, string>;
  examLabel: string;
  onToggleFocusMode: () => void;
  onFinished: (s: ExamSession, r: SessionResult) => void;
  onNewExam: () => void;
  onRestoreWorkspace: () => void;
}) {
  const [index, setIndex] = useState(0);
  const [, setTick] = useState(0);
  const [result, setResult] = useState<SessionResult | null>(null);
  const [remaining, setRemaining] = useState(session.remainingSeconds());
  const [paused, setPaused] = useState(session.isPaused);
  const { intelligence } = useServices();
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [strategyOpen, setStrategyOpen] = useState(false);
  const [boardStrategies, setBoardStrategies] = useState<
    Record<
      string,
      {
        readonly display_name: string;
        readonly writing_persona: string;
        readonly trap_patterns: readonly string[];
        readonly student_counter_strategy: readonly string[];
      }
    >
  >({});

  useEffect(() => {
    if (result || paused) return;
    const id = setInterval(() => {
      const r = session.remainingSeconds();
      setRemaining(r);
      if (r === 0) {
        const res = session.finish();
        setResult(res);
        onFinished(session, res);
      }
    }, 1000);
    return () => clearInterval(id);
  }, [session, result, paused, onFinished]);

  const currentQuestion = session.questions[index];
  const currentBoard = (currentQuestion?.board || "FGV").trim().toUpperCase();
  const activeStrategy = boardStrategies[currentBoard];

  useEffect(() => {
    if (result || !strategyOpen || boardStrategies[currentBoard]) return;
    let cancelled = false;
    void intelligence
      .getBoardDnaProfile({ board: currentBoard, use_llm: false })
      .then((data) => {
        if (!cancelled && data) {
          setBoardStrategies((prev) => ({
            ...prev,
            [currentBoard]: {
              display_name: String(data.display_name ?? currentBoard),
              writing_persona: String(data.writing_persona ?? ""),
              trap_patterns: Array.isArray(data.trap_patterns) ? data.trap_patterns : [],
              student_counter_strategy: Array.isArray(data.student_counter_strategy)
                ? data.student_counter_strategy
                : [],
            },
          }));
        }
      })
      .catch(() => {
        /* ignore offline */
      });
    return () => {
      cancelled = true;
    };
  }, [result, strategyOpen, currentBoard, boardStrategies, intelligence]);

  const rerender = () => setTick((t) => t + 1);

  if (result) {
    return (
      <ExamReport
        session={session}
        result={result}
        topicTitles={topicTitles}
        examLabel={examLabel}
        onNewExam={onNewExam}
        onRestoreWorkspace={onRestoreWorkspace}
      />
    );
  }

  const q = currentQuestion!;
  const chosen = session.answerOf(q.id);
  const struck = session.struckOf(q.id);
  const confirmed = session.isConfirmed(q.id);
  const feedback = session.getFeedback(q.id);

  const togglePause = () => {
    if (session.isPaused) session.resume();
    else session.pause();
    setPaused(session.isPaused);
  };

  const finishNow = () => {
    const res = session.finish();
    setResult(res);
    onFinished(session, res);
  };

  return (
    <section aria-label="Simulado em andamento" className="mx-auto max-w-4xl space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-white px-4 py-3 ring-1 ring-slate-200">
        <span className="text-sm font-medium text-slate-700">
          Questão {index + 1} de {session.questions.length}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <span role="timer" aria-label="Tempo restante" className="flex items-center gap-1 font-mono text-base font-semibold text-indigo-700">
            <MaterialIcon name="timer" /> {fmt(remaining)}
          </span>
          <button
            type="button"
            onClick={togglePause}
            className="flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
          >
            <MaterialIcon name={paused ? "play_arrow" : "pause"} className="text-base" />
            {paused ? "Retomar" : "Pausar"}
          </button>
          <button
            type="button"
            onClick={onToggleFocusMode}
            className="flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-medium text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50"
          >
            <MaterialIcon name={focusMode ? "close_fullscreen" : "fullscreen"} className="text-base" />
            {focusMode ? "Sair do Modo Foco" : "Modo Foco"}
          </button>
          <button
            type="button"
            onClick={finishNow}
            className="rounded-full bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            Finalizar simulado
          </button>
        </div>
      </div>

      <nav aria-label="Mapa de questões" className="flex flex-wrap gap-1.5">
        {session.questions.map((item, i) => {
          const answered = session.answerOf(item.id) !== null;
          const isConf = session.isConfirmed(item.id);
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setIndex(i)}
              aria-label={`Ir para questão ${i + 1}`}
              aria-current={i === index ? "step" : undefined}
              className={`size-8 rounded-full text-xs font-semibold transition ${
                i === index
                  ? "bg-indigo-600 text-white"
                  : isConf
                  ? "bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300"
                  : answered
                  ? "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200"
                  : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
              }`}
            >
              {i + 1}
            </button>
          );
        })}
      </nav>

      <article className="space-y-3 rounded-3xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-2.5 text-xs">
          <button
            type="button"
            data-testid="exam-session-label"
            title="Clique para copiar o label do simulado e o ID da questão"
            onClick={() => {
              const payload = `${examLabel} - ${q.id}`;
              const copy = async () => {
                try {
                  if (navigator.clipboard?.writeText) {
                    await navigator.clipboard.writeText(payload);
                  } else {
                    throw new Error("Clipboard API unavailable");
                  }
                } catch {
                  const ta = document.createElement("textarea");
                  ta.value = payload;
                  ta.style.position = "fixed";
                  ta.style.opacity = "0";
                  document.body.appendChild(ta);
                  ta.select();
                  document.execCommand("copy");
                  document.body.removeChild(ta);
                }
              };
              void copy();
              setCopiedId(q.id);
              window.setTimeout(() => setCopiedId((cur) => (cur === q.id ? null : cur)), 1500);
            }}
            className={`inline-flex max-w-full flex-wrap items-center gap-1.5 rounded-full px-3 py-1 text-left font-medium transition ${
              copiedId === q.id
                ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-300"
                : "bg-indigo-50 text-indigo-800 ring-1 ring-indigo-200/80 hover:bg-indigo-100/80"
            }`}
          >
            <MaterialIcon
              name={copiedId === q.id ? "check" : "content_copy"}
              className="shrink-0 text-[13px]"
            />
            <span>{examLabel}</span>
            <span className="opacity-50">-</span>
            <span data-testid="exam-question-id" className="font-mono font-semibold">
              {q.id}
            </span>
          </button>
          {q.discipline && (
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
              {q.discipline}
            </span>
          )}
          <button
            type="button"
            onClick={() => setStrategyOpen((v) => !v)}
            aria-expanded={strategyOpen}
            className={`ml-auto inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold transition ring-1 ${
              strategyOpen
                ? "bg-emerald-600 text-white ring-emerald-600"
                : "bg-emerald-50 text-emerald-800 ring-emerald-200 hover:bg-emerald-100"
            }`}
          >
            <MaterialIcon name="psychology" className="text-sm" />
            Estratégia {currentBoard}
          </button>
        </div>
        {strategyOpen && (
          <div
            role="note"
            aria-label={`Estratégia da banca ${currentBoard}`}
            className="space-y-2 rounded-2xl bg-emerald-50/70 p-3.5 text-xs text-emerald-950 ring-1 ring-emerald-200"
          >
            {activeStrategy ? (
              <>
                <p className="font-bold">
                  Como a {activeStrategy.display_name} cobra & como responder:
                </p>
                <p className="text-emerald-900">{activeStrategy.writing_persona}</p>
                {activeStrategy.student_counter_strategy.length > 0 && (
                  <ul className="list-disc space-y-0.5 pl-4 text-emerald-900">
                    {activeStrategy.student_counter_strategy.map((tip) => (
                      <li key={tip}>{tip}</li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <p className="text-emerald-800">Carregando estratégia da banca {currentBoard}…</p>
            )}
          </div>
        )}
        {q.associatedText && (
          <div className="rounded-2xl bg-slate-50 p-3 text-sm">
            <RichContent text={q.associatedText} />
          </div>
        )}
        <RichContent text={q.statement.raw} className="text-sm font-medium" />
        {q.images.map((img) => (
          // eslint-disable-next-line @next/next/no-img-element
          <img key={img.src} src={img.src} alt={img.alt} className="max-h-52 rounded-xl border border-slate-200" />
        ))}
        <ul className="space-y-1.5">
          {q.alternatives.items.map((a) => {
            const isStruck = struck.includes(a.letter);
            const letter: AlternativeLetter = a.letter;
            const locked = session.requiresConfirmation && confirmed;
            return (
              <li key={letter} className="flex items-stretch gap-2">
                <button
                  type="button"
                  disabled={locked}
                  aria-pressed={chosen === letter}
                  aria-label={`Marcar alternativa ${letter}`}
                  onClick={() => {
                    session.answer(q.id, letter);
                    rerender();
                  }}
                  className={`flex flex-1 gap-2 rounded-xl px-3 py-2 text-left text-sm ring-1 ${
                    chosen === letter ? "bg-indigo-50 ring-2 ring-indigo-500" : "bg-white ring-slate-200 hover:bg-slate-50"
                  } ${isStruck ? "text-slate-400 line-through" : ""} disabled:cursor-default`}
                >
                  <span className="font-display font-bold">{letter})</span>
                  <RichContent text={a.text.raw} className="min-w-0 flex-1" />
                </button>
                <button
                  type="button"
                  disabled={locked}
                  aria-pressed={isStruck}
                  aria-label={`Riscar alternativa ${letter}`}
                  onClick={() => {
                    session.toggleStrike(q.id, letter);
                    rerender();
                  }}
                  className="rounded-xl px-2 text-slate-500 ring-1 ring-slate-200 hover:bg-slate-50 disabled:opacity-40"
                >
                  <MaterialIcon name="format_strikethrough" />
                </button>
              </li>
            );
          })}
        </ul>

        {session.requiresConfirmation && !confirmed && (
          <div className="pt-2">
            <button
              type="button"
              disabled={!chosen}
              onClick={() => {
                session.confirmAnswer(q.id);
                rerender();
              }}
              className="rounded-full bg-emerald-600 px-5 py-2 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              Confirmar resposta
            </button>
          </div>
        )}

        {feedback && <FeedbackCard item={feedback} />}
      </article>

      <div className="flex items-center justify-between">
        <button
          type="button"
          disabled={index === 0}
          onClick={() => setIndex(index - 1)}
          className="rounded-full bg-white px-4 py-2 text-sm ring-1 ring-slate-300 disabled:opacity-40"
        >
          Anterior
        </button>
        {index === session.questions.length - 1 ? (
          <button
            type="button"
            onClick={finishNow}
            className="rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Finalizar
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setIndex(index + 1)}
            className="rounded-full bg-white px-4 py-2 text-sm ring-1 ring-slate-300 hover:bg-slate-50"
          >
            Próxima
          </button>
        )}
      </div>
    </section>
  );
}
