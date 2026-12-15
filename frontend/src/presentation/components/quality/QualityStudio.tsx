// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useState } from "react";
import type { AlternativeLetter, ExamQuestion } from "@/domain";
import { useServices } from "../../composition/services";
import { useAsyncData } from "../../hooks/useAsyncData";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";
import { RichContent } from "../shared/RichContent";

export interface QualityStudioProps {
  readonly questionId: string | null;
  readonly onQuestionUpdated: (q: ExamQuestion) => void;
}

export function QualityStudio({ questionId, onQuestionUpdated }: QualityStudioProps) {
  const { audit, approve, questions } = useServices();
  const load = useCallback(async () => {
    if (!questionId) return null;
    const question = await questions.findById(questionId);
    if (!question) return null;
    return { question, audit: await audit.execute(questionId) };
  }, [questionId, audit, questions]);
  const { data, loading, reload } = useAsyncData(load);
  const [busyAction, setBusyAction] = useState<"regenerate" | "approve" | null>(null);
  const busy = busyAction !== null;

  if (!questionId) {
    return <p className="rounded-2xl bg-slate-50 p-4 text-sm text-slate-500">Selecione “Auditar” em uma questão para inspecionar a qualidade do item.</p>;
  }
  if (loading || !data) {
    return (
      <OperationProgressBar
        label="Auditando item…"
        detail="Executando Blind Solver, verificação de viés de comprimento e análise de distratores"
        expectedSeconds={15}
      />
    );
  }

  const { question, audit: a } = data;
  const metrics = question.alternatives.lengthMetrics();
  const weak = a.weakDistractors();
  const canRegenerate = weak.length > 0 || a.lengthBiasDetected;
  const canApprove = question.origin === "generated" && question.status !== "approved" && a.approved;

  const regenerate = async () => {
    setBusyAction("regenerate");
    try {
      const out = await audit.regenerateWeakDistractors(question.id);
      onQuestionUpdated(out.question);
      reload();
    } finally {
      setBusyAction(null);
    }
  };

  const approveToBank = async () => {
    setBusyAction("approve");
    try {
      const updated = await approve.execute(question.id);
      onQuestionUpdated(updated);
      reload();
    } finally {
      setBusyAction(null);
    }
  };

  const bar = (letter: AlternativeLetter) => {
    const len = metrics.lengths[letter] ?? 0;
    const isAnswer = letter === question.answer;
    const longest = letter === metrics.longestLetter;
    return (
      <li key={letter} className="flex items-center gap-2 text-xs">
        <span className="w-4 font-bold">{letter}</span>
        <div className="h-3 flex-1 overflow-hidden rounded-full bg-slate-100">
          <div
            data-testid={`length-bar-${letter}`}
            className={`h-full rounded-full ${isAnswer ? "bg-emerald-500" : "bg-indigo-400"} ${longest && a.lengthBiasDetected ? "ring-2 ring-red-500" : ""}`}
            style={{ width: `${(len / metrics.maxLength) * 100}%` }}
          />
        </div>
        <span className="w-10 text-right font-mono text-slate-600">{len}</span>
      </li>
    );
  };

  return (
    <div className="space-y-5" aria-label={`Auditoria da questão ${question.id}`}>
      <div className={`flex items-center gap-2 rounded-2xl px-4 py-3 text-sm font-semibold ${a.approved ? "bg-emerald-50 text-emerald-800" : "bg-red-50 text-red-800"}`}>
        <MaterialIcon name={a.approved ? "verified" : "gpp_maybe"} />
        {a.approved ? "Item aprovado" : "Item reprovado"}
      </div>

      <section aria-label="Comprimento das alternativas" className="space-y-2">
        <h3 className="font-display text-sm font-bold text-slate-800">Comprimento das alternativas</h3>
        <ul className="space-y-1.5">{question.alternatives.letters.map(bar)}</ul>
        <p className="text-xs text-slate-500">Razão máx/mín: <b data-testid="length-ratio">{Number.isFinite(a.lengthRatio) ? a.lengthRatio.toFixed(2) : "∞"}</b></p>
        {a.lengthBiasDetected && (
          <p role="alert" className="rounded-xl bg-red-50 p-3 text-xs text-red-800">Viés de tamanho detectado: o candidato pode acertar pela extensão da alternativa.</p>
        )}
      </section>

      <section aria-label="Blind Solver" className="space-y-1">
        <h3 className="font-display text-sm font-bold text-slate-800">Blind Solver</h3>
        {a.blindSolver && (
          <p data-testid="blind-solver-status" className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold ${a.blindSolver.passed ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`}>
            {a.blindSolver.passed ? "Passou" : "Reprovou"} · respondeu {a.blindSolver.chosen ?? "—"} (gabarito {a.blindSolver.expected})
          </p>
        )}
      </section>

      {a.findings.length > 0 && (
        <section aria-label="Alertas" className="space-y-1">
          <h3 className="font-display text-sm font-bold text-slate-800">Alertas</h3>
          <ul className="space-y-1">
            {a.findings.map((f, i) => (
              <li key={i} className={`rounded-xl px-3 py-2 text-xs ${f.severity === "error" ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-800"}`}>{f.message}</li>
            ))}
          </ul>
        </section>
      )}

      <section aria-label="Erros cognitivos dos distratores" className="space-y-2">
        <h3 className="font-display text-sm font-bold text-slate-800">Erro cognitivo por distrator</h3>
        {a.distractors.length === 0 && <p className="text-xs text-slate-500">Sem justificativas registradas.</p>}
        <ul className="space-y-2">
          {a.distractors.map((d) => (
            <li key={d.letter} className={`rounded-2xl p-3 text-xs ring-1 ${weak.includes(d.letter) ? "bg-amber-50 ring-amber-300" : "bg-slate-50 ring-slate-200"}`}>
              <p className="font-semibold text-slate-800">{d.letter} · {d.cognitiveError}</p>
              <RichContent text={d.rationale} className="text-slate-600" />
            </li>
          ))}
        </ul>
      </section>

      <div className="space-y-2">
        {busyAction === "regenerate" && (
          <OperationProgressBar
            label="Regenerando distratores fracos com IA…"
            detail="Rebalanceando alternativas e reexecutando Blind Solver"
            expectedSeconds={18}
          />
        )}
        {busyAction === "approve" && (
          <OperationProgressBar
            label="Aprovando questão para o Banco de Simulados…"
            tone="emerald"
            expectedSeconds={4}
          />
        )}
        <button type="button" onClick={() => void regenerate()} disabled={!canRegenerate || busy}
          className="flex w-full items-center justify-center gap-2 rounded-full bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50">
          <MaterialIcon name="autorenew" /> {busy ? "Regenerando…" : "Regenerar distratores fracos"}
        </button>
        {canApprove && (
          <button type="button" onClick={() => void approveToBank()} disabled={busy}
            className="flex w-full items-center justify-center gap-2 rounded-full bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700 disabled:opacity-50">
            <MaterialIcon name="check_circle" /> Aprovar para o Banco de Simulados
          </button>
        )}
      </div>
    </div>
  );
}
