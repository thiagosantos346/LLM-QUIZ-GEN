// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";
import type { ExamSession, SessionResult } from "@/application";
import type { AlternativeLetter } from "@/domain";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { RichContent } from "../shared/RichContent";

const fmt = (s: number) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;

function Runner({ session, onExit }: { session: ExamSession; onExit: () => void }) {
  const [index, setIndex] = useState(0);
  const [, setTick] = useState(0);
  const [result, setResult] = useState<SessionResult | null>(null);
  const [remaining, setRemaining] = useState(session.remainingSeconds());

  useEffect(() => {
    if (result) return;
    const id = setInterval(() => {
      const r = session.remainingSeconds();
      setRemaining(r);
      if (r === 0) setResult(session.finish());
    }, 1000);
    return () => clearInterval(id);
  }, [session, result]);

  const rerender = () => setTick((t) => t + 1);

  if (result) {
    return (
      <section aria-label="Resultado do simulado" className="space-y-4">
        <div className="rounded-3xl bg-indigo-600 p-6 text-white">
          <p className="text-sm opacity-80">Resultado</p>
          <p className="font-display text-4xl font-bold" data-testid="exam-score">{result.score}/{result.total}</p>
        </div>
        {session.questions.map((q, i) => {
          const item = result.items[i]!;
          return (
            <article key={q.id} aria-label={`Gabarito comentado ${q.id}`}
              className={`space-y-2 rounded-3xl p-5 ring-1 ${item.isCorrect ? "bg-emerald-50 ring-emerald-200" : "bg-red-50 ring-red-200"}`}>
              <h3 className="font-display text-sm font-bold">Questão {i + 1} · {item.isCorrect ? "Acertou" : item.chosen ? "Errou" : "Em branco"}</h3>
              <RichContent text={q.statement.raw} className="text-sm" />
              <p className="text-sm">Sua resposta: <b>{item.chosen ?? "—"}</b> · Gabarito: <b>{item.correct}</b></p>
              {item.explanation && <div className="text-sm"><b>Comentário: </b><RichContent text={item.explanation} className="inline" /></div>}
              {item.diagnosis && (
                <div role="note" className="rounded-2xl bg-white p-3 text-sm ring-1 ring-red-200">
                  <b>Diagnóstico do erro ({item.diagnosis.letter}): </b>{item.diagnosis.cognitiveError}.{" "}
                  <RichContent text={item.diagnosis.rationale} className="inline" />
                </div>
              )}
            </article>
          );
        })}
        <button type="button" onClick={onExit} className="rounded-full px-4 py-2 text-sm font-medium ring-1 ring-slate-300 hover:bg-slate-50">Novo simulado</button>
      </section>
    );
  }

  const q = session.questions[index]!;
  const chosen = session.answerOf(q.id);
  const struck = session.struckOf(q.id);
  return (
    <section aria-label="Simulado em andamento" className="space-y-4">
      <div className="flex items-center justify-between rounded-2xl bg-white px-4 py-3 ring-1 ring-slate-200">
        <span className="text-sm text-slate-600">Questão {index + 1} de {session.questions.length}</span>
        <span role="timer" aria-label="Tempo restante" className="flex items-center gap-1 font-mono text-lg font-semibold text-indigo-700">
          <MaterialIcon name="timer" /> {fmt(remaining)}
        </span>
      </div>
      <article className="space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        {q.associatedText && <div className="rounded-2xl bg-slate-50 p-3 text-sm"><RichContent text={q.associatedText} /></div>}
        <RichContent text={q.statement.raw} className="text-sm font-medium" />
        {q.images.map((img) => (
          // eslint-disable-next-line @next/next/no-img-element
          <img key={img.src} src={img.src} alt={img.alt} className="max-h-52 rounded-xl border border-slate-200" />
        ))}
        <ul className="space-y-1.5">
          {q.alternatives.items.map((a) => {
            const isStruck = struck.includes(a.letter);
            const letter: AlternativeLetter = a.letter;
            return (
              <li key={letter} className="flex items-stretch gap-2">
                <button type="button" aria-pressed={chosen === letter} aria-label={`Marcar alternativa ${letter}`}
                  onClick={() => { session.answer(q.id, letter); rerender(); }}
                  className={`flex flex-1 gap-2 rounded-xl px-3 py-2 text-left text-sm ring-1 ${chosen === letter ? "bg-indigo-50 ring-2 ring-indigo-500" : "bg-white ring-slate-200 hover:bg-slate-50"} ${isStruck ? "text-slate-400 line-through" : ""}`}>
                  <span className="font-display font-bold">{letter})</span>
                  <RichContent text={a.text.raw} />
                </button>
                <button type="button" aria-pressed={isStruck} aria-label={`Riscar alternativa ${letter}`}
                  onClick={() => { session.toggleStrike(q.id, letter); rerender(); }}
                  className="rounded-xl px-2 text-slate-500 ring-1 ring-slate-200 hover:bg-slate-50">
                  <MaterialIcon name="format_strikethrough" />
                </button>
              </li>
            );
          })}
        </ul>
      </article>
      <div className="flex items-center justify-between">
        <div className="flex gap-2">
          <button type="button" disabled={index === 0} onClick={() => setIndex(index - 1)}
            className="rounded-full px-4 py-2 text-sm ring-1 ring-slate-300 disabled:opacity-40">Anterior</button>
          <button type="button" disabled={index === session.questions.length - 1} onClick={() => setIndex(index + 1)}
            className="rounded-full px-4 py-2 text-sm ring-1 ring-slate-300 disabled:opacity-40">Próxima</button>
        </div>
        <button type="button" onClick={() => setResult(session.finish())}
          className="rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700">Finalizar simulado</button>
      </div>
    </section>
  );
}

export interface ExamTabProps {
  readonly questionIds: readonly string[];
}

export function ExamTab({ questionIds }: ExamTabProps) {
  const { exam } = useServices();
  const [minutes, setMinutes] = useState(10);
  const [session, setSession] = useState<ExamSession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  if (session) return <Runner session={session} onExit={() => setSession(null)} />;

  const start = async () => {
    setError(null);
    setStarting(true);
    try {
      setSession(await exam.start({ questionIds, durationSeconds: minutes * 60 }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível iniciar.");
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-4 rounded-3xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
      <h3 className="font-display text-base font-bold text-slate-800">Executor de Simulado</h3>
      <p className="text-sm text-slate-600" data-testid="exam-count">
        {questionIds.length === 0
          ? "Marque “Incluir no simulado” nas questões do Explorador para montar sua prova."
          : `${questionIds.length} questão(ões) selecionada(s).`}
      </p>
      <label className="block max-w-40 space-y-1 text-xs font-medium text-slate-600">Duração (minutos)
        <input type="number" min={1} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}
          className="w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200" />
      </label>
      <button type="button" disabled={questionIds.length === 0 || starting} onClick={() => void start()}
        className="flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white disabled:opacity-50">
        <MaterialIcon name="play_arrow" /> Iniciar simulado
      </button>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    </div>
  );
}

