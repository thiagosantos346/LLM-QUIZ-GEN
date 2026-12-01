// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState } from "react";
import type { ReviewableQuestionDto } from "@/infrastructure";
import { RichContent } from "../shared/RichContent";

export interface ReviewDeskPanelProps {
  readonly items: readonly ReviewableQuestionDto[];
  readonly onApprove: (uid: string) => Promise<void>;
  readonly onEdit: (
    uid: string,
    patch: { statement: string; alternatives: Record<string, string>; answer: string }
  ) => Promise<void>;
  readonly onDiscard: (uid: string) => Promise<void>;
}

export function ReviewDeskPanel({
  items,
  onApprove,
  onEdit,
  onDiscard,
}: ReviewDeskPanelProps) {
  const [editingUid, setEditingUid] = useState<string | null>(null);
  const [draftStatement, setDraftStatement] = useState("");
  const [draftAlts, setDraftAlts] = useState<Record<string, string>>({});
  const [draftAnswer, setDraftAnswer] = useState("A");
  const [busyUid, setBusyUid] = useState<string | null>(null);

  const startEdit = (item: ReviewableQuestionDto) => {
    setEditingUid(item.question.uid);
    setDraftStatement(item.question.statement);
    setDraftAlts({ ...item.question.alternatives });
    setDraftAnswer(item.question.answer ?? "A");
  };

  const saveEdit = async (uid: string) => {
    setBusyUid(uid);
    try {
      await onEdit(uid, {
        statement: draftStatement,
        alternatives: draftAlts,
        answer: draftAnswer,
      });
      setEditingUid(null);
    } finally {
      setBusyUid(null);
    }
  };

  if (items.length === 0) {
    return (
      <div className="rounded-3xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
        Nenhuma questão aguardando curadoria na Mesa de Revisão.
      </div>
    );
  }

  return (
    <section aria-label="Mesa de Revisão de Questões" className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="font-display text-sm font-bold text-slate-900">
          Mesa de Revisão ({items.length} pendente{items.length > 1 ? "s" : ""})
        </h3>
        <span className="rounded-full bg-amber-100 px-3 py-1 text-[11px] font-semibold text-amber-900">
          Aprovação Humana Obrigatória antes do Simulado
        </span>
      </div>

      {items.map((item) => {
        const q = item.question;
        const letters = Object.keys(q.alternatives).sort();
        const isEditing = editingUid === q.uid;
        const isBusy = busyUid === q.uid;
        const diagByLetter = new Map(
          item.distractor_diagnostics.map((d) => [d.letter.toUpperCase(), d])
        );
        const lengths = letters.map((l) => ({ letter: l, len: (q.alternatives[l] ?? "").length }));

        return (
          <article
            key={q.uid}
            aria-label={`Revisão da questão ${q.uid}`}
            className="space-y-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 font-semibold text-indigo-800">
                  {q.board}
                </span>
                {q.discipline && (
                  <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700">
                    {q.discipline}
                  </span>
                )}
                {q.edital_topic_id && (
                  <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-800 ring-1 ring-emerald-200">
                    Tópico: {q.edital_topic_id}
                  </span>
                )}
                <span className="rounded-full bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800 ring-1 ring-amber-200">
                  PENDING_REVIEW
                </span>
              </div>
              <span className="font-mono text-[11px] text-slate-400">{q.uid}</span>
            </div>

            {isEditing ? (
              <div className="space-y-3 rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200">
                <label className="block space-y-1 text-xs font-semibold text-slate-700">
                  <span>Enunciado</span>
                  <textarea
                    rows={3}
                    value={draftStatement}
                    onChange={(e) => setDraftStatement(e.target.value)}
                    className="w-full rounded-xl bg-white p-2.5 text-sm ring-1 ring-slate-300"
                  />
                </label>
                <div className="space-y-2">
                  {letters.map((l) => (
                    <label key={l} className="flex items-center gap-2 text-xs">
                      <span className="w-6 font-bold text-slate-700">{l})</span>
                      <input
                        type="text"
                        value={draftAlts[l] ?? ""}
                        onChange={(e) =>
                          setDraftAlts((prev) => ({ ...prev, [l]: e.target.value }))
                        }
                        className="flex-1 rounded-xl bg-white px-3 py-1.5 text-sm ring-1 ring-slate-300"
                      />
                    </label>
                  ))}
                </div>
                <label className="flex items-center gap-2 text-xs font-semibold text-slate-700">
                  <span>Gabarito:</span>
                  <select
                    value={draftAnswer}
                    onChange={(e) => setDraftAnswer(e.target.value)}
                    className="rounded-xl bg-white px-3 py-1 text-xs ring-1 ring-slate-300"
                  >
                    {letters.map((l) => (
                      <option key={l} value={l}>
                        {l}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void saveEdit(q.uid)}
                    className="rounded-full bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    Salvar Edição
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingUid(null)}
                    className="rounded-full px-4 py-1.5 text-xs font-medium text-slate-600 ring-1 ring-slate-300"
                  >
                    Cancelar
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="text-sm leading-relaxed text-slate-900">
                  <RichContent text={q.statement} />
                </div>

                <ul className="space-y-2">
                  {letters.map((letter) => {
                    const isAnswer = q.answer?.toUpperCase() === letter;
                    const diag = diagByLetter.get(letter);
                    return (
                      <li
                        key={letter}
                        className={`rounded-2xl p-3 text-sm ring-1 ${
                          isAnswer
                            ? "bg-emerald-50/70 ring-emerald-300"
                            : "bg-slate-50/70 ring-slate-200"
                        }`}
                      >
                        <div className="flex items-start gap-2">
                          <span
                            className={`inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                              isAnswer
                                ? "bg-emerald-600 text-white"
                                : "bg-slate-200 text-slate-700"
                            }`}
                          >
                            {letter}
                          </span>
                          <div className="min-w-0 flex-1 space-y-1">
                            <div className="text-slate-800">
                              <RichContent text={q.alternatives[letter] ?? ""} />
                            </div>
                            {isAnswer && (
                              <p className="text-xs font-semibold text-emerald-800">
                                Gabarito sugerido
                                {item.evidence_quote ? ` · Evidência: ${item.evidence_quote}` : ""}
                              </p>
                            )}
                            {!isAnswer && diag && (
                              <p className="text-xs text-slate-600">
                                <span className="font-semibold text-slate-700">
                                  {diag.trap_type}:
                                </span>{" "}
                                {diag.explanation}
                              </p>
                            )}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </>
            )}

            <div className="rounded-2xl bg-slate-50 p-3.5 text-xs ring-1 ring-slate-200">
              <p className="mb-1.5 font-bold text-slate-800">Painel Transparente de Auditoria</p>
              <div className="grid gap-2 sm:grid-cols-2">
                <div>
                  <span className="font-semibold text-slate-700">Blind Solver: </span>
                  <span
                    className={
                      item.audit_report?.blind_solver_passed
                        ? "font-semibold text-emerald-700"
                        : "font-semibold text-amber-700"
                    }
                  >
                    {item.audit_report?.blind_solver_passed ? "Aprovado" : "Requer atenção"}
                  </span>
                  {item.audit_report?.blind_solver_notes && (
                    <p className="mt-0.5 text-slate-600">{item.audit_report.blind_solver_notes}</p>
                  )}
                </div>
                <div>
                  <span className="font-semibold text-slate-700">Comprimento das alternativas: </span>
                  <span className="font-mono text-slate-600">
                    {lengths.map((x) => `${x.letter}:${x.len}c`).join(" · ")}
                  </span>
                  {item.audit_report?.length_bias_detected && (
                    <p className="mt-0.5 font-medium text-amber-700">
                      Alerta: diferença acentuada de comprimento detectada.
                    </p>
                  )}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={isBusy}
                onClick={async () => {
                  setBusyUid(q.uid);
                  try {
                    await onApprove(q.uid);
                  } finally {
                    setBusyUid(null);
                  }
                }}
                className="rounded-full bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                Aprovar para o Banco
              </button>
              <button
                type="button"
                disabled={isBusy || isEditing}
                onClick={() => startEdit(item)}
                className="rounded-full bg-white px-4 py-2 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-300 hover:bg-indigo-50 disabled:opacity-50"
              >
                Editar Questão
              </button>
              <button
                type="button"
                disabled={isBusy}
                onClick={async () => {
                  setBusyUid(q.uid);
                  try {
                    await onDiscard(q.uid);
                  } finally {
                    setBusyUid(null);
                  }
                }}
                className="rounded-full bg-white px-4 py-2 text-xs font-semibold text-red-700 ring-1 ring-red-200 hover:bg-red-50 disabled:opacity-50"
              >
                Descartar
              </button>
            </div>
          </article>
        );
      })}
    </section>
  );
}
