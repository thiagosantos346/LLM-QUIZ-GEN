// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";

export interface ClearBankDialogProps {
  readonly questionCount: number;
  readonly onConfirm: () => Promise<void>;
  readonly onClose: () => void;
}

export function ClearBankDialog({
  questionCount,
  onConfirm,
  onClose,
}: ClearBankDialogProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleConfirm = async () => {
    setBusy(true);
    setError(null);
    try {
      await onConfirm();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao limpar o banco de questões.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Confirmar limpeza do banco de questões"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
    >
      <div className="w-full max-w-md space-y-4 rounded-3xl bg-white p-6 shadow-2xl">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-red-50 text-red-600">
            <MaterialIcon name="delete_sweep" className="text-xl" />
          </div>
          <div className="space-y-1">
            <h2 className="font-display text-lg font-bold text-slate-900">
              Limpar Banco de Questões
            </h2>
            <p className="text-sm text-slate-600">
              Esta ação removerá permanentemente{" "}
              <span className="font-bold text-slate-900">
                {questionCount} questão(ões)
              </span>{" "}
              do banco SQLite, além de apagar todas as imagens recortadas e os índices RAG
              (ChromaDB e BM25).
            </p>
            <p className="text-xs text-slate-500">
              Seus editais cadastrados e chaves de API permanecerão preservados.
            </p>
          </div>
        </div>

        {busy && (
          <OperationProgressBar
            label="Limpando banco SQLite, imagens e índices RAG…"
            tone="red"
            expectedSeconds={5}
          />
        )}

        {error && (
          <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs text-red-700">
            {error}
          </p>
        )}

        <div className="flex items-center justify-end gap-2 pt-2">
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="rounded-xl bg-slate-100 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-200 disabled:opacity-50"
          >
            Cancelar
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleConfirm()}
            className="rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-50"
          >
            {busy ? "Limpando banco…" : "Sim, limpar banco"}
          </button>
        </div>
      </div>
    </div>
  );
}
