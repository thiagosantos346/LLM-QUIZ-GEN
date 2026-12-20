// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import type { StoredPdfDocumentDto } from "@/infrastructure";

export interface VaultOrphanExamsListProps {
  readonly exams: readonly StoredPdfDocumentDto[];
  readonly answerKeys: readonly StoredPdfDocumentDto[];
  readonly manualKeyByExam: Record<string, string>;
  readonly busy: boolean;
  readonly onSelectManualKey: (examDocId: string, keyDocId: string) => void;
  readonly onManualPair: (examDocId: string, keyDocId: string | null) => void;
  readonly onReplace: (doc: StoredPdfDocumentDto, files: FileList | null) => void;
  readonly onDelete: (doc: StoredPdfDocumentDto) => void;
}

export function VaultOrphanExamsList({
  exams,
  answerKeys,
  manualKeyByExam,
  busy,
  onSelectManualKey,
  onManualPair,
  onReplace,
  onDelete,
}: VaultOrphanExamsListProps) {
  return (
    <div className="space-y-2.5">
      {exams.length === 0 ? (
        <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
          Nenhuma prova órfã no Cofre.
        </p>
      ) : (
        exams.map((doc) => (
          <div
            key={doc.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-3.5 text-xs ring-1 ring-slate-200"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <p className="truncate font-bold text-slate-900">{doc.filename}</p>
              <p className="text-[11px] text-slate-500">
                {doc.page_count} pág(s) · Status: {doc.status}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label={`Selecionar gabarito para ${doc.filename}`}
                value={manualKeyByExam[doc.id] ?? ""}
                onChange={(e) => onSelectManualKey(doc.id, e.target.value)}
                className="rounded-xl bg-slate-50 px-2.5 py-1.5 text-xs ring-1 ring-slate-200"
              >
                <option value="">Sem gabarito</option>
                {answerKeys.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.filename}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={busy}
                onClick={() => onManualPair(doc.id, manualKeyByExam[doc.id] || null)}
                className="rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
              >
                Parear Manualmente
              </button>
              <label className="cursor-pointer rounded-full px-2.5 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50">
                Substituir
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => onReplace(doc, e.target.files)}
                />
              </label>
              <button
                type="button"
                disabled={busy}
                onClick={() => onDelete(doc)}
                className="rounded-full px-2.5 py-1.5 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
              >
                Excluir
              </button>
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export interface VaultOrphanKeysListProps {
  readonly answerKeys: readonly StoredPdfDocumentDto[];
  readonly busy: boolean;
  readonly onReplace: (doc: StoredPdfDocumentDto, files: FileList | null) => void;
  readonly onDelete: (doc: StoredPdfDocumentDto) => void;
}

export function VaultOrphanKeysList({
  answerKeys,
  busy,
  onReplace,
  onDelete,
}: VaultOrphanKeysListProps) {
  return (
    <div className="space-y-2.5">
      {answerKeys.length === 0 ? (
        <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
          Nenhum gabarito órfão no Cofre.
        </p>
      ) : (
        answerKeys.map((doc) => (
          <div
            key={doc.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-3.5 text-xs ring-1 ring-slate-200"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <p className="truncate font-bold text-slate-900">{doc.filename}</p>
              <p className="text-[11px] text-slate-500">
                {doc.page_count} pág(s) · Status: {doc.status}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <label className="cursor-pointer rounded-full px-2.5 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50">
                Substituir
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => onReplace(doc, e.target.files)}
                />
              </label>
              <button
                type="button"
                disabled={busy}
                onClick={() => onDelete(doc)}
                className="rounded-full px-2.5 py-1.5 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
              >
                Excluir
              </button>
            </div>
          </div>
        ))
      )}
    </div>
  );
}
