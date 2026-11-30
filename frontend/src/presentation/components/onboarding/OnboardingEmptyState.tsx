// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState, type DragEvent } from "react";
import type { BatchIngestionReportDto, BatchJobStatusDto } from "@/infrastructure";
import { MaterialIcon } from "../shared/MaterialIcon";

export interface OnboardingEmptyStateProps {
  readonly onBatchUpload: (
    files: readonly File[],
    onProgress?: (job: BatchJobStatusDto) => void
  ) => Promise<BatchIngestionReportDto>;
  readonly onOpenNotices: () => void;
  readonly onOpenSettings: () => void;
}

export function OnboardingEmptyState({
  onBatchUpload,
  onOpenNotices,
  onOpenSettings,
}: OnboardingEmptyStateProps) {
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<BatchJobStatusDto | null>(null);
  const [report, setReport] = useState<BatchIngestionReportDto | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const pdfs = Array.from(fileList).filter((f) => /\.pdf$/i.test(f.name));
    if (pdfs.length === 0) {
      setError("Selecione arquivos PDF válidos.");
      return;
    }
    setError(null);
    setProgress(null);
    setBusy(true);
    try {
      const res = await onBatchUpload(pdfs, (job) => setProgress(job));
      setReport(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao processar lote de PDFs.");
    } finally {
      setBusy(false);
      setProgress(null);
    }
  };

  const onDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setDragging(false);
    void handleFiles(e.dataTransfer.files);
  };

  return (
    <section
      aria-label="Onboarding de Primeiro Uso"
      className="mx-auto max-w-4xl space-y-6 rounded-3xl bg-white p-8 shadow-sm ring-1 ring-slate-200"
    >
      <div className="space-y-2 text-center">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
          <MaterialIcon name="rocket_launch" className="text-base" /> Workspace Pronto para Produção
        </span>
        <h2 className="font-display text-2xl font-bold text-slate-900">
          Comece importando suas provas ou cadastrando um edital
        </h2>
        <p className="mx-auto max-w-2xl text-sm text-slate-500">
          Seu banco SQLite está vazio. Envie múltiplos PDFs de provas e gabaritos juntos para
          pareamento automático ou configure seu edital de referência.
        </p>
      </div>

      <label
        htmlFor="onboarding-batch-upload"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-3xl border-2 border-dashed p-8 text-center transition ${
          dragging
            ? "border-indigo-500 bg-indigo-50"
            : "border-indigo-200 bg-indigo-50/40 hover:bg-indigo-50/70"
        }`}
      >
        <input
          id="onboarding-batch-upload"
          type="file"
          multiple
          accept="application/pdf,.pdf"
          className="sr-only"
          onChange={(e) => void handleFiles(e.target.files)}
        />
        <MaterialIcon name="upload_file" className="text-3xl text-indigo-600" />
        <span className="font-display text-sm font-bold text-indigo-900">
          {busy
            ? "Classificando e pareando PDFs…"
            : "Importar Provas e Gabaritos em Lote (PDF)"}
        </span>
        <span className="text-xs text-slate-500">
          Arraste dezenas de PDFs aqui ou clique para selecionar (provas + gabaritos fora de ordem)
        </span>
      </label>

      {busy && progress && (
        <div className="space-y-1.5 rounded-2xl bg-indigo-50 p-4 text-xs">
          <div className="flex items-center justify-between font-semibold text-indigo-900">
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
            aria-label="Progresso da importação em lote"
            className="h-2.5 w-full overflow-hidden rounded-full bg-indigo-200"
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

      {error && (
        <p role="alert" className="text-center text-xs text-red-600">
          {error}
        </p>
      )}

      {report && (
        <div
          aria-label="Resultado do pareamento em lote"
          className="space-y-2 rounded-2xl bg-slate-50 p-4 text-xs ring-1 ring-slate-200"
        >
          <p className="font-semibold text-slate-800">
            Pareamento concluído: {report.matched_pairs.length} par(es) casado(s),{" "}
            {report.unmatched_exams.length} pendente(s), {report.unmatched_answer_keys.length} órfão(s).
          </p>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <button
          type="button"
          onClick={onOpenNotices}
          className="flex items-center gap-3 rounded-2xl bg-slate-50 p-4 text-left ring-1 ring-slate-200 hover:bg-slate-100"
        >
          <MaterialIcon name="menu_book" className="text-indigo-600" />
          <div>
            <p className="font-display text-sm font-bold text-slate-800">Cadastrar Edital</p>
            <p className="text-xs text-slate-500">
              Cole o conteúdo programático ou carregue o template TCE-GO TI.
            </p>
          </div>
        </button>

        <button
          type="button"
          onClick={onOpenSettings}
          className="flex items-center gap-3 rounded-2xl bg-slate-50 p-4 text-left ring-1 ring-slate-200 hover:bg-slate-100"
        >
          <MaterialIcon name="neurology" className="text-indigo-600" />
          <div>
            <p className="font-display text-sm font-bold text-slate-800">
              Conectar Provedor LLM Gratuito
            </p>
            <p className="text-xs text-slate-500">
              Configure OpenRouter (:free), Groq ou Ollama local.
            </p>
          </div>
        </button>
      </div>
    </section>
  );
}
