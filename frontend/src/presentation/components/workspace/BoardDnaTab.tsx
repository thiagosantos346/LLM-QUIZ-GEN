// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useState } from "react";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar } from "../shared/OperationProgressBar";

interface BoardOverviewDto {
  readonly board: string;
  readonly display_name: string;
  readonly real_question_count: number;
  readonly alternative_count: number;
  readonly writing_persona: string;
}

interface MethodologyDto {
  readonly id: string;
  readonly name: string;
  readonly reference: string;
  readonly summary: string;
  readonly default_enabled: boolean;
}

interface BoardProfileDto {
  readonly board: string;
  readonly display_name: string;
  readonly theme: string | null;
  readonly total_board_questions: number;
  readonly theme_match_count: number;
  readonly has_sufficient_samples: boolean;
  readonly warning: string | null;
  readonly stats: {
    readonly sample_count: number;
    readonly avg_statement_chars: number;
    readonly avg_alternative_chars: number;
    readonly alt_length_ratio: number;
    readonly pct_case_study: number;
    readonly pct_numbered_items: number;
    readonly pct_with_code_or_table: number;
    readonly pct_with_images: number;
    readonly pct_negative_command: number;
    readonly frequent_commands: readonly string[];
  };
  readonly writing_persona: string;
  readonly structural_signature: readonly string[];
  readonly vocabulary_patterns: readonly string[];
  readonly trap_patterns: readonly string[];
  readonly ai_twin_instructions: readonly string[];
  readonly student_counter_strategy: readonly string[];
  readonly model_used: string | null;
}

interface QuestionXrayDto {
  readonly question_uid: string | null;
  readonly board: string;
  readonly detected_style: string;
  readonly question_format: string;
  readonly difficulty_estimate: string;
  readonly command_analysis: string;
  readonly alternative_breakdown: ReadonlyArray<{
    readonly letter: string;
    readonly role: string;
    readonly trap_type: string;
    readonly analysis: string;
  }>;
  readonly length_ratio: number;
  readonly psychometric_alerts: readonly string[];
  readonly solving_strategy: readonly string[];
  readonly model_used: string | null;
}

const fieldCls =
  "w-full rounded-xl bg-slate-50 px-3 py-2 text-xs ring-1 ring-slate-200 focus:bg-white focus:outline-none focus:ring-indigo-400";

export function BoardDnaTab() {
  const [boards, setBoards] = useState<readonly BoardOverviewDto[]>([]);
  const [methodologies, setMethodologies] = useState<readonly MethodologyDto[]>([]);
  const [selectedBoard, setSelectedBoard] = useState<string>("FGV");
  const [themeFilter, setThemeFilter] = useState<string>("");
  const [profile, setProfile] = useState<BoardProfileDto | null>(null);
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [loadingTwinLlm, setLoadingTwinLlm] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  // Question X-Ray state
  const [xrayMode, setXrayMode] = useState<"uid" | "text">("uid");
  const [xrayUid, setXrayUid] = useState("");
  const [xrayText, setXrayText] = useState("");
  const [xrayBoard, setXrayBoard] = useState("FGV");
  const [xrayBusy, setXrayBusy] = useState(false);
  const [xrayError, setXrayError] = useState<string | null>(null);
  const [xrayResult, setXrayResult] = useState<QuestionXrayDto | null>(null);

  useEffect(() => {
    let cancelled = false;
    void Promise.all([
      fetch("/api/v1/board-dna/boards").then((r) => (r.ok ? r.json() : [])),
      fetch("/api/v1/board-dna/methodologies").then((r) => (r.ok ? r.json() : [])),
    ])
      .then(([bList, mList]) => {
        if (cancelled) return;
        setBoards(Array.isArray(bList) ? (bList as BoardOverviewDto[]) : []);
        setMethodologies(Array.isArray(mList) ? (mList as MethodologyDto[]) : []);
      })
      .catch(() => {
        /* ignore offline in unit tests */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const loadBoardProfile = useCallback(
    async (board: string, topic: string, useLlm: boolean) => {
      setProfileError(null);
      if (useLlm) setLoadingTwinLlm(true);
      else setLoadingProfile(true);
      try {
        const resp = await fetch("/api/v1/board-dna/profile", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            board,
            topic: topic.trim() || null,
            use_llm: useLlm,
          }),
        });
        if (!resp.ok) {
          const body = (await resp.json().catch(() => ({}))) as { detail?: string };
          throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
        }
        const data = (await resp.json()) as BoardProfileDto;
        setProfile(data);
      } catch (e) {
        setProfileError(e instanceof Error ? e.message : "Falha ao analisar estilometria da banca.");
      } finally {
        setLoadingProfile(false);
        setLoadingTwinLlm(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadBoardProfile(selectedBoard, "", false);
  }, [selectedBoard, loadBoardProfile]);

  const runXray = async () => {
    setXrayError(null);
    setXrayResult(null);
    setXrayBusy(true);
    try {
      const resp = await fetch("/api/v1/board-dna/analyze-question", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question_uid: xrayMode === "uid" ? xrayUid.trim() || null : null,
          raw_text: xrayMode === "text" ? xrayText.trim() || null : null,
          board_hint: xrayBoard,
        }),
      });
      const body = (await resp.json().catch(() => ({}))) as QuestionXrayDto & { detail?: string };
      if (!resp.ok) {
        throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
      }
      setXrayResult(body);
    } catch (e) {
      setXrayError(e instanceof Error ? e.message : "Falha ao executar Raio-X da questão.");
    } finally {
      setXrayBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* SECTION 1: DNA & ESCRITOR GÊMEO DA BANCA */}
      <section className="space-y-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-display text-base font-bold text-slate-900">
              Engenharia de Bancas & Escritor Gêmeo (Estilometria)
            </h2>
            <p className="text-xs text-slate-500">
              Veja como cada banca redige enunciados e constrói armadilhas, como o agente de IA
              replica esse estilo a partir das suas questões reais e como vencer a banca no simulado.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap gap-2" role="tablist" aria-label="Selecionar banca">
          {(boards.length > 0
            ? boards
            : [
                { board: "FGV", display_name: "FGV", real_question_count: 0, alternative_count: 5, writing_persona: "" },
                { board: "FCC", display_name: "FCC", real_question_count: 0, alternative_count: 5, writing_persona: "" },
                { board: "CEBRASPE", display_name: "CEBRASPE", real_question_count: 0, alternative_count: 2, writing_persona: "" },
              ]
          ).map((b) => (
            <button
              key={b.board}
              type="button"
              role="tab"
              aria-selected={selectedBoard === b.board}
              onClick={() => setSelectedBoard(b.board)}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                selectedBoard === b.board
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              <span>{b.board}</span>
              <span
                className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] ${
                  selectedBoard === b.board ? "bg-indigo-500 text-white" : "bg-white text-slate-500"
                }`}
              >
                {b.real_question_count}q
              </span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-[220px] flex-1 space-y-1 text-xs font-medium text-slate-600">
            Filtrar estilometria por tema/disciplina (opcional)
            <input
              type="text"
              value={themeFilter}
              onChange={(e) => setThemeFilter(e.target.value)}
              placeholder="Ex.: Tecnologia da Informação, Ciência de Dados, Direito Administrativo"
              className={fieldCls}
            />
          </label>
          <button
            type="button"
            disabled={loadingProfile || loadingTwinLlm}
            onClick={() => void loadBoardProfile(selectedBoard, themeFilter, false)}
            className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-200 disabled:opacity-50"
          >
            <MaterialIcon name="query_stats" className="text-sm" />
            Minerar Estatísticas
          </button>
          <button
            type="button"
            disabled={loadingProfile || loadingTwinLlm}
            onClick={() => void loadBoardProfile(selectedBoard, themeFilter, true)}
            className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <MaterialIcon name="psychology" className="text-sm" />
            {loadingTwinLlm ? "Sintetizando com IA…" : "Gerar Escritor Gêmeo com IA"}
          </button>
        </div>

        {loadingTwinLlm && (
          <OperationProgressBar
            label={`Analisando questões reais da banca ${selectedBoard} com IA…`}
            detail="Extraindo vocabulário, padrões de pegadinhas e manual de distratores"
            expectedSeconds={20}
          />
        )}

        {profileError && (
          <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs text-red-700">
            {profileError}
          </p>
        )}

        {profile && (
          <div className="space-y-4">
            {profile.warning && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-2xl bg-amber-50 p-3 text-xs text-amber-900 ring-1 ring-amber-200"
              >
                <MaterialIcon name="warning" className="mt-0.5 shrink-0 text-base text-amber-600" />
                <span>{profile.warning}</span>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div className="rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
                <p className="text-[11px] text-slate-500">Amostras reais no banco</p>
                <p className="font-mono text-lg font-bold text-slate-900">
                  {profile.stats.sample_count}
                </p>
              </div>
              <div className="rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
                <p className="text-[11px] text-slate-500">Enunciado / Alternativa</p>
                <p className="font-mono text-sm font-bold text-slate-900">
                  ~{profile.stats.avg_statement_chars}c / ~{profile.stats.avg_alternative_chars}c
                </p>
              </div>
              <div className="rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
                <p className="text-[11px] text-slate-500">Caso prático / Itens I-III</p>
                <p className="font-mono text-sm font-bold text-slate-900">
                  {profile.stats.pct_case_study}% / {profile.stats.pct_numbered_items}%
                </p>
              </div>
              <div className="rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
                <p className="text-[11px] text-slate-500">Código-Tabela / Imagens</p>
                <p className="font-mono text-sm font-bold text-slate-900">
                  {profile.stats.pct_with_code_or_table}% / {profile.stats.pct_with_images}%
                </p>
              </div>
            </div>

            <div className="grid gap-3 lg:grid-cols-3">
              <div className="space-y-2 rounded-2xl bg-slate-50 p-4 text-xs ring-1 ring-slate-200">
                <h3 className="flex items-center gap-1.5 font-display font-bold text-slate-900">
                  <MaterialIcon name="edit_note" className="text-base text-indigo-600" />
                  Como a {profile.board} escreve & induz ao erro
                </h3>
                <p className="leading-relaxed text-slate-700">{profile.writing_persona}</p>
                <ul className="list-disc space-y-1 pl-4 text-slate-600">
                  {profile.trap_patterns.map((t) => (
                    <li key={t}>{t}</li>
                  ))}
                </ul>
              </div>

              <div className="space-y-2 rounded-2xl bg-indigo-50/60 p-4 text-xs ring-1 ring-indigo-200">
                <h3 className="flex items-center gap-1.5 font-display font-bold text-indigo-950">
                  <MaterialIcon name="smart_toy" className="text-base text-indigo-600" />
                  Como a IA replica (Escritor Gêmeo)
                </h3>
                <ul className="list-disc space-y-1 pl-4 text-indigo-900">
                  {profile.ai_twin_instructions.map((ins) => (
                    <li key={ins}>{ins}</li>
                  ))}
                </ul>
                {profile.vocabulary_patterns.length > 0 && (
                  <div className="pt-1">
                    <p className="mb-1 text-[11px] font-semibold text-indigo-800">
                      Comandos recorrentes minerados:
                    </p>
                    <div className="flex flex-wrap gap-1">
                      {profile.vocabulary_patterns.slice(0, 5).map((v) => (
                        <span
                          key={v}
                          className="rounded-full bg-white px-2 py-0.5 text-[10px] text-indigo-700 ring-1 ring-indigo-200"
                        >
                          {v}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-2 rounded-2xl bg-emerald-50/70 p-4 text-xs ring-1 ring-emerald-200">
                <h3 className="flex items-center gap-1.5 font-display font-bold text-emerald-950">
                  <MaterialIcon name="shield" className="text-base text-emerald-600" />
                  Como vencer no Simulado
                </h3>
                <ul className="list-disc space-y-1 pl-4 text-emerald-900">
                  {profile.student_counter_strategy.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* SECTION 2: BIBLIOTECA DE MÉTODOS DE ELABORAÇÃO */}
      <section className="space-y-3 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <div>
          <h2 className="font-display text-base font-bold text-slate-900">
            Métodos Psicométricos de Elaboração de Questões
          </h2>
          <p className="text-xs text-slate-500">
            Todos estes métodos estão disponíveis como opções selecionáveis na aba{" "}
            <strong>Gerador & Emulador de Banca</strong> para controlar rigorosamente como a IA
            constrói o enunciado e os distratores.
          </p>
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          {methodologies.map((m) => (
            <div
              key={m.id}
              className="space-y-1 rounded-2xl bg-slate-50 p-3.5 text-xs ring-1 ring-slate-200"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-bold text-slate-900">{m.name}</h3>
                {m.default_enabled && (
                  <span className="rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-semibold text-indigo-800">
                    Ativo por padrão
                  </span>
                )}
              </div>
              <p className="text-[11px] font-medium text-indigo-700">{m.reference}</p>
              <p className="leading-relaxed text-slate-600">{m.summary}</p>
            </div>
          ))}
        </div>
      </section>

      {/* SECTION 3: RAIO-X DE QUESTÃO ESPECÍFICA */}
      <section className="space-y-4 rounded-3xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
        <div>
          <h2 className="font-display text-base font-bold text-slate-900">
            Raio-X de Questão Específica
          </h2>
          <p className="text-xs text-slate-500">
            Analise uma questão do banco (pelo ID) ou cole qualquer enunciado para dissecar o estilo
            da banca, as armadilhas de cada alternativa e a estratégia de resolução.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => setXrayMode("uid")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold ${
              xrayMode === "uid"
                ? "bg-indigo-600 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            Por ID do Banco
          </button>
          <button
            type="button"
            onClick={() => setXrayMode("text")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold ${
              xrayMode === "text"
                ? "bg-indigo-600 text-white"
                : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            Colar Texto da Questão
          </button>
        </div>

        {xrayMode === "uid" ? (
          <label className="block space-y-1 text-xs font-medium text-slate-600">
            ID da questão (ex.: exam-eabd0b47-q1 ou gen-...)
            <input
              type="text"
              value={xrayUid}
              onChange={(e) => setXrayUid(e.target.value)}
              placeholder="Cole o ID copiado de qualquer questão do simulado ou explorador"
              className={`${fieldCls} font-mono`}
            />
          </label>
        ) : (
          <div className="space-y-2">
            <label className="block space-y-1 text-xs font-medium text-slate-600">
              Banca presumida
              <select
                value={xrayBoard}
                onChange={(e) => setXrayBoard(e.target.value)}
                className={fieldCls}
              >
                {["FGV", "FCC", "CEBRASPE", "IBFC", "FUMARC", "VUNESP"].map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </select>
            </label>
            <label className="block space-y-1 text-xs font-medium text-slate-600">
              Enunciado e alternativas
              <textarea
                rows={5}
                value={xrayText}
                onChange={(e) => setXrayText(e.target.value)}
                placeholder="Cole o enunciado completo e as alternativas A–E…"
                className={fieldCls}
              />
            </label>
          </div>
        )}

        <button
          type="button"
          disabled={xrayBusy || (xrayMode === "uid" ? !xrayUid.trim() : !xrayText.trim())}
          onClick={() => void runXray()}
          className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          <MaterialIcon name="biotech" className="text-base" />
          {xrayBusy ? "Dissecando questão…" : "Analisar Questão com IA"}
        </button>

        {xrayBusy && (
          <OperationProgressBar
            label="Executando Raio-X psicométrico e análise de distratores…"
            expectedSeconds={18}
          />
        )}

        {xrayError && (
          <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs text-red-700">
            {xrayError}
          </p>
        )}

        {xrayResult && (
          <div className="space-y-3 rounded-2xl bg-slate-50 p-4 text-xs ring-1 ring-slate-200">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-full bg-indigo-100 px-2.5 py-0.5 font-semibold text-indigo-800">
                Estilo: {xrayResult.detected_style}
              </span>
              <span className="rounded-full bg-white px-2.5 py-0.5 font-medium text-slate-700 ring-1 ring-slate-200">
                Formato: {xrayResult.question_format}
              </span>
              <span className="rounded-full bg-white px-2.5 py-0.5 font-medium text-slate-700 ring-1 ring-slate-200">
                Dificuldade: {xrayResult.difficulty_estimate}
              </span>
              <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-slate-600 ring-1 ring-slate-200">
                Razão tam. máx/mín: {xrayResult.length_ratio.toFixed(2)}x
              </span>
            </div>

            <p className="leading-relaxed text-slate-700">{xrayResult.command_analysis}</p>

            {xrayResult.psychometric_alerts.length > 0 && (
              <div className="rounded-xl bg-amber-50 p-3 text-amber-900 ring-1 ring-amber-200">
                <p className="mb-1 font-bold">Alertas Psicométricos:</p>
                <ul className="list-disc space-y-0.5 pl-4">
                  {xrayResult.psychometric_alerts.map((al) => (
                    <li key={al}>{al}</li>
                  ))}
                </ul>
              </div>
            )}

            {xrayResult.alternative_breakdown.length > 0 && (
              <div className="space-y-1.5">
                <p className="font-bold text-slate-800">Dissecação das Alternativas:</p>
                <ul className="space-y-1.5">
                  {xrayResult.alternative_breakdown.map((alt) => (
                    <li
                      key={alt.letter}
                      className={`rounded-xl p-2.5 ring-1 ${
                        alt.role.toLowerCase().includes("gabarito")
                          ? "bg-emerald-50 ring-emerald-200"
                          : "bg-white ring-slate-200"
                      }`}
                    >
                      <span className="font-bold text-slate-900">
                        {alt.letter}) [{alt.role}] — {alt.trap_type}:{" "}
                      </span>
                      <span className="text-slate-700">{alt.analysis}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="rounded-xl bg-emerald-50 p-3 text-emerald-950 ring-1 ring-emerald-200">
              <p className="mb-1 font-bold">Estratégia para vencer esta questão:</p>
              <ul className="list-disc space-y-0.5 pl-4">
                {xrayResult.solving_strategy.map((st) => (
                  <li key={st}>{st}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
