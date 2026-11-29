// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useRef, useState, type DragEvent } from "react";
import type { QuestionStatus, SyllabusNode } from "@/domain";
import type { BatchIngestionReportDto } from "@/infrastructure";
import { MaterialIcon } from "../shared/MaterialIcon";
import { SyllabusTree } from "./SyllabusTree";

export interface SourceFilters {
  readonly board: string;
  readonly year: string;
  readonly status: string;
}

export type SourceBatchStatus = "matched" | "pending" | "orphan" | "material";

export interface UploadedSource {
  readonly name: string;
  readonly extracted: number;
  readonly status: SourceBatchStatus;
  readonly pairedWith?: string;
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
  readonly onBatchUpload: (files: readonly File[]) => Promise<BatchIngestionReportDto>;
}

const STATUS_LABEL: Record<QuestionStatus, string> = {
  extracted: "Extraída",
  reviewed: "Revisada",
  generated: "Gerada",
  approved: "Aprovada",
  rejected: "Rejeitada",
};

const BATCH_BADGE: Record<SourceBatchStatus, string> = {
  matched: "Pareado com Gabarito ✅",
  pending: "Pendente Gabarito ⏳",
  orphan: "Gabarito Órfão ⚠️",
  material: "Fonte Teórica 📚",
};

const selectCls =
  "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function SourcesPanel(p: SourcesPanelProps) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    setError(null);
    setBusy(true);
    try {
      await p.onBatchUpload(files);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha na extração em lote.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  const onDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setDragging(false);
    void handleFiles(e.dataTransfer.files);
  };

  const set = (patch: Partial<SourceFilters>) => p.onFiltersChange({ ...p.filters, ...patch });

  return (
    <div className="space-y-6">
      <div>
        <input
          ref={input}
          id="pdf-upload"
          type="file"
          multiple
          accept="application/pdf,.pdf"
          className="sr-only"
          onChange={(e) => void handleFiles(e.target.files)}
        />
        <label
          htmlFor="pdf-upload"
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={`flex cursor-pointer flex-col items-center justify-center gap-1 rounded-2xl border-2 border-dashed px-4 py-5 text-center text-sm font-medium text-indigo-700 transition ${
            dragging ? "border-indigo-500 bg-indigo-50" : "border-indigo-200 bg-indigo-50/50 hover:bg-indigo-50"
          }`}
        >
          <span className="flex items-center gap-2">
            <MaterialIcon name="upload_file" />{" "}
            {busy ? "Processando lote…" : "Enviar PDFs (provas + gabaritos)"}
          </span>
          <span className="text-[11px] font-normal text-slate-500">
            Seleção múltipla ou arraste e solte
          </span>
        </label>
        {error && (
          <p role="alert" className="mt-2 text-xs text-red-600">
            {error}
          </p>
        )}
        {p.sources.length > 0 && (
          <ul aria-label="Fontes importadas" className="mt-3 space-y-1.5">
            {p.sources.map((s, i) => (
              <li
                key={`${s.name}-${i}`}
                className="space-y-0.5 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700"
              >
                <div className="flex items-center gap-2">
                  <MaterialIcon name="picture_as_pdf" className="text-red-500" />
                  <span className="truncate font-medium">{s.name}</span>
                  <span className="ml-auto shrink-0 text-slate-500">{s.extracted} q.</span>
                </div>
                <p className="text-[11px] text-slate-500">
                  {BATCH_BADGE[s.status]}
                  {s.pairedWith ? ` · ${s.pairedWith}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="mb-1 font-display text-sm font-bold text-slate-800">Filtros</legend>
        <select
          aria-label="Filtrar por banca"
          className={selectCls}
          value={p.filters.board}
          onChange={(e) => set({ board: e.target.value })}
        >
          <option value="">Todas as bancas</option>
          {p.boards.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar por ano"
          className={selectCls}
          value={p.filters.year}
          onChange={(e) => set({ year: e.target.value })}
        >
          <option value="">Todos os anos</option>
          {p.years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar por status"
          className={selectCls}
          value={p.filters.status}
          onChange={(e) => set({ status: e.target.value })}
        >
          <option value="">Todos os status</option>
          {(Object.keys(STATUS_LABEL) as QuestionStatus[]).map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
      </fieldset>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <h3 className="font-display text-sm font-bold text-slate-800">Pirâmide de Conhecimento</h3>
          {p.selectedTopicIds.length > 0 && (
            <button
              type="button"
              onClick={() => p.onTopicsChange([])}
              className="text-xs font-medium text-indigo-600 hover:underline"
            >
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
