// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import type { ExamAnswerPairDto, ExamCategorySectionDto } from "@/infrastructure";
import { MaterialIcon } from "../../shared/MaterialIcon";

export interface VaultPairCardProps {
  readonly pair: ExamAnswerPairDto;
  readonly inspected: boolean;
  readonly categories?: readonly ExamCategorySectionDto[];
  readonly selectedCategories: readonly string[];
  readonly busy: boolean;
  readonly isInspecting: boolean;
  readonly onInspect: (pairId: string, force: boolean) => void;
  readonly onDeletePair: (pairId: string) => void;
  readonly onToggleCategory: (pairId: string, categoryName: string) => void;
  readonly onExtractPair: (pairId: string) => void;
}

export function VaultPairCard({
  pair,
  inspected,
  categories,
  selectedCategories,
  busy,
  isInspecting,
  onInspect,
  onDeletePair,
  onToggleCategory,
  onExtractPair,
}: VaultPairCardProps) {
  const isExtracted = pair.exam_document?.status === "EXTRACTED";

  return (
    <article
      data-inspected={inspected ? "true" : "false"}
      className={`space-y-3 rounded-2xl p-4 shadow-sm ring-1 ${
        inspected ? "bg-slate-50/70 ring-emerald-200/80" : "bg-white ring-slate-200"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-bold text-slate-900">
              Prova: {pair.exam_document?.filename ?? pair.exam_doc_id}
            </p>
            {inspected && (
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-800">
                <MaterialIcon name="check_circle" className="text-xs" />
                Inspecionado
              </span>
            )}
            {isExtracted && (
              <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-semibold text-indigo-800">
                Extraído
              </span>
            )}
          </div>
          <p className="text-slate-600">
            Gabarito: {pair.answer_key_document?.filename ?? "Sem gabarito (extração direta)"}
          </p>
          <p className="text-[11px] text-slate-500">
            Confiança: {Math.round(pair.confidence_score * 100)}% · {pair.match_reason}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {inspected ? (
            <button
              type="button"
              disabled={busy || isInspecting}
              onClick={() => onInspect(pair.id, true)}
              className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200 hover:bg-amber-100 disabled:opacity-50"
            >
              <MaterialIcon name="refresh" className="text-sm" />
              {isInspecting ? "Refazendo…" : "Refazer Inspeção"}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy || isInspecting}
              onClick={() => onInspect(pair.id, false)}
              className="rounded-full bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 ring-1 ring-indigo-200 hover:bg-indigo-100 disabled:opacity-50"
            >
              {isInspecting ? "Inspecionando…" : "Inspecionar Categorias"}
            </button>
          )}
          <button
            type="button"
            disabled={busy || isInspecting}
            onClick={() => onDeletePair(pair.id)}
            className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50 disabled:opacity-50"
          >
            Desfazer Par
          </button>
        </div>
      </div>

      {categories && (
        <div className="space-y-3 rounded-2xl bg-white p-3 ring-1 ring-slate-200">
          <p className="text-xs font-semibold text-slate-700">
            Selecione as categorias da prova para extrair:
          </p>
          <div className="flex flex-wrap gap-2">
            {categories.map((c) => {
              const checked = selectedCategories.includes(c.name);
              return (
                <label
                  key={c.name}
                  className={`flex cursor-pointer items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs ring-1 ${
                    checked
                      ? "bg-indigo-100 font-semibold text-indigo-900 ring-indigo-300"
                      : "bg-white text-slate-600 ring-slate-200"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => onToggleCategory(pair.id, c.name)}
                  />
                  <span>
                    {c.name} (Q{c.start_question}–Q{c.end_question})
                  </span>
                </label>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy || selectedCategories.length === 0}
              onClick={() => onExtractPair(pair.id)}
              className="rounded-full bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {isExtracted ? "Reextrair Selecionadas" : "Extrair Selecionadas"} (
              {selectedCategories.length})
            </button>
          </div>
        </div>
      )}
    </article>
  );
}
