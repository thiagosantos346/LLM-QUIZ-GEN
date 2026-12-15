// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useRef, useState, type DragEvent } from "react";
import type { QuestionStatus, SyllabusNode } from "@/domain";
import type { BatchIngestionReportDto, BatchJobStatusDto } from "@/infrastructure";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";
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
  readonly onBatchUpload: (
    files: readonly File[],
    onProgress?: (job: BatchJobStatusDto) => void
  ) => Promise<BatchIngestionReportDto>;
  readonly pendingPairCount?: number;
  readonly onOpenManualPairing?: () => void;
  readonly totalQuestions?: number;
  readonly onRequestClearBank?: () => void;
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
  const [progress, setProgress] = useState<BatchJobStatusDto | null>(null);
  const [failedFiles, setFailedFiles] = useState<ReadonlyArray<{ filename: string; reason: string }>>([]);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    setError(null);
    setFailedFiles([]);
    setProgress(null);
    setBusy(true);
    try {
      const report = await p.onBatchUpload(files, (job) => setProgress(job));
      if (report.failed_files && report.failed_files.length > 0) {
        setFailedFiles(report.failed_files);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha na extração em lote.");
    } finally {
      setBusy(false);
      setProgress(null);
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
        {busy && !progress && (
          <div className="mt-2">
            <OperationProgressBar
              label="Enviando PDFs e iniciando extração em lote…"
              expectedSeconds={10}
            />
          </div>
        )}
        {busy && progress && (
          <div className="mt-2 space-y-1 rounded-xl bg-indigo-50 p-2.5 text-xs">
            <div className="flex items-center justify-between font-medium text-indigo-800">
              <span>
                Processando arquivo {progress.processed_files} de {progress.total_files}
              </span>
              <span>{progress.progress_percent}%</span>
            </div>
            <div
              role="progressbar"
              aria-valuenow={progress.progress_percent}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Progresso do lote de PDFs"
              className="h-2 w-full overflow-hidden rounded-full bg-indigo-200"
            >
              <div
                className="h-full bg-indigo-600 transition-all"
                style={{ width: `${progress.progress_percent}%` }}
              />
            </div>
            {progress.current_file && (
              <p className="truncate text-[11px] text-indigo-700">{progress.current_file}</p>
            )}
          </div>
        )}
        {failedFiles.length > 0 && (
          <div role="status" className="mt-2 rounded-xl bg-amber-50 p-2 text-xs text-amber-800 ring-1 ring-amber-200">
            <p className="font-semibold">{failedFiles.length} arquivo(s) com erro isolado:</p>
            <ul className="mt-1 list-disc pl-4 text-[11px]">
              {failedFiles.map((f) => (
                <li key={f.filename}>
                  {f.filename}: {f.reason}
                </li>
              ))}
            </ul>
          </div>
        )}
        {(p.pendingPairCount ?? 0) > 0 && p.onOpenManualPairing && (
          <button
            type="button"
            onClick={p.onOpenManualPairing}
            className="mt-2 w-full rounded-xl bg-amber-100 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-200"
          >
            Revisar Pareamentos ({p.pendingPairCount} pendente(s))
          </button>
        )}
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

      {p.onRequestClearBank && (
        <div className="border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={p.onRequestClearBank}
            className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-red-200 px-3 py-2 text-xs font-semibold text-red-600 transition hover:bg-red-50"
          >
            <MaterialIcon name="delete_sweep" className="text-base" />
            Limpar Banco de Questões
          </button>
        </div>
      )}
    </div>
  );
}

export { STATUS_LABEL };
