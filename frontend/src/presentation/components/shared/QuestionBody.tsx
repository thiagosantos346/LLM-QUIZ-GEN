// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import type { ExamQuestion } from "@/domain";
import { RichContent } from "./RichContent";

type QuestionImage = ExamQuestion["images"][number];

export function QuestionBody({ question, revealAnswer = false }: { question: ExamQuestion; revealAnswer?: boolean }) {
  const [zoomed, setZoomed] = useState<QuestionImage | null>(null);
  const isLongAssoc = (question.associatedText?.length ?? 0) > 520;
  const [assocExpanded, setAssocExpanded] = useState(true);

  return (
    <div className="space-y-3 text-sm text-slate-800">
      {question.associatedText && (
        <div className="rounded-2xl border border-slate-200/80 bg-slate-50 p-3 text-slate-700">
          {isLongAssoc ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-slate-600">
                  Texto associado ({question.associatedText.length} caracteres)
                </span>
                <button
                  type="button"
                  onClick={() => setAssocExpanded((v) => !v)}
                  className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700 ring-1 ring-slate-200 hover:bg-indigo-50"
                >
                  {assocExpanded ? "Recolher texto" : "Expandir texto"}
                </button>
              </div>
              {assocExpanded ? (
                <RichContent text={question.associatedText} />
              ) : (
                <p className="line-clamp-3 text-xs text-slate-600">{question.associatedText}</p>
              )}
            </div>
          ) : (
            <RichContent text={question.associatedText} />
          )}
        </div>
      )}
      <RichContent text={question.statement.raw} className="font-medium" />
      {question.images.map((img) => (
        <button
          key={img.src}
          type="button"
          onClick={() => setZoomed(img)}
          aria-label={`Ampliar ${img.alt}`}
          className="block rounded-xl border border-slate-200 p-1 transition hover:border-indigo-400 focus:outline-none focus:ring-2 focus:ring-indigo-400"
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={img.src} alt={img.alt} className="max-h-52 rounded-lg object-contain" />
        </button>
      ))}
      <ul className="space-y-1.5">
        {question.alternatives.items.map((a) => (
          <li
            key={a.letter}
            className={`flex gap-2 rounded-xl px-3 py-2 ${
              revealAnswer && a.letter === question.answer ? "bg-emerald-50 ring-1 ring-emerald-300" : "bg-white ring-1 ring-slate-200"
            }`}
          >
            <span className="shrink-0 font-display font-bold text-indigo-700">{a.letter})</span>
            <RichContent text={a.text.raw} className="min-w-0 flex-1" />
          </li>
        ))}
      </ul>

      {zoomed && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Visualizar imagem ampliada"
          onClick={() => setZoomed(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-h-[90vh] max-w-4xl rounded-2xl bg-white p-4 shadow-2xl"
          >
            <button
              type="button"
              onClick={() => setZoomed(null)}
              aria-label="Fechar imagem ampliada"
              className="absolute right-3 top-3 rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-200"
            >
              Fechar
            </button>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={zoomed.src} alt={zoomed.alt} className="max-h-[80vh] w-auto rounded-lg object-contain" />
            <p className="mt-2 text-center text-xs text-slate-500">{zoomed.alt}</p>
          </div>
        </div>
      )}
    </div>
  );
}
