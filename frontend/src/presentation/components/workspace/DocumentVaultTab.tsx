// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";
import type { PublicNotice } from "@/domain";
import type {
  DocumentVaultListDto,
  ExamCategorySectionDto,
  StoredPdfDocumentDto,
  UploadPoolFailure,
  UploadPoolProgress,
} from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";

type VaultSubTab = "pairs" | "orphan_exams" | "orphan_keys";

export interface DocumentVaultTabProps {
  readonly notices: readonly PublicNotice[];
  readonly onExtracted: (count: number) => void;
  readonly onNotify?: (kind: "success" | "error", message: string) => void;
  readonly onRequestClearBank?: () => void;
  readonly refreshKey?: number;
}

export function DocumentVaultTab({
  notices,
  onExtracted,
  onNotify,
  onRequestClearBank,
  refreshKey = 0,
}: DocumentVaultTabProps) {
  const { vault } = useServices();
  const [subTab, setSubTab] = useState<VaultSubTab>("pairs");
  const [data, setData] = useState<DocumentVaultListDto>({
    pairs: [],
    orphan_exams: [],
    orphan_answer_keys: [],
    unknown_documents: [],
    all_documents: [],
  });
  const [busy, setBusy] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<UploadPoolProgress | null>(null);
  const [uploadFailures, setUploadFailures] = useState<readonly UploadPoolFailure[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [manualKeyByExam, setManualKeyByExam] = useState<Record<string, string>>({});
  const [categoriesByPair, setCategoriesByPair] = useState<
    Record<string, readonly ExamCategorySectionDto[]>
  >({});
  const [selectedCatsByPair, setSelectedCatsByPair] = useState<Record<string, readonly string[]>>(
    {}
  );
  const [noticeByPair, setNoticeByPair] = useState<Record<string, string>>({});

  const reload = async () => {
    const listing = await vault.listDocuments();
    setData(listing);
  };

  useEffect(() => {
    let cancelled = false;
    void vault.listDocuments().then((listing) => {
      if (!cancelled) setData(listing);
    });
    return () => {
      cancelled = true;
    };
  }, [vault, refreshKey]);

  const handleUpload = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setBusy(true);
    setError(null);
    setUploadFailures([]);
    setUploadProgress(null);
    const failed: UploadPoolFailure[] = [];
    try {
      const uploaded = await vault.uploadDocuments(Array.from(fileList), {
        concurrency: 4,
        retries: 2,
        onProgress: (p) => setUploadProgress(p),
        onFileError: (f) => {
          failed.push(f);
          setUploadFailures([...failed]);
        },
      });
      await reload();
      onNotify?.(
        failed.length > 0 ? "error" : "success",
        `${uploaded.length} PDF(s) catalogado(s) no Cofre${failed.length > 0 ? ` (${failed.length} falha(s))` : ""}.`
      );
      if (uploaded.some((d) => d.detected_kind === "EXAM")) {
        setSubTab("orphan_exams");
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao enviar PDFs para o Cofre.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
      setUploadProgress(null);
    }
  };

  const handleAutoMatch = async () => {
    setBusy(true);
    setError(null);
    try {
      const report = await vault.autoMatch();
      await reload();
      setSubTab("pairs");
      onNotify?.(
        "success",
        `Auto-pareamento concluído: ${report.created_pairs.length} par(es) criado(s).`
      );
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha no auto-pareamento.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleReplace = async (doc: StoredPdfDocumentDto, fileList: FileList | null) => {
    const file = fileList?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await vault.replaceDocument(doc.id, file);
      await reload();
      onNotify?.("success", `Arquivo ${doc.filename} substituído por ${file.name}.`);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao substituir documento.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteDoc = async (doc: StoredPdfDocumentDto) => {
    setBusy(true);
    setError(null);
    try {
      await vault.deleteDocument(doc.id);
      await reload();
      onNotify?.("success", `Documento ${doc.filename} removido do Cofre.`);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao remover documento.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleManualPair = async (examDocId: string, answerKeyDocId: string | null) => {
    setBusy(true);
    setError(null);
    try {
      await vault.createPair(examDocId, answerKeyDocId);
      await reload();
      setSubTab("pairs");
      onNotify?.(
        "success",
        answerKeyDocId
          ? "Par criado manualmente com sucesso."
          : "Prova marcada para extração sem gabarito."
      );
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao parear documentos.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const handleInspectCategories = async (pairId: string) => {
    setBusy(true);
    setError(null);
    try {
      const cats = await vault.inspectCategories(pairId);
      setCategoriesByPair((prev) => ({ ...prev, [pairId]: cats }));
      setSelectedCatsByPair((prev) => ({ ...prev, [pairId]: cats.map((c) => c.name) }));
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao detectar categorias internas.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  const toggleCategory = (pairId: string, name: string) => {
    setSelectedCatsByPair((prev) => {
      const current = prev[pairId] ?? [];
      const next = current.includes(name)
        ? current.filter((c) => c !== name)
        : [...current, name];
      return { ...prev, [pairId]: next };
    });
  };

  const handleExtractPair = async (pairId: string) => {
    setBusy(true);
    setError(null);
    try {
      const selected = selectedCatsByPair[pairId] ?? [];
      const noticeId = noticeByPair[pairId] || notices[0]?.id;
      const res = await vault.extractPair(pairId, {
        selected_categories: selected,
        public_notice_id: noticeId,
      });
      await reload();
      onExtracted(res.extracted_count);
      onNotify?.(
        "success",
        `${res.extracted_count} questão(ões) extraída(s) (${res.labeled_count} rotulada(s) no edital).`
      );
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha na extração seletiva.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl bg-white p-4 shadow-sm ring-1 ring-slate-200">
        <div>
          <h2 className="font-display text-base font-bold text-slate-900">
            Cofre de PDFs (Upload Puro → Pareamento IA → Extração Seletiva)
          </h2>
          <p className="text-xs text-slate-500">
            Envie provas e gabaritos sem travar. Pareie via IA ou manualmente e escolha quais
            categorias da prova extrair.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex cursor-pointer items-center gap-1.5 rounded-full bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700">
            <MaterialIcon name="upload_file" className="text-base" />
            <span>{busy ? "Processando…" : "Enviar PDFs ao Cofre"}</span>
            <input
              type="file"
              multiple
              accept="application/pdf,.pdf"
              aria-label="Enviar PDFs ao Cofre"
              className="sr-only"
              onChange={(e) => {
                void handleUpload(e.target.files);
                e.currentTarget.value = "";
              }}
            />
          </label>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleAutoMatch()}
            className="flex items-center gap-1.5 rounded-full bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <MaterialIcon name="auto_fix_high" className="text-base" />
            Auto-Parear com IA
          </button>
          {onRequestClearBank && (
            <button
              type="button"
              disabled={busy}
              onClick={onRequestClearBank}
              className="flex items-center gap-1.5 rounded-full border border-red-200 bg-white px-4 py-2 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
            >
              <MaterialIcon name="delete_sweep" className="text-base" />
              Limpar Banco e Cofre
            </button>
          )}
        </div>
      </div>

      {uploadProgress && (
        <div className="space-y-1.5 rounded-2xl bg-indigo-50 p-3 text-xs ring-1 ring-indigo-200">
          <div className="flex items-center justify-between font-semibold text-indigo-900">
            <span>
              Pool HTTP (4 conexões): {uploadProgress.completed} / {uploadProgress.total} ·{" "}
              {uploadProgress.currentFile}
            </span>
            <span>{uploadProgress.percent}%</span>
          </div>
          <div
            role="progressbar"
            aria-label="Progresso do envio ao Cofre"
            aria-valuenow={uploadProgress.percent}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-2 w-full overflow-hidden rounded-full bg-indigo-100"
          >
            <div
              className="h-full bg-indigo-600 transition-all"
              style={{ width: `${uploadProgress.percent}%` }}
            />
          </div>
        </div>
      )}

      {uploadFailures.length > 0 && (
        <div className="rounded-2xl bg-amber-50 p-3 text-xs text-amber-900 ring-1 ring-amber-200">
          <p className="font-semibold">
            {uploadFailures.length} arquivo(s) não puderam ser enviados:
          </p>
          <ul className="mt-1 list-disc pl-4">
            {uploadFailures.slice(0, 5).map((f) => (
              <li key={f.filename}>
                {f.filename}: {f.reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-2xl bg-red-50 px-4 py-2 text-xs font-medium text-red-800 ring-1 ring-red-200">
          {error}
        </p>
      )}

      <div role="tablist" aria-label="Abas do Cofre de PDFs" className="flex flex-wrap gap-2">
        {(
          [
            { id: "pairs", label: `Pares Prontos (${data.pairs.length})` },
            { id: "orphan_exams", label: `Provas Órfãs (${data.orphan_exams.length})` },
            { id: "orphan_keys", label: `Gabaritos Órfãos (${data.orphan_answer_keys.length})` },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={subTab === t.id}
            onClick={() => setSubTab(t.id)}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
              subTab === t.id
                ? "bg-indigo-100 text-indigo-800 ring-1 ring-indigo-300"
                : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {subTab === "pairs" && (
        <div className="space-y-3">
          {data.pairs.length === 0 ? (
            <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
              Nenhum par pronto ainda. Envie PDFs e clique em &ldquo;Auto-Parear com IA&rdquo; ou
              pareie manualmente na aba Provas Órfãs.
            </p>
          ) : (
            data.pairs.map((pair) => {
              const cats = categoriesByPair[pair.id];
              const selectedCats = selectedCatsByPair[pair.id] ?? [];
              return (
                <article
                  key={pair.id}
                  className="space-y-3 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-slate-200"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1 text-xs">
                      <p className="font-bold text-slate-900">
                        Prova: {pair.exam_document?.filename ?? pair.exam_doc_id}
                      </p>
                      <p className="text-slate-600">
                        Gabarito:{" "}
                        {pair.answer_key_document?.filename ?? "Sem gabarito (extração direta)"}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        Confiança: {Math.round(pair.confidence_score * 100)}% · {pair.match_reason}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleInspectCategories(pair.id)}
                        className="rounded-full bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 ring-1 ring-indigo-200 hover:bg-indigo-100"
                      >
                        Inspecionar Categorias
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void vault.deletePair(pair.id).then(reload)}
                        className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50"
                      >
                        Desfazer Par
                      </button>
                    </div>
                  </div>

                  {cats && (
                    <div className="space-y-3 rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
                      <p className="text-xs font-semibold text-slate-700">
                        Selecione as categorias da prova para extrair:
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {cats.map((c) => {
                          const checked = selectedCats.includes(c.name);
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
                                onChange={() => toggleCategory(pair.id, c.name)}
                              />
                              <span>
                                {c.name} (Q{c.start_question}–Q{c.end_question})
                              </span>
                            </label>
                          );
                        })}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {notices.length > 0 && (
                          <select
                            aria-label={`Edital de rotulagem para ${pair.id}`}
                            value={noticeByPair[pair.id] ?? notices[0]?.id ?? ""}
                            onChange={(e) =>
                              setNoticeByPair((prev) => ({ ...prev, [pair.id]: e.target.value }))
                            }
                            className="rounded-xl bg-white px-3 py-1.5 text-xs ring-1 ring-slate-200"
                          >
                            {notices.map((n) => (
                              <option key={n.id} value={n.id}>
                                Rotular no Edital: {n.title}
                              </option>
                            ))}
                          </select>
                        )}
                        <button
                          type="button"
                          disabled={busy || selectedCats.length === 0}
                          onClick={() => void handleExtractPair(pair.id)}
                          className="rounded-full bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          Extrair Selecionadas ({selectedCats.length})
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })
          )}
        </div>
      )}

      {subTab === "orphan_exams" && (
        <div className="space-y-2.5">
          {data.orphan_exams.length === 0 ? (
            <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
              Nenhuma prova órfã no Cofre.
            </p>
          ) : (
            data.orphan_exams.map((doc) => (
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
                    onChange={(e) =>
                      setManualKeyByExam((prev) => ({ ...prev, [doc.id]: e.target.value }))
                    }
                    className="rounded-xl bg-slate-50 px-2.5 py-1.5 text-xs ring-1 ring-slate-200"
                  >
                    <option value="">Sem gabarito</option>
                    {data.orphan_answer_keys.map((k) => (
                      <option key={k.id} value={k.id}>
                        {k.filename}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void handleManualPair(doc.id, manualKeyByExam[doc.id] || null)
                    }
                    className="rounded-full bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    Parear Manualmente
                  </button>
                  <label className="cursor-pointer rounded-full px-2.5 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50">
                    Substituir
                    <input
                      type="file"
                      accept="application/pdf,.pdf"
                      className="sr-only"
                      onChange={(e) => void handleReplace(doc, e.target.files)}
                    />
                  </label>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDeleteDoc(doc)}
                    className="rounded-full px-2.5 py-1.5 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                  >
                    Excluir
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {subTab === "orphan_keys" && (
        <div className="space-y-2.5">
          {data.orphan_answer_keys.length === 0 ? (
            <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
              Nenhum gabarito órfão no Cofre.
            </p>
          ) : (
            data.orphan_answer_keys.map((doc) => (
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
                      className="sr-only"
                      onChange={(e) => void handleReplace(doc, e.target.files)}
                    />
                  </label>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDeleteDoc(doc)}
                    className="rounded-full px-2.5 py-1.5 text-xs font-medium text-red-700 ring-1 ring-red-200 hover:bg-red-50"
                  >
                    Excluir
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
