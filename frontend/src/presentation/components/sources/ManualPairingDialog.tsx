// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import type { BatchIngestionReportDto, OrphanKeyDto } from "@/infrastructure";
import { OperationProgressBar } from "../shared/OperationProgressBar";

export interface ManualPairingDialogProps {
  readonly unmatchedExams: BatchIngestionReportDto["unmatched_exams"];
  readonly orphanKeys: readonly OrphanKeyDto[];
  readonly onPair: (payload: {
    exam_uid: string;
    answer_key_file_id?: string;
    answer_key_text?: string;
  }) => Promise<number>;
  readonly onClose: () => void;
}

export function ManualPairingDialog({
  unmatchedExams,
  orphanKeys,
  onPair,
  onClose,
}: ManualPairingDialogProps) {
  const [selectedExam, setSelectedExam] = useState(unmatchedExams[0]?.exam_uid ?? "");
  const [selectedKeyId, setSelectedKeyId] = useState(orphanKeys[0]?.file_id ?? "");
  const [rawText, setRawText] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedExam) return;
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await onPair({
        exam_uid: selectedExam,
        answer_key_file_id: rawText.trim() ? undefined : selectedKeyId || undefined,
        answer_key_text: rawText.trim() || undefined,
      });
      setFeedback(`Pareamento aplicado: ${updated} questão(ões) atualizada(s).`);
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Erro ao parear manualmente.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Revisar Pareamentos e Gabaritos Pendentes"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
    >
      <div className="w-full max-w-lg space-y-4 rounded-3xl bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-lg font-bold text-slate-900">
            Revisar Pareamentos & Gabaritos Pendentes
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar revisão de pareamentos"
            className="rounded-xl bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
          >
            Fechar
          </button>
        </div>

        {unmatchedExams.length === 0 ? (
          <p className="text-sm text-slate-600">
            Nenhuma prova pendente de gabarito no momento.
          </p>
        ) : (
          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 text-sm">
            <div>
              <label htmlFor="pair-exam" className="mb-1 block text-xs font-semibold text-slate-700">
                Prova pendente
              </label>
              <select
                id="pair-exam"
                value={selectedExam}
                onChange={(e) => setSelectedExam(e.target.value)}
                className="w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200"
              >
                {unmatchedExams.map((ex) => (
                  <option key={ex.exam_uid} value={ex.exam_uid}>
                    {ex.exam_filename} ({ex.question_count} q.)
                  </option>
                ))}
              </select>
            </div>

            {orphanKeys.length > 0 && (
              <div>
                <label htmlFor="pair-key" className="mb-1 block text-xs font-semibold text-slate-700">
                  Gabarito órfão detectado
                </label>
                <select
                  id="pair-key"
                  value={selectedKeyId}
                  onChange={(e) => setSelectedKeyId(e.target.value)}
                  className="w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200"
                >
                  {orphanKeys.map((k) => (
                    <option key={k.file_id} value={k.file_id}>
                      {k.filename} ({k.entry_count} respostas)
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div>
              <label htmlFor="pair-raw" className="mb-1 block text-xs font-semibold text-slate-700">
                Ou cole o gabarito em texto (opcional, ex.: 1 A 2 B 3 ANULADA)
              </label>
              <textarea
                id="pair-raw"
                rows={3}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder="01 A&#10;02 C&#10;03 ANULADA"
                className="w-full rounded-xl bg-slate-50 p-3 text-xs ring-1 ring-slate-200"
              />
            </div>

            {busy && (
              <OperationProgressBar
                label="Aplicando gabarito e atualizando questões…"
                expectedSeconds={6}
              />
            )}

            {feedback && (
              <p role="status" className="rounded-xl bg-indigo-50 px-3 py-2 text-xs text-indigo-800">
                {feedback}
              </p>
            )}

            <button
              type="submit"
              disabled={busy || (!selectedKeyId && !rawText.trim())}
              className="w-full rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy ? "Aplicando pareamento…" : "Vincular Gabarito à Prova"}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
