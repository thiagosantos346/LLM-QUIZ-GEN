// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useMemo, useState } from "react";
import type { BoardId } from "@/application";
import type { BloomLevel, ExamQuestion, PublicNotice, SyllabusNode } from "@/domain";
import type { ReviewableQuestionDto } from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";
import { SyllabusTopicPicker } from "../shared/SyllabusTopicPicker";
import { ReviewDeskPanel } from "./ReviewDeskPanel";

const BOARDS: readonly BoardId[] = ["FCC", "FGV", "CEBRASPE", "VERBENA", "ENEM"];
const BLOOM: ReadonlyArray<{ value: BloomLevel; label: string }> = [
  { value: "remember", label: "Lembrar" },
  { value: "understand", label: "Compreender" },
  { value: "apply", label: "Aplicar" },
  { value: "analyze", label: "Analisar" },
  { value: "evaluate", label: "Avaliar" },
  { value: "create", label: "Criar" },
];

type DualMode = "EDITAL_TOPIC" | "CUSTOM_PROMPT";

function flattenNodes(nodes: readonly SyllabusNode[]): Array<{ id: string; title: string }> {
  const out: Array<{ id: string; title: string }> = [];
  for (const n of nodes) {
    out.push({ id: n.id, title: n.title });
    if (n.children.length > 0) out.push(...flattenNodes(n.children));
  }
  return out;
}

export interface GeneratorTabProps {
  readonly selectedTopicIds: readonly string[];
  readonly topicTitles: readonly string[];
  readonly notices?: readonly PublicNotice[];
  readonly onGenerated: (questions: readonly ExamQuestion[]) => void;
  readonly onAudit: (id: string) => void;
  readonly onBankChanged?: () => void;
}

const field =
  "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function GeneratorTab({
  selectedTopicIds,
  topicTitles,
  notices = [],
  onGenerated,
  onAudit,
  onBankChanged,
}: GeneratorTabProps) {
  const { generate, styles, vault } = useServices();
  const [mode, setMode] = useState<DualMode>("EDITAL_TOPIC");
  const [board, setBoard] = useState<BoardId>("FGV");
  const [bloom, setBloom] = useState<BloomLevel>("apply");
  const [quantity, setQuantity] = useState(2);
  const [noticeId, setNoticeId] = useState<string>(notices[0]?.id ?? "");
  const [topicId, setTopicId] = useState<string>(selectedTopicIds[0] ?? "");
  const [customPrompt, setCustomPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [generationStage, setGenerationStage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<readonly ExamQuestion[]>([]);
  const [pendingItems, setPendingItems] = useState<readonly ReviewableQuestionDto[]>([]);
  const [methodologies, setMethodologies] = useState<
    ReadonlyArray<{
      readonly id: string;
      readonly name: string;
      readonly reference: string;
      readonly summary: string;
      readonly default_enabled: boolean;
    }>
  >([]);
  const [selectedMethods, setSelectedMethods] = useState<readonly string[]>([
    "correct_first_derivation",
    "tri_high_discrimination",
  ]);
  const [useWebResearch, setUseWebResearch] = useState<boolean>(true);
  const [styleCoverage, setStyleCoverage] = useState<{
    readonly theme_match_count: number;
    readonly total_board_questions: number;
    readonly has_sufficient_samples: boolean;
    readonly warning: string | null;
  } | null>(null);
  const strategy = styles.get(board);

  const activeNotice = useMemo(
    () => notices.find((n) => n.id === noticeId) ?? notices[0] ?? null,
    [notices, noticeId]
  );
  const noticeTopics = useMemo(
    () => (activeNotice ? flattenNodes(activeNotice.extractedNodes) : []),
    [activeNotice]
  );

  useEffect(() => {
    let cancelled = false;
    void vault.listPendingReview().then((items) => {
      if (!cancelled) setPendingItems(items);
    });
    void fetch("/api/v1/board-dna/methodologies")
      .then((r) => (r.ok ? r.json() : []))
      .then((list) => {
        if (!cancelled && Array.isArray(list) && list.length > 0) {
          setMethodologies(list);
          const defaults = list
            .filter((m: { default_enabled?: boolean }) => m.default_enabled)
            .map((m: { id: string }) => m.id);
          if (defaults.length > 0) setSelectedMethods(defaults);
        }
      })
      .catch(() => {
        /* offline fallback */
      });
    return () => {
      cancelled = true;
    };
  }, [vault]);

  const activeTopicTitle = useMemo(() => {
    if (mode === "CUSTOM_PROMPT") return customPrompt.trim().slice(0, 80);
    const chosenId = topicId || selectedTopicIds[0] || noticeTopics[0]?.id;
    return noticeTopics.find((t) => t.id === chosenId)?.title ?? topicTitles[0] ?? "";
  }, [mode, customPrompt, topicId, selectedTopicIds, noticeTopics, topicTitles]);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/v1/board-dna/profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        board,
        topic: activeTopicTitle || null,
        use_llm: false,
      }),
    })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled && data) {
          setStyleCoverage({
            theme_match_count: Number(data.theme_match_count ?? 0),
            total_board_questions: Number(data.total_board_questions ?? 0),
            has_sufficient_samples: Boolean(data.has_sufficient_samples),
            warning: typeof data.warning === "string" ? data.warning : null,
          });
        }
      })
      .catch(() => {
        if (!cancelled) setStyleCoverage(null);
      });
    return () => {
      cancelled = true;
    };
  }, [board, activeTopicTitle]);

  const toggleMethodology = (id: string) => {
    setSelectedMethods((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const run = async () => {
    setBusy(true);
    setError(null);
    setGenerationStage(
      mode === "CUSTOM_PROMPT"
        ? `Gerando ${quantity} questão(ões) no estilo ${board} via IA…`
        : `Gerando ${quantity} questão(ões) do edital (${board}) com auditoria IA…`
    );
    try {
      if (mode === "CUSTOM_PROMPT") {
        if (!customPrompt.trim()) {
          throw new Error("Informe um prompt livre ou texto-base para gerar questões.");
        }
        const generated = await vault.generateDual({
          mode: "CUSTOM_PROMPT",
          prompt: customPrompt.trim(),
          banca: board,
          count: Math.min(quantity, 10),
          bloom_level: bloom,
          methodologies: selectedMethods,
          use_web_research: useWebResearch,
        });
        setPendingItems((prev) => [...generated, ...prev]);
      } else {
        const chosenTopic = topicId || selectedTopicIds[0] || noticeTopics[0]?.id;
        if (chosenTopic && activeNotice) {
          setGenerationStage(
            useWebResearch
              ? `Pesquisando fontes oficiais e gerando ${quantity} questão(ões) (${board})…`
              : `Gerando ${quantity} questão(ões) com impressão digital da banca ${board}…`
          );
          const generated = await vault.generateDual({
            mode: "EDITAL_TOPIC",
            public_notice_id: activeNotice.id,
            topic_id: chosenTopic,
            banca: board,
            count: Math.min(quantity, 10),
            bloom_level: bloom,
            methodologies: selectedMethods,
            use_web_research: useWebResearch,
          });
          setPendingItems((prev) => [...generated, ...prev]);
        }
        const out = await generate.execute({
          board,
          topicIds: selectedTopicIds,
          bloomLevel: bloom,
          quantity,
        });
        setResult(out);
        onGenerated(out);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao gerar questões.");
    } finally {
      setBusy(false);
      setGenerationStage(null);
    }
  };

  const handleApprove = async (uid: string) => {
    await vault.reviewQuestion(uid, { action: "APPROVE" });
    setPendingItems((prev) => prev.filter((i) => i.question.uid !== uid));
    onBankChanged?.();
  };

  const handleEdit = async (
    uid: string,
    patch: { statement: string; alternatives: Record<string, string>; answer: string }
  ) => {
    const updated = await vault.reviewQuestion(uid, { action: "EDIT", ...patch });
    setPendingItems((prev) =>
      prev.map((i) =>
        i.question.uid === uid ? { ...i, question: { ...i.question, ...updated } } : i
      )
    );
  };

  const handleDiscard = async (uid: string) => {
    await vault.reviewQuestion(uid, { action: "DISCARD" });
    setPendingItems((prev) => prev.filter((i) => i.question.uid !== uid));
  };

  return (
    <div className="space-y-5">
      <div className="space-y-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="tablist" aria-label="Modo de Geração" className="flex gap-2">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "EDITAL_TOPIC"}
              onClick={() => setMode("EDITAL_TOPIC")}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
                mode === "EDITAL_TOPIC"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Por Tópico do Edital
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "CUSTOM_PROMPT"}
              onClick={() => setMode("CUSTOM_PROMPT")}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
                mode === "CUSTOM_PROMPT"
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              Por Prompt Livre
            </button>
          </div>
          <span className="text-[11px] font-medium text-slate-500">
            Todas as questões geradas passam pela Mesa de Revisão
          </span>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Banca-alvo
            <select
              className={field}
              value={board}
              onChange={(e) => setBoard(e.target.value as BoardId)}
            >
              {BOARDS.map((b) => (
                <option key={b} value={b}>
                  {styles.get(b).displayName}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Nível de Bloom
            <select
              className={field}
              value={bloom}
              onChange={(e) => setBloom(e.target.value as BloomLevel)}
            >
              {BLOOM.map((b) => (
                <option key={b.value} value={b.value}>
                  {b.label}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">
            Quantidade
            <input
              type="number"
              min={1}
              max={20}
              className={field}
              value={quantity}
              onChange={(e) => setQuantity(Number(e.target.value))}
            />
          </label>
        </div>

        {mode === "EDITAL_TOPIC" ? (
          <div className="space-y-3">
            {notices.length > 0 && (
              <div className="space-y-3">
                <label className="block space-y-1 text-xs font-medium text-slate-600">
                  Edital de Referência
                  <select
                    aria-label="Edital de Referência"
                    className={field}
                    value={activeNotice?.id ?? ""}
                    onChange={(e) => {
                      setNoticeId(e.target.value);
                      setTopicId("");
                    }}
                  >
                    {notices.map((n) => (
                      <option key={n.id} value={n.id}>
                        {n.title}
                      </option>
                    ))}
                  </select>
                </label>
                <SyllabusTopicPicker
                  nodes={activeNotice?.extractedNodes ?? []}
                  selectedId={topicId || noticeTopics[0]?.id || ""}
                  onChange={setTopicId}
                />
              </div>
            )}
            <div>
              <p className="mb-1 text-xs font-medium text-slate-600">
                Fontes selecionadas (pirâmide)
              </p>
              {topicTitles.length === 0 ? (
                <p className="text-sm text-slate-500">
                  Nenhum tópico selecionado: geração livre.
                </p>
              ) : (
                <ul aria-label="Tópicos selecionados" className="flex flex-wrap gap-1.5">
                  {topicTitles.map((t) => (
                    <li
                      key={t}
                      className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs text-indigo-700"
                    >
                      {t}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        ) : (
          <label className="block space-y-1 text-xs font-medium text-slate-600">
            Prompt Livre / Diretriz ou Texto-Base
            <textarea
              aria-label="Prompt Livre"
              rows={4}
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              placeholder="Ex.: Elabore uma questão prática sobre isolamento Serializable em PostgreSQL e anomalias de concorrência..."
              className={field}
            />
          </label>
        )}

        {styleCoverage && (
          <div
            role="status"
            className={`flex items-start gap-2 rounded-2xl p-3 text-xs ring-1 ${
              styleCoverage.warning
                ? "bg-amber-50 text-amber-900 ring-amber-200"
                : "bg-emerald-50 text-emerald-900 ring-emerald-200"
            }`}
          >
            <MaterialIcon
              name={styleCoverage.warning ? "warning" : "verified"}
              className={`mt-0.5 shrink-0 text-base ${
                styleCoverage.warning ? "text-amber-600" : "text-emerald-600"
              }`}
            />
            <span>
              {styleCoverage.warning
                ? styleCoverage.warning
                : `Escritor Gêmeo ativo: ${styleCoverage.theme_match_count} questão(ões) reais da banca ${board} encontradas no banco para calibrar o estilo deste tema.`}
            </span>
          </div>
        )}

        <label className="flex cursor-pointer items-start gap-2.5 rounded-2xl bg-indigo-50/60 p-3 text-xs text-indigo-950 ring-1 ring-indigo-200/80">
          <input
            type="checkbox"
            checked={useWebResearch}
            onChange={(e) => setUseWebResearch(e.target.checked)}
            className="mt-0.5 shrink-0 accent-indigo-600"
          />
          <span>
            <strong className="block font-semibold">
              Embasar conteúdo em fontes oficiais na web (Anthropic, GitHub Copilot, MCP, OWASP,
              PostgreSQL, Planalto…)
            </strong>
            <span className="text-[11px] text-indigo-800/90">
              A impressão digital da banca vem do seu banco (apenas estilo/ritmo); o conteúdo
              técnico de temas novos ou raros é buscado em documentação oficial para evitar
              desvio de tema.
            </span>
          </span>
        </label>

        {methodologies.length > 0 && (
          <div className="space-y-2 rounded-2xl bg-slate-50 p-3.5 text-xs ring-1 ring-slate-200">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-slate-800">
                Métodos de Elaboração de Questões (opcional — selecione os desejados)
              </p>
              <span className="text-[11px] text-slate-500">
                {selectedMethods.length} selecionado(s)
              </span>
            </div>
            <div className="grid gap-1.5 sm:grid-cols-2">
              {methodologies.map((m) => {
                const checked = selectedMethods.includes(m.id);
                return (
                  <label
                    key={m.id}
                    title={m.summary}
                    className={`flex cursor-pointer items-start gap-2 rounded-xl px-2.5 py-2 transition ring-1 ${
                      checked
                        ? "bg-indigo-50 text-indigo-950 ring-indigo-300"
                        : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleMethodology(m.id)}
                      className="mt-0.5 shrink-0 accent-indigo-600"
                    />
                    <span className="min-w-0 flex-1">
                      <strong className="block text-[11px] font-semibold">{m.name}</strong>
                      <span className="block text-[10px] leading-snug opacity-80">
                        {m.reference}
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        <div className="rounded-2xl bg-slate-50 p-3 text-xs text-slate-600">
          <p className="mb-1 font-semibold">
            Estilo {strategy.displayName} · {strategy.alternativeCount} alternativas
          </p>
          <ul className="list-disc space-y-0.5 pl-4">
            {strategy.styleDirectives().map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
        </div>

        <div className="space-y-3">
          <button
            type="button"
            onClick={() => void run()}
            disabled={busy}
            className="flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            <MaterialIcon name="auto_awesome" /> {busy ? "Gerando…" : "Gerar Questões"}
          </button>
          {busy && generationStage && (
            <OperationProgressBar
              label={generationStage}
              detail={`Banca ${strategy.displayName} · Nível Bloom: ${bloom} · Blind Solver automático`}
              expectedSeconds={25}
            />
          )}
          {error && (
            <p role="alert" className="mt-2 text-sm text-red-600">
              {error}
            </p>
          )}
        </div>
      </div>

      {pendingItems.length > 0 && (
        <ReviewDeskPanel
          items={pendingItems}
          onApprove={handleApprove}
          onEdit={handleEdit}
          onDiscard={handleDiscard}
        />
      )}

      {result.length > 0 && (
        <section aria-label="Questões geradas" className="space-y-2">
          <h3 className="font-display text-sm font-bold text-slate-800">
            {result.length} questão(ões) gerada(s)
          </h3>
          {result.map((q) => (
            <div
              key={q.id}
              className="flex items-center gap-3 rounded-2xl bg-white p-3 text-sm ring-1 ring-slate-200"
            >
              <span className="rounded-full bg-fuchsia-100 px-2 py-0.5 text-xs text-fuchsia-800">
                {q.board}
              </span>
              <span className="min-w-0 flex-1 truncate">{q.statement.raw}</span>
              <button
                type="button"
                onClick={() => onAudit(q.id)}
                aria-label={`Auditar questão ${q.id}`}
                className="rounded-full px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-indigo-300 hover:bg-indigo-50"
              >
                Auditar
              </button>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
