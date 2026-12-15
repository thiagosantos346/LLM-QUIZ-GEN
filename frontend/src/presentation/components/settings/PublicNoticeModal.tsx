// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useMemo, useState, type FormEvent } from "react";
import { TCE_GO_TI_RAW_TEXT, type PublicNotice } from "@/domain";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";

export interface PublicNoticeModalProps {
  readonly notices: readonly PublicNotice[];
  readonly onChanged: () => void;
  readonly onClose: () => void;
}

const fieldCls =
  "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function PublicNoticeModal({ notices, onChanged, onClose }: PublicNoticeModalProps) {
  const { extractor, registerNotice, notices: noticeService } = useServices();
  const [title, setTitle] = useState("");
  const [rawText, setRawText] = useState("");
  const [inspectedId, setInspectedId] = useState<string | null>(notices[0]?.id ?? null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [restructuringId, setRestructuringId] = useState<string | null>(null);
  const [restructureProgress, setRestructureProgress] = useState<{
    percent: number;
    stage: string;
    current: number;
    total: number;
  } | null>(null);

  const streamRestructure = async (noticeId: string, throwOnError: boolean) => {
    setRestructuringId(noticeId);
    setRestructureProgress({
      percent: 0,
      stage: "Iniciando estruturação com IA…",
      current: 0,
      total: 0,
    });
    try {
      const resp = await fetch(
        `/api/v1/public-notices/${encodeURIComponent(noticeId)}/restructure?stream=true`,
        { method: "POST" }
      );
      if (!resp.ok) {
        const body = (await resp.json().catch(() => ({}))) as { detail?: string };
        throw new Error(body.detail ?? `Erro HTTP ${resp.status}`);
      }
      const reader = resp.body?.getReader();
      if (reader) {
        const decoder = new TextDecoder();
        let buffer = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop() ?? "";
          for (const line of lines) {
            const trimmed = line.trim();
            if (!trimmed) continue;
            try {
              const evt = JSON.parse(trimmed) as {
                percent?: number;
                stage?: string;
                current?: number;
                total?: number;
              };
              setRestructureProgress({
                percent: Math.min(100, Math.max(0, Number(evt.percent ?? 0))),
                stage: evt.stage ?? "Estruturando com IA…",
                current: Number(evt.current ?? 0),
                total: Number(evt.total ?? 0),
              });
            } catch {
              // ignore malformed partial chunk
            }
          }
        }
      }
      onChanged();
    } catch (err) {
      if (throwOnError) {
        setError(err instanceof Error ? err.message : "Falha ao reestruturar edital com IA.");
      }
    } finally {
      setRestructuringId(null);
      setRestructureProgress(null);
    }
  };

  const restructureWithAi = async (noticeId: string) => {
    setError(null);
    await streamRestructure(noticeId, true);
  };

  const previewNodes = useMemo(
    () => (rawText.trim() ? extractor.extract(rawText, "preview") : []),
    [extractor, rawText]
  );

  const inspectedNotice = notices.find((n) => n.id === inspectedId) ?? null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const created = await registerNotice.execute({ title, rawText });
      // Best-effort live streaming semantic restructuring via active LLM
      await streamRestructure(created.id, false);
      setTitle("");
      setRawText("");
      setInspectedId(created.id);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao cadastrar edital.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="notices-title"
        className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-3xl bg-white p-6 shadow-xl"
      >
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 id="notices-title" className="font-display text-xl font-bold text-slate-900">
              Gerenciar Editais
            </h2>
            <p className="text-xs text-slate-500">
              Cadastre editais colando o conteúdo programático bruto para extração hierárquica automática.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar gestão de editais"
            className="rounded-full p-2 hover:bg-slate-100"
          >
            <MaterialIcon name="close" />
          </button>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-4">
            <h3 className="font-display text-sm font-bold text-slate-800">Editais Cadastrados</h3>
            {restructureProgress && (
              <div
                role="status"
                aria-live="polite"
                className="space-y-1.5 rounded-2xl border border-indigo-200 bg-indigo-50/70 px-4 py-3 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-semibold text-indigo-900">
                    {restructureProgress.stage}
                  </span>
                  <span className="shrink-0 font-mono font-bold text-indigo-700">
                    {restructureProgress.percent}%
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-label="Progresso da estruturação do edital com IA"
                  aria-valuenow={restructureProgress.percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  className="h-2 w-full overflow-hidden rounded-full bg-indigo-100"
                >
                  <div
                    className="h-full rounded-full bg-indigo-600 transition-all duration-300"
                    style={{ width: `${restructureProgress.percent}%` }}
                  />
                </div>
              </div>
            )}
            <ul aria-label="Lista de editais" className="space-y-2">
              {notices.map((n) => (
                <li
                  key={n.id}
                  className={`flex items-center justify-between gap-2 rounded-2xl p-3 text-sm ring-1 ${
                    inspectedId === n.id ? "bg-indigo-50 ring-indigo-300" : "bg-slate-50 ring-slate-200"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => setInspectedId(n.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <p className="font-semibold text-slate-800">{n.title}</p>
                    <p className="text-xs text-slate-500">{n.extractedNodes.length} bloco(s) extraído(s)</p>
                  </button>
                  <button
                    type="button"
                    disabled={restructuringId !== null}
                    onClick={() => void restructureWithAi(n.id)}
                    title="Reorganizar subtópicos tematicamente com IA (sem quebras de regex)"
                    className="rounded-full bg-white px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-indigo-200 hover:bg-indigo-50 disabled:opacity-50"
                  >
                    {restructuringId === n.id
                      ? `Estruturando ${restructureProgress?.percent ?? 0}%`
                      : "Estruturar IA"}
                  </button>
                  <button
                    type="button"
                    aria-label={`Remover edital ${n.title}`}
                    onClick={() => void noticeService.remove(n.id).then(onChanged)}
                    className="rounded-full px-3 py-1 text-xs text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                  >
                    Remover
                  </button>
                </li>
              ))}
            </ul>

            {inspectedNotice && (
              <div className="rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200">
                <h4 className="mb-2 font-display text-xs font-bold uppercase tracking-wide text-slate-600">
                  Estrutura Extraída · {inspectedNotice.title}
                </h4>
                <ul aria-label="Blocos do edital" className="max-h-56 space-y-1.5 overflow-y-auto text-xs">
                  {inspectedNotice.extractedNodes.map((block) => (
                    <li key={block.id} className="rounded-xl bg-white p-2 ring-1 ring-slate-200">
                      <p className="font-semibold text-slate-800">{block.title}</p>
                      <p className="text-slate-500">{block.children.length} subtópico(s)</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <form onSubmit={(e) => void submit(e)} aria-label="Cadastrar novo edital" className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-display text-sm font-bold text-slate-800">Novo Edital</h3>
              <button
                type="button"
                onClick={() => {
                  setTitle("TCE GO - TI");
                  setRawText(TCE_GO_TI_RAW_TEXT);
                }}
                className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
              >
                Carregar Template TCE-GO TI (Cargo B02)
              </button>
            </div>
            <label className="block space-y-1 text-xs font-medium text-slate-600">
              Título do Edital
              <input
                className={fieldCls}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Ex.: TCE GO - TI"
                required
              />
            </label>
            <label className="block space-y-1 text-xs font-medium text-slate-600">
              Texto Bruto do Conteúdo Programático
              <textarea
                rows={6}
                className={fieldCls}
                value={rawText}
                onChange={(e) => setRawText(e.target.value)}
                placeholder={"Engenharia de Software\nFundamentos da engenharia de software; Scrum; SOLID."}
                required
              />
            </label>

            {previewNodes.length > 0 && (
              <div aria-label="Prévia da árvore extraída" className="rounded-2xl bg-indigo-50/70 p-3 text-xs">
                <p className="mb-1 font-semibold text-indigo-800">
                  Prévia da extração: {previewNodes.length} bloco(s)
                </p>
                <ul className="max-h-36 space-y-1 overflow-y-auto text-slate-700">
                  {previewNodes.map((b) => (
                    <li key={b.id}>
                      <b>{b.title}</b> ({b.children.length} subtópico(s))
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <MaterialIcon name="save" /> {busy ? "Salvando…" : "Salvar Edital"}
            </button>
            {error && (
              <p role="alert" className="text-sm text-red-600">
                {error}
              </p>
            )}
          </form>
        </div>
      </div>
    </div>
  );
}
