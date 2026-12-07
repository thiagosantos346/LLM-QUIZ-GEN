// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useMemo, useState } from "react";
import type { QuestionMatch } from "@/application";
import { MaterialIcon } from "../shared/MaterialIcon";
import { QuestionBody } from "../shared/QuestionBody";
import { STATUS_LABEL } from "../sources/SourcesPanel";

export type ExplorerViewMode = "exam" | "axis" | "list";

export interface QuestionExplorerProps {
  readonly matches: readonly QuestionMatch[];
  readonly loading: boolean;
  readonly selectedForAudit: string | null;
  readonly onAudit: (id: string) => void;
  readonly onRequestClearBank?: () => void;
}

const PAGE_SIZE = 20;

function Card({
  m,
  selectedForAudit,
  onAudit,
}: { m: QuestionMatch } & Pick<QuestionExplorerProps, "selectedForAudit" | "onAudit">) {
  const [reveal, setReveal] = useState(false);
  const [copiedId, setCopiedId] = useState(false);
  const q = m.question;
  const active = selectedForAudit === q.id;

  const copyQuestionId = async () => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(q.id);
      } else {
        throw new Error("Clipboard API unavailable");
      }
    } catch {
      const ta = document.createElement("textarea");
      ta.value = q.id;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }
    setCopiedId(true);
    window.setTimeout(() => setCopiedId(false), 1500);
  };

  return (
    <article
      aria-label={`Questão ${q.id}`}
      className={`space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ${
        active ? "ring-2 ring-indigo-400" : "ring-slate-200"
      }`}
    >
      <header className="flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          data-testid={`question-uid-${q.id}`}
          title="Clique para copiar o ID da questão"
          aria-label={`Copiar ID ${q.id}`}
          onClick={() => void copyQuestionId()}
          className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold transition ${
            copiedId
              ? "bg-emerald-600 text-white"
              : "bg-slate-900 text-slate-100 hover:bg-indigo-700"
          }`}
        >
          <MaterialIcon name={copiedId ? "check" : "content_copy"} className="text-[12px]" />
          <span>{copiedId ? `Copiado: ${q.id}` : q.id}</span>
        </button>
        <span className="rounded-full bg-indigo-100 px-2.5 py-1 font-semibold text-indigo-700">{q.board}</span>
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">{q.year}</span>
        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-slate-700">
          {q.organ} · {q.role}
        </span>
        <span className="rounded-full bg-amber-50 px-2.5 py-1 text-amber-800">{STATUS_LABEL[q.status]}</span>
        {q.origin === "generated" && (
          <span className="rounded-full bg-fuchsia-100 px-2.5 py-1 text-fuchsia-800">IA</span>
        )}
        {m.matchedTopicIds.length >= 2 && (
          <span
            data-testid={`pyramid-badge-${q.id}`}
            className="rounded-full bg-violet-100 px-2.5 py-1 font-semibold text-violet-800"
          >
            Pirâmide ({m.matchedTopicIds.length} tópicos)
          </span>
        )}
        <span
          className="ml-auto rounded-full bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-700"
          title="Aderência multi-tópico"
        >
          Aderência {Math.round(m.adherence * 100)}%
        </span>
      </header>
      <p className="text-xs text-slate-500">{q.discipline}</p>
      <QuestionBody question={q} revealAnswer={reveal} />
      {reveal && q.explanation && (
        <p className="rounded-2xl bg-emerald-50 p-3 text-sm text-emerald-900">
          <span className="font-bold">Comentário: </span>
          {q.explanation}
        </p>
      )}
      <footer className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setReveal((v) => !v)}
          aria-pressed={reveal}
          className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-300 hover:bg-slate-50"
        >
          {reveal ? "Ocultar gabarito" : "Mostrar gabarito"}
        </button>
        <button
          type="button"
          onClick={() => onAudit(q.id)}
          aria-label={`Auditar questão ${q.id}`}
          className="flex items-center gap-1 rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
        >
          <MaterialIcon name="fact_check" className="text-base" /> Auditar
        </button>
      </footer>
    </article>
  );
}

interface QuestionGroup {
  readonly key: string;
  readonly label: string;
  readonly items: readonly QuestionMatch[];
}

function groupMatches(matches: readonly QuestionMatch[], mode: "exam" | "axis"): QuestionGroup[] {
  const map = new Map<string, QuestionMatch[]>();
  for (const m of matches) {
    const q = m.question;
    const label =
      mode === "exam"
        ? `${q.board} · ${q.year} · ${q.organ} · ${q.role}`
        : q.discipline || "Geral";
    const bucket = map.get(label);
    if (bucket) bucket.push(m);
    else map.set(label, [m]);
  }
  return Array.from(map.entries()).map(([label, items]) => ({ key: label, label, items }));
}

export function QuestionExplorer({ matches, loading, ...p }: QuestionExplorerProps) {
  const [mode, setMode] = useState<ExplorerViewMode>("exam");
  const [query, setQuery] = useState("");
  const [onlyWithAnswer, setOnlyWithAnswer] = useState(false);
  const [page, setPage] = useState(1);
  const [toggled, setToggled] = useState<Record<string, boolean>>({});

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return matches.filter((m) => {
      if (onlyWithAnswer && !m.question.answer) return false;
      if (!q) return true;
      return (
        m.question.statement.raw.toLowerCase().includes(q) ||
        m.question.board.toLowerCase().includes(q) ||
        m.question.organ.toLowerCase().includes(q) ||
        m.question.discipline.toLowerCase().includes(q) ||
        m.question.id.toLowerCase().includes(q)
      );
    });
  }, [matches, query, onlyWithAnswer]);

  const groups = useMemo(
    () => (mode === "list" ? [] : groupMatches(filtered, mode)),
    [filtered, mode]
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedItems = useMemo(
    () => filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE),
    [filtered, safePage]
  );

  const isExpanded = (key: string, idx: number): boolean => {
    if (key in toggled) return Boolean(toggled[key]);
    // Auto-expand all groups for compact banks (< PAGE_SIZE), or only the first group for large banks
    return filtered.length < PAGE_SIZE || idx === 0;
  };

  const toggleGroup = (key: string, idx: number) => {
    const current = isExpanded(key, idx);
    setToggled((prev) => ({ ...prev, [key]: !current }));
  };

  if (loading && matches.length === 0) {
    return (
      <p role="status" className="p-6 text-sm text-slate-500">
        Carregando banco de questões…
      </p>
    );
  }
  if (matches.length === 0) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-6 text-sm text-slate-500 ring-1 ring-slate-200">
        <p>Nenhuma questão corresponde aos filtros e tópicos selecionados.</p>
        {p.onRequestClearBank && (
          <button
            type="button"
            onClick={p.onRequestClearBank}
            className="flex items-center gap-1 rounded-full border border-red-200 px-3 py-1.5 text-xs font-semibold text-red-600 transition hover:bg-red-50"
          >
            <MaterialIcon name="delete_sweep" className="text-base" />
            Limpar Banco de Questões
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white p-3 ring-1 ring-slate-200">
        <div role="group" aria-label="Modo de agrupamento" className="flex flex-wrap gap-1.5">
          {(
            [
              ["exam", "Por Prova / Caderno"],
              ["axis", "Por Eixo / Conteúdo"],
              ["list", "Lista Paginada"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={mode === id}
              onClick={() => {
                setMode(id);
                setPage(1);
              }}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                mode === id
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-pressed={onlyWithAnswer}
            onClick={() => {
              setOnlyWithAnswer((v) => !v);
              setPage(1);
            }}
            className={`rounded-xl px-2.5 py-1.5 text-xs font-semibold transition ${
              onlyWithAnswer
                ? "bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300"
                : "bg-slate-100 text-slate-600 hover:bg-slate-200"
            }`}
          >
            Somente com gabarito
          </button>
          <input
            type="search"
            aria-label="Buscar no banco de questões"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Buscar enunciado, banca, órgão…"
            className="w-56 rounded-xl bg-slate-50 px-3 py-1.5 text-xs ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400"
          />
          <span className="text-xs text-slate-500" aria-live="polite">
            {filtered.length} questão(ões) encontrada(s)
          </span>
          {p.onRequestClearBank && (
            <button
              type="button"
              onClick={p.onRequestClearBank}
              className="flex items-center gap-1 rounded-xl border border-red-200 px-2.5 py-1.5 text-xs font-semibold text-red-600 transition hover:bg-red-50"
            >
              <MaterialIcon name="delete_sweep" className="text-base" />
              Limpar Banco de Questões
            </button>
          )}
        </div>
      </div>

      {filtered.length === 0 ? (
        <p className="rounded-2xl bg-white p-6 text-sm text-slate-500 ring-1 ring-slate-200">
          Nenhuma questão corresponde à busca atual.
        </p>
      ) : mode === "list" ? (
        <div className="space-y-4">
          {pagedItems.map((m) => (
            <Card key={m.question.id} m={m} {...p} />
          ))}
          {totalPages > 1 && (
            <nav aria-label="Paginação do banco" className="flex items-center justify-between rounded-2xl bg-white px-4 py-2.5 text-xs ring-1 ring-slate-200">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage((c) => Math.max(1, c - 1))}
                className="rounded-lg bg-slate-100 px-3 py-1 font-semibold text-slate-700 disabled:opacity-40"
              >
                Anterior
              </button>
              <span className="text-slate-600">
                Página {safePage} de {totalPages}
              </span>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setPage((c) => Math.min(totalPages, c + 1))}
                className="rounded-lg bg-slate-100 px-3 py-1 font-semibold text-slate-700 disabled:opacity-40"
              >
                Próxima
              </button>
            </nav>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {groups.map((g, idx) => {
            const open = isExpanded(g.key, idx);
            return (
              <section key={g.key} className="overflow-hidden rounded-3xl bg-slate-50/80 ring-1 ring-slate-200">
                <button
                  type="button"
                  aria-expanded={open}
                  onClick={() => toggleGroup(g.key, idx)}
                  className="flex w-full items-center justify-between bg-white px-5 py-3.5 text-left hover:bg-slate-50"
                >
                  <div className="flex items-center gap-2">
                    <MaterialIcon
                      name={open ? "expand_more" : "chevron_right"}
                      className="text-slate-500"
                    />
                    <span className="font-display text-sm font-bold text-slate-900">{g.label}</span>
                  </div>
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                    {g.items.length} questão(ões)
                  </span>
                </button>
                {open && (
                  <div className="space-y-3 p-4">
                    {g.items.map((m) => (
                      <Card key={m.question.id} m={m} {...p} />
                    ))}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
