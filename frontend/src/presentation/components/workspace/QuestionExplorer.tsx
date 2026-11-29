// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import type { QuestionMatch } from "@/application";
import { MaterialIcon } from "../shared/MaterialIcon";
import { QuestionBody } from "../shared/QuestionBody";
import { STATUS_LABEL } from "../sources/SourcesPanel";

export interface QuestionExplorerProps {
  readonly matches: readonly QuestionMatch[];
  readonly loading: boolean;
  readonly selectedForAudit: string | null;
  readonly checkedIds: readonly string[];
  readonly onAudit: (id: string) => void;
  readonly onToggleChecked: (id: string) => void;
}

function Card({ m, ...p }: { m: QuestionMatch } & Omit<QuestionExplorerProps, "matches" | "loading">) {
  const [reveal, setReveal] = useState(false);
  const q = m.question;
  const active = p.selectedForAudit === q.id;
  return (
    <article aria-label={`Questão ${q.id}`} className={`space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ${active ? "ring-2 ring-indigo-400" : "ring-slate-200"}`}>
      <header className="flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-indigo-100 px-2.5 py-1 font-semibold text-indigo-700">{q.board}</span>
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">{q.year}</span>
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">{q.organ} · {q.role}</span>
        <span className="rounded-full bg-amber-50 px-2.5 py-1 text-amber-800">{STATUS_LABEL[q.status]}</span>
        {q.origin === "generated" && <span className="rounded-full bg-fuchsia-100 px-2.5 py-1 text-fuchsia-800">IA</span>}
        <span className="ml-auto rounded-full bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-700" title="Aderência multi-tópico">
          Aderência {Math.round(m.adherence * 100)}%
        </span>
      </header>
      <p className="text-xs text-slate-500">{q.discipline}</p>
      <QuestionBody question={q} revealAnswer={reveal} />
      {reveal && q.explanation && (
        <p className="rounded-2xl bg-emerald-50 p-3 text-sm text-emerald-900">
          <span className="font-bold">Comentário: </span>{q.explanation}
        </p>
      )}
      <footer className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setReveal((v) => !v)} aria-pressed={reveal}
          className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50">
          {reveal ? "Ocultar gabarito" : "Mostrar gabarito"}
        </button>
        <button type="button" onClick={() => p.onAudit(q.id)} aria-label={`Auditar questão ${q.id}`}
          className="flex items-center gap-1 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700">
          <MaterialIcon name="fact_check" className="text-base" /> Auditar
        </button>
        <label className="ml-auto flex items-center gap-1.5 text-xs text-slate-600">
          <input type="checkbox" className="accent-indigo-600" checked={p.checkedIds.includes(q.id)}
            onChange={() => p.onToggleChecked(q.id)} aria-label={`Incluir ${q.id} no simulado`} />
          Incluir no simulado
        </label>
      </footer>
    </article>
  );
}

export function QuestionExplorer({ matches, loading, ...p }: QuestionExplorerProps) {
  if (loading && matches.length === 0) return <p role="status" className="p-6 text-sm text-slate-500">Carregando banco de questões…</p>;
  if (matches.length === 0) {
    return <p className="rounded-2xl bg-white p-6 text-sm text-slate-500 ring-1 ring-slate-200">Nenhuma questão corresponde aos filtros e tópicos selecionados.</p>;
  }
  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-500" aria-live="polite">{matches.length} questão(ões) encontrada(s)</p>
      {matches.map((m) => <Card key={m.question.id} m={m} {...p} />)}
    </div>
  );
}
