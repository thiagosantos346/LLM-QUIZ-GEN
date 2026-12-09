// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useState } from "react";
import { formatTopicLabel, type AttemptSummary } from "@/application";
import type { PublicNotice } from "@/domain";
import { useServices } from "../../composition/services";
import { useAsyncData } from "../../hooks/useAsyncData";
import { MaterialIcon } from "../shared/MaterialIcon";

const fmtDuration = (sec: number) => {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return m > 0 ? `${m}m ${String(s).padStart(2, "0")}s` : `${s}s`;
};

const barTone = (pct: number) =>
  pct >= 75 ? "bg-emerald-500" : pct >= 50 ? "bg-amber-500" : "bg-red-500";

function AttemptInspector({
  summary,
  onClose,
}: {
  summary: AttemptSummary;
  onClose: () => void;
}) {
  const wrong = summary.record.questionResults.filter((q) => !q.isCorrect);
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="inspect-attempt-title"
        className="max-h-[85vh] w-full max-w-2xl space-y-4 overflow-y-auto rounded-3xl bg-white p-6 shadow-xl"
      >
        <div className="flex items-center justify-between">
          <div>
            <h3 id="inspect-attempt-title" className="font-display text-lg font-bold text-slate-900">
              Raio-X do Simulado · {summary.editalTitle}
            </h3>
            <p className="text-xs text-slate-500">
              {new Date(summary.finishedAt).toLocaleDateString("pt-BR")} · {summary.board} · Nota{" "}
              {summary.accuracyPercentage}% ({summary.correctCount}/{summary.totalQuestions})
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar raio-x"
            className="rounded-full p-2 hover:bg-slate-100"
          >
            <MaterialIcon name="close" />
          </button>
        </div>

        <section aria-label="Desempenho por matéria na tentativa" className="space-y-2">
          <h4 className="font-display text-sm font-bold text-slate-800">Desempenho por Tópico</h4>
          <ul className="space-y-1.5">
            {summary.record.breakdownByTopic.map((t) => (
              <li key={t.topicId} className="space-y-1 rounded-xl bg-slate-50 p-2.5 text-xs">
                <div className="flex justify-between font-medium text-slate-700">
                  <span>{formatTopicLabel(t.topicTitle)}</span>
                  <span>
                    {t.correct}/{t.total} ({t.accuracyPercentage}%)
                  </span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full rounded-full ${barTone(t.accuracyPercentage)}`}
                    style={{ width: `${t.accuracyPercentage}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        </section>

        <section aria-label="Questões erradas na tentativa" className="space-y-2">
          <h4 className="font-display text-sm font-bold text-slate-800">
            Questões Erradas ({wrong.length})
          </h4>
          {wrong.length === 0 ? (
            <p className="text-xs text-emerald-700">Nenhum erro nesta tentativa!</p>
          ) : (
            <ul className="space-y-2">
              {wrong.map((w) => (
                <li key={w.questionId} className="rounded-2xl bg-red-50 p-3 text-xs text-red-900 ring-1 ring-red-200">
                  <p className="font-semibold">
                    {w.questionId} ({w.board}) · Marcada: {w.chosen ?? "—"} · Gabarito: {w.correct}
                  </p>
                  {w.cognitiveError && <p className="mt-1">Armadilha: <b>{w.cognitiveError}</b></p>}
                  {w.distractorRationale && <p className="text-red-800">{w.distractorRationale}</p>}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}

export interface AnalyticsTabProps {
  readonly notices: readonly PublicNotice[];
  readonly revision: number;
}

export function AnalyticsTab({ notices, revision }: AnalyticsTabProps) {
  const { analytics } = useServices();
  const [editalId, setEditalId] = useState<string>("");
  const [inspected, setInspected] = useState<AttemptSummary | null>(null);

  const load = useCallback(
    () => analytics.execute(editalId || undefined),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [analytics, editalId, revision]
  );
  const { data, loading } = useAsyncData(load);

  if (loading && !data) {
    return <p role="status" className="p-6 text-sm text-slate-500">Calculando estatísticas…</p>;
  }

  const stats = data;
  if (!stats) return null;

  const chrono = [...stats.attemptHistory].reverse();

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <div>
          <h3 className="font-display text-lg font-bold text-slate-900">Estatísticas & Desempenho</h3>
          <p className="text-xs text-slate-500">Evolução por simulado, domínio por eixo do edital e armadilhas cognitivas.</p>
        </div>
        <label className="flex items-center gap-2 text-xs font-medium text-slate-600">
          Filtrar por Edital
          <select
            aria-label="Filtrar estatísticas por edital"
            value={editalId}
            onChange={(e) => setEditalId(e.target.value)}
            className="rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-800 ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400"
          >
            <option value="">Visão Geral (Todos os Simulados)</option>
            {notices.map((n) => (
              <option key={n.id} value={n.id}>
                {n.title}
              </option>
            ))}
          </select>
        </label>
      </div>

      <section aria-label="Resumo geral" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
          <p className="text-xs text-slate-500">Simulados Realizados</p>
          <p data-testid="kpi-total-exams" className="mt-1 font-display text-2xl font-bold text-slate-900">
            {stats.totalExams}
          </p>
        </div>
        <div className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
          <p className="text-xs text-slate-500">Questões Resolvidas</p>
          <p data-testid="kpi-total-questions" className="mt-1 font-display text-2xl font-bold text-slate-900">
            {stats.totalQuestions}
          </p>
        </div>
        <div className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
          <p className="text-xs text-slate-500">Taxa Média de Acerto</p>
          <p data-testid="kpi-avg-accuracy" className="mt-1 font-display text-2xl font-bold text-indigo-700">
            {stats.averageAccuracy}%
          </p>
        </div>
        <div className="rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
          <p className="text-xs text-slate-500">Tempo Médio / Questão</p>
          <p data-testid="kpi-avg-time" className="mt-1 font-display text-2xl font-bold text-slate-900">
            {stats.averageSecondsPerQuestion}s
          </p>
        </div>
      </section>

      {chrono.length > 0 && (
        <section aria-label="Evolução por simulado" className="rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
          <h4 className="mb-3 font-display text-sm font-bold text-slate-800">Evolução por Simulado (%)</h4>
          <div className="flex h-36 items-end gap-3 overflow-x-auto pt-4">
            {chrono.map((a, idx) => (
              <div key={a.id} className="flex min-w-14 flex-1 flex-col items-center gap-1">
                <span className="font-mono text-xs font-semibold text-slate-700">{a.accuracyPercentage}%</span>
                <div className="flex h-24 w-full max-w-12 items-end overflow-hidden rounded-xl bg-slate-100">
                  <div
                    className={`w-full rounded-t-xl ${barTone(a.accuracyPercentage)}`}
                    style={{ height: `${Math.max(8, a.accuracyPercentage)}%` }}
                  />
                </div>
                <span className="text-[11px] text-slate-500">#{idx + 1}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-label="Desempenho por eixo do edital" className="space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
          <h4 className="font-display text-sm font-bold text-slate-800">Desempenho por Eixo / Tópico</h4>
          {stats.topicPerformance.length === 0 ? (
            <p className="text-xs text-slate-500">Nenhum tópico avaliado neste filtro.</p>
          ) : (
            <ul className="space-y-2.5">
              {stats.topicPerformance.map((t) => (
                <li key={t.topicId} className="space-y-1 text-xs">
                  <div className="flex justify-between gap-2">
                    <span className="font-medium text-slate-700">{formatTopicLabel(t.topicTitle)}</span>
                    <span className="shrink-0 font-mono font-semibold text-slate-700">
                      {t.correct}/{t.total} · {t.accuracyPercentage}%
                    </span>
                  </div>
                  <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full rounded-full ${barTone(t.accuracyPercentage)}`}
                      style={{ width: `${t.accuracyPercentage}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-label="Diagnóstico de armadilhas cognitivas" className="space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
          <h4 className="font-display text-sm font-bold text-slate-800">Armadilhas Cognitivas (Distratores)</h4>
          {stats.cognitiveTrapRanking.length === 0 ? (
            <p className="text-xs text-slate-500">Nenhum erro por distrator registrado neste filtro.</p>
          ) : (
            <ul className="space-y-2">
              {stats.cognitiveTrapRanking.map((trap) => (
                <li
                  key={trap.cognitiveError}
                  className="flex items-center justify-between rounded-2xl bg-amber-50 px-3 py-2 text-xs text-amber-950 ring-1 ring-amber-200"
                >
                  <span className="font-medium">{trap.cognitiveError}</span>
                  <span className="rounded-full bg-white px-2.5 py-0.5 font-mono font-bold text-amber-800">
                    {trap.count}x
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section aria-label="Histórico de simulados" className="space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <h4 className="font-display text-sm font-bold text-slate-800">Histórico de Simulados</h4>
        {stats.attemptHistory.length === 0 ? (
          <p className="text-xs text-slate-500">Nenhum simulado registrado ainda.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Data</th>
                  <th className="py-2 pr-3">Edital</th>
                  <th className="py-2 pr-3">Banca</th>
                  <th className="py-2 pr-3">Nota</th>
                  <th className="py-2 pr-3">Tempo</th>
                  <th className="py-2 text-right">Ação</th>
                </tr>
              </thead>
              <tbody>
                {stats.attemptHistory.map((a) => (
                  <tr key={a.id} className="border-b border-slate-100">
                    <td className="py-2.5 pr-3">{new Date(a.finishedAt).toLocaleDateString("pt-BR")}</td>
                    <td className="py-2.5 pr-3 font-medium text-slate-800">{a.editalTitle}</td>
                    <td className="py-2.5 pr-3">{a.board}</td>
                    <td className="py-2.5 pr-3 font-mono font-semibold">
                      {a.accuracyPercentage}% ({a.correctCount}/{a.totalQuestions})
                    </td>
                    <td className="py-2.5 pr-3 font-mono">{fmtDuration(a.durationSeconds)}</td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => setInspected(a)}
                        className="rounded-full px-3 py-1 font-medium text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50"
                      >
                        Inspecionar Simulado
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {inspected && <AttemptInspector summary={inspected} onClose={() => setInspected(null)} />}
    </div>
  );
}
