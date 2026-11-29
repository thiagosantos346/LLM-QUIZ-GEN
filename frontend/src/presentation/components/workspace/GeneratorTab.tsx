// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import type { BoardId } from "@/application";
import type { BloomLevel, ExamQuestion } from "@/domain";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";

const BOARDS: readonly BoardId[] = ["FCC", "FGV", "CEBRASPE", "VERBENA", "ENEM"];
const BLOOM: ReadonlyArray<{ value: BloomLevel; label: string }> = [
  { value: "remember", label: "Lembrar" }, { value: "understand", label: "Compreender" },
  { value: "apply", label: "Aplicar" }, { value: "analyze", label: "Analisar" },
  { value: "evaluate", label: "Avaliar" }, { value: "create", label: "Criar" },
];

export interface GeneratorTabProps {
  readonly selectedTopicIds: readonly string[];
  readonly topicTitles: readonly string[];
  readonly onGenerated: (questions: readonly ExamQuestion[]) => void;
  readonly onAudit: (id: string) => void;
}

const field = "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function GeneratorTab({ selectedTopicIds, topicTitles, onGenerated, onAudit }: GeneratorTabProps) {
  const { generate, styles } = useServices();
  const [board, setBoard] = useState<BoardId>("FGV");
  const [bloom, setBloom] = useState<BloomLevel>("apply");
  const [quantity, setQuantity] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<readonly ExamQuestion[]>([]);
  const strategy = styles.get(board);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await generate.execute({ board, topicIds: selectedTopicIds, bloomLevel: bloom, quantity });
      setResult(out);
      onGenerated(out);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao gerar questões.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid gap-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200 sm:grid-cols-3">
        <label className="space-y-1 text-xs font-medium text-slate-600">Banca-alvo
          <select className={field} value={board} onChange={(e) => setBoard(e.target.value as BoardId)}>
            {BOARDS.map((b) => <option key={b} value={b}>{styles.get(b).displayName}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Nível de Bloom
          <select className={field} value={bloom} onChange={(e) => setBloom(e.target.value as BloomLevel)}>
            {BLOOM.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs font-medium text-slate-600">Quantidade
          <input type="number" min={1} max={20} className={field} value={quantity}
            onChange={(e) => setQuantity(Number(e.target.value))} />
        </label>
        <div className="sm:col-span-3">
          <p className="mb-1 text-xs font-medium text-slate-600">Fontes selecionadas (pirâmide)</p>
          {topicTitles.length === 0
            ? <p className="text-sm text-slate-500">Nenhum tópico selecionado: geração livre.</p>
            : <ul aria-label="Tópicos selecionados" className="flex flex-wrap gap-1.5">
                {topicTitles.map((t) => <li key={t} className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs text-indigo-700">{t}</li>)}
              </ul>}
        </div>
        <div className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-600 sm:col-span-3">
          <p className="mb-1 font-semibold">Estilo {strategy.displayName} · {strategy.alternativeCount} alternativas</p>
          <ul className="list-disc space-y-0.5 pl-4">{strategy.styleDirectives().map((d) => <li key={d}>{d}</li>)}</ul>
        </div>
        <div className="sm:col-span-3">
          <button type="button" onClick={() => void run()} disabled={busy}
            className="flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60">
            <MaterialIcon name="auto_awesome" /> {busy ? "Gerando…" : "Gerar Questões"}
          </button>
          {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
        </div>
      </div>

      {result.length > 0 && (
        <section aria-label="Questões geradas" className="space-y-2">
          <h3 className="font-display text-sm font-bold text-slate-800">{result.length} questão(ões) gerada(s)</h3>
          {result.map((q) => (
            <div key={q.id} className="flex items-center gap-3 rounded-2xl bg-white p-3 text-sm ring-1 ring-slate-200">
              <span className="rounded-full bg-fuchsia-100 px-2 py-0.5 text-xs text-fuchsia-800">{q.board}</span>
              <span className="min-w-0 flex-1 truncate">{q.statement.raw}</span>
              <button type="button" onClick={() => onAudit(q.id)} aria-label={`Auditar questão ${q.id}`}
                className="rounded-full px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-indigo-300 hover:bg-indigo-50">
                Auditar
              </button>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
