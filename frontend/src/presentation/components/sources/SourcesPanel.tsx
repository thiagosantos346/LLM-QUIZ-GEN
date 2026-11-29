// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useRef, useState } from "react";
import type { QuestionStatus, SyllabusNode } from "@/domain";
import { MaterialIcon } from "../shared/MaterialIcon";
import { SyllabusTree } from "./SyllabusTree";

export interface SourceFilters {
  readonly board: string;
  readonly year: string;
  readonly status: string;
}

export interface UploadedSource {
  readonly name: string;
  readonly extracted: number;
}

export interface SourcesPanelProps {
  readonly tree: readonly SyllabusNode[];
  readonly selectedTopicIds: readonly string[];
  readonly onTopicsChange: (ids: readonly string[]) => void;
  readonly filters: SourceFilters;
  readonly onFiltersChange: (f: SourceFilters) => void;
  readonly boards: readonly string[];
  readonly years: readonly number[];
  readonly sources: readonly UploadedSource[];
  readonly onUpload: (fileName: string, onProgress: (percent: number, stage: string) => void) => Promise<void>;
}

const STATUS_LABEL: Record<QuestionStatus, string> = {
  extracted: "Extraída", reviewed: "Revisada", generated: "Gerada", approved: "Aprovada", rejected: "Rejeitada",
};

const selectCls = "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function SourcesPanel(p: SourcesPanelProps) {
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<{ percent: number; stage: string; name: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFile = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    setProgress({ percent: 0, stage: "Enviando", name: file.name });
    try {
      await p.onUpload(file.name, (percent, stage) => setProgress({ percent, stage, name: file.name }));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha na extração.");
    } finally {
      setProgress(null);
      if (input.current) input.current.value = "";
    }
  };

  const set = (patch: Partial<SourceFilters>) => p.onFiltersChange({ ...p.filters, ...patch });

  return (
    <div className="space-y-6">
      <div>
        <input ref={input} id="pdf-upload" type="file" accept="application/pdf,.pdf" className="sr-only"
          onChange={(e) => void handleFile(e.target.files?.[0])} />
        <label htmlFor="pdf-upload"
          className="flex cursor-pointer items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-indigo-200 bg-indigo-50/50 px-4 py-5 text-sm font-medium text-indigo-700 hover:bg-indigo-50">
          <MaterialIcon name="upload_file" /> Enviar PDF de prova ou gabarito
        </label>
        {progress && (
          <div className="mt-3 space-y-1" aria-live="polite">
            <p className="truncate text-xs text-slate-600">{progress.name} · {progress.stage}</p>
            <div role="progressbar" aria-label="Progresso da extração" aria-valuemin={0} aria-valuemax={100}
              aria-valuenow={progress.percent} className="h-2 overflow-hidden rounded-full bg-slate-200">
              <div className="h-full rounded-full bg-indigo-600 transition-all" style={{ width: `${progress.percent}%` }} />
            </div>
          </div>
        )}
        {error && <p role="alert" className="mt-2 text-xs text-red-600">{error}</p>}
        {p.sources.length > 0 && (
          <ul aria-label="Fontes importadas" className="mt-3 space-y-1.5">
            {p.sources.map((s, i) => (
              <li key={`${s.name}-${i}`} className="flex items-center gap-2 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
                <MaterialIcon name="picture_as_pdf" className="text-red-500" />
                <span className="truncate">{s.name}</span>
                <span className="ml-auto shrink-0 text-slate-500">{s.extracted} questões</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="mb-1 font-display text-sm font-bold text-slate-800">Filtros</legend>
        <select aria-label="Filtrar por banca" className={selectCls} value={p.filters.board} onChange={(e) => set({ board: e.target.value })}>
          <option value="">Todas as bancas</option>
          {p.boards.map((b) => <option key={b} value={b}>{b}</option>)}
        </select>
        <select aria-label="Filtrar por ano" className={selectCls} value={p.filters.year} onChange={(e) => set({ year: e.target.value })}>
          <option value="">Todos os anos</option>
          {p.years.map((y) => <option key={y} value={y}>{y}</option>)}
        </select>
        <select aria-label="Filtrar por status" className={selectCls} value={p.filters.status} onChange={(e) => set({ status: e.target.value })}>
          <option value="">Todos os status</option>
          {(Object.keys(STATUS_LABEL) as QuestionStatus[]).map((s) => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </select>
      </fieldset>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="font-display text-sm font-bold text-slate-800">Pirâmide de Conhecimento</h3>
          {p.selectedTopicIds.length > 0 && (
            <button type="button" onClick={() => p.onTopicsChange([])} className="text-xs font-medium text-indigo-600 hover:underline">
              Limpar ({p.selectedTopicIds.length})
            </button>
          )}
        </div>
        <SyllabusTree nodes={p.tree} selected={p.selectedTopicIds} onChange={p.onTopicsChange} />
      </div>
    </div>
  );
}

export { STATUS_LABEL };
