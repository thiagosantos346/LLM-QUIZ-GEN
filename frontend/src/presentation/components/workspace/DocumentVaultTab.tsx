// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";
import type { PublicNotice } from "@/domain";
import type {
  DocumentVaultListDto,
  ExamAnswerPairDto,
  ExamCategorySectionDto,
  StoredPdfDocumentDto,
  UploadPoolFailure,
  UploadPoolProgress,
} from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { OperationProgressBar, type ProgressTone } from "../shared/OperationProgressBar";
import { ExamDiscoveryPanel } from "./ExamDiscoveryPanel";

type VaultSubTab = "pairs" | "orphan_exams" | "orphan_keys" | "discover";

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
  const [activeOp, setActiveOp] = useState<{
    readonly label: string;
    readonly detail?: string;
    readonly tone?: ProgressTone;
    readonly expectedSeconds?: number;
  } | null>(null);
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
  const [inspectingPairIds, setInspectingPairIds] = useState<Record<string, boolean>>({});
  const [batchInspectProgress, setBatchInspectProgress] = useState<{
    readonly completed: number;
    readonly total: number;
    readonly failed: number;
    readonly currentFile: string;
    readonly percent: number;
    readonly mode: "inspect" | "extract";
  } | null>(null);

  const hydrateFromListing = (listing: DocumentVaultListDto) => {
    setData(listing);
    setCategoriesByPair((prev) => {
      const next = { ...prev };
      for (const pair of listing.pairs) {
        if (pair.inspected_categories && pair.categories_inspected_at) {
          next[pair.id] = pair.inspected_categories;
        }
      }
      return next;
    });
    setSelectedCatsByPair((prev) => {
      const next = { ...prev };
      for (const pair of listing.pairs) {
        if (pair.inspected_categories && pair.categories_inspected_at && !next[pair.id]) {
          next[pair.id] = pair.inspected_categories.map((c) => c.name);
        }
      }
      return next;
    });
  };

  const reload = async () => {
    const listing = await vault.listDocuments();
    hydrateFromListing(listing);
  };

  useEffect(() => {
    let cancelled = false;
    void vault.listDocuments().then((listing) => {
      if (!cancelled) hydrateFromListing(listing);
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
    setActiveOp({
      label: "Auto-pareando provas e gabaritos com IA…",
      detail: `${data.orphan_exams.length} prova(s) e ${data.orphan_answer_keys.length} gabarito(s) em análise`,
      tone: "emerald",
      expectedSeconds: 15,
    });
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
      setActiveOp(null);
    }
  };

  const handleReplace = async (doc: StoredPdfDocumentDto, fileList: FileList | null) => {
    const file = fileList?.[0];
    if (!file) return;
    setBusy(true);
    setError(null);
    setActiveOp({
      label: "Substituindo PDF no Cofre…",
      detail: `${doc.filename} → ${file.name}`,
      tone: "indigo",
      expectedSeconds: 8,
    });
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
      setActiveOp(null);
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

  const handleInspectCategories = async (pairId: string, force = false) => {
    const pair = data.pairs.find((p) => p.id === pairId);
    setInspectingPairIds((prev) => ({ ...prev, [pairId]: true }));
    setError(null);
    setActiveOp({
      label: force
        ? "Refazendo inspeção de categorias da prova…"
        : "Inspecionando categorias da prova…",
      detail: pair?.exam_document?.filename ?? pairId,
      tone: "indigo",
      expectedSeconds: 12,
    });
    try {
      const cats = await vault.inspectCategories(pairId, { force });
      setCategoriesByPair((prev) => ({ ...prev, [pairId]: cats }));
      setSelectedCatsByPair((prev) => ({ ...prev, [pairId]: cats.map((c) => c.name) }));
      await reload();
      if (force) {
        onNotify?.("success", `Inspeção de categorias refeita (${cats.length} categoria(s)).`);
      }
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Falha ao detectar categorias internas.";
      setError(msg);
      onNotify?.("error", msg);
    } finally {
      setInspectingPairIds((prev) => {
        const next = { ...prev };
        delete next[pairId];
        return next;
      });
      setActiveOp(null);
    }
  };

  const handleInspectBatch = async (targets: readonly ExamAnswerPairDto[], force = false) => {
    if (targets.length === 0) return;
    setBusy(true);
    setError(null);
    const concurrency = Math.min(3, targets.length);
    let cursor = 0;
    let completed = 0;
    let failed = 0;
    setBatchInspectProgress({
      completed: 0,
      total: targets.length,
      failed: 0,
      currentFile: targets[0]?.exam_document?.filename ?? targets[0]?.exam_doc_id ?? "",
      percent: 0,
      mode: "inspect",
    });

    const worker = async () => {
      while (true) {
        const idx = cursor;
        cursor += 1;
        if (idx >= targets.length) return;
        const pair = targets[idx]!;
        const label = pair.exam_document?.filename ?? pair.exam_doc_id;
        setInspectingPairIds((prev) => ({ ...prev, [pair.id]: true }));
        try {
          const cats = await vault.inspectCategories(pair.id, { force });
          setCategoriesByPair((prev) => ({ ...prev, [pair.id]: cats }));
          setSelectedCatsByPair((prev) => ({ ...prev, [pair.id]: cats.map((c) => c.name) }));
        } catch {
          failed += 1;
        } finally {
          setInspectingPairIds((prev) => {
            const next = { ...prev };
            delete next[pair.id];
            return next;
          });
          completed += 1;
          setBatchInspectProgress({
            completed,
            total: targets.length,
            failed,
            currentFile: label,
            percent: Math.round((completed / targets.length) * 100),
            mode: "inspect",
          });
        }
      }
    };

    try {
      await Promise.all(Array.from({ length: concurrency }, () => worker()));
      await reload();
      const ok = targets.length - failed;
      onNotify?.(
        failed > 0 ? "error" : "success",
        `${force ? "Reinspeção" : "Inspeção"} em lote concluída: ${ok} de ${targets.length} par(es)${failed > 0 ? ` (${failed} falha(s))` : ""}.`
      );
    } finally {
      setBusy(false);
      setBatchInspectProgress(null);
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

  const handleExtractBatch = async (targets: readonly ExamAnswerPairDto[]) => {
    if (targets.length === 0) return;
    setBusy(true);
    setError(null);
    // Run 1 exam at a time so local Ollama GPU & Next.js dev proxy never contend or timeout
    const concurrency = 1;
    let cursor = 0;
    let completed = 0;
    let failed = 0;
    let totalExtracted = 0;
    setBatchInspectProgress({
      completed: 0,
      total: targets.length,
      failed: 0,
      currentFile: targets[0]?.exam_document?.filename ?? targets[0]?.exam_doc_id ?? "",
      percent: 0,
      mode: "extract",
    });

    const worker = async () => {
      while (true) {
        const idx = cursor;
        cursor += 1;
        if (idx >= targets.length) return;
        const pair = targets[idx]!;
        const label = pair.exam_document?.filename ?? pair.exam_doc_id;
        try {
          const cats = categoriesByPair[pair.id] ?? pair.inspected_categories ?? [];
          const selected = selectedCatsByPair[pair.id] ?? cats.map((c) => c.name);
          const noticeId = noticeByPair[pair.id] || notices[0]?.id;
          const res = await vault.extractPair(pair.id, {
            selected_categories: selected,
            public_notice_id: noticeId,
          });
          totalExtracted += res.extracted_count;
        } catch {
          failed += 1;
        } finally {
          completed += 1;
          setBatchInspectProgress({
            completed,
            total: targets.length,
            failed,
            currentFile: label,
            percent: Math.round((completed / targets.length) * 100),
            mode: "extract",
          });
        }
      }
    };

    try {
      await Promise.all(Array.from({ length: concurrency }, () => worker()));
      await reload();
      if (totalExtracted > 0) {
        onExtracted(totalExtracted);
      }
      const ok = targets.length - failed;
      onNotify?.(
        failed > 0 ? "error" : "success",
        `Extração em lote concluída: ${totalExtracted} questão(ões) de ${ok}/${targets.length} par(es)${failed > 0 ? ` (${failed} falha(s))` : ""}.`
      );
    } finally {
      setBusy(false);
      setBatchInspectProgress(null);
    }
  };

  const handleExtractPair = async (pairId: string) => {
    const pair = data.pairs.find((p) => p.id === pairId);
    setBusy(true);
    setError(null);
    setActiveOp({
      label: "Extraindo questões, imagens e gabarito do par…",
      detail: pair?.exam_document?.filename ?? pairId,
      tone: "emerald",
      expectedSeconds: 25,
    });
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
      setActiveOp(null);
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

      {activeOp && !uploadProgress && !batchInspectProgress && (
        <OperationProgressBar
          label={activeOp.label}
          detail={activeOp.detail}
          tone={activeOp.tone}
          expectedSeconds={activeOp.expectedSeconds}
        />
      )}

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
            { id: "discover", label: "Buscar Provas (IA + MCP)" },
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

      {subTab === "pairs" && (() => {
        const isPairInspected = (pair: ExamAnswerPairDto): boolean =>
          Boolean(pair.categories_inspected_at || categoriesByPair[pair.id]);
        const pendingPairs = data.pairs.filter((p) => !isPairInspected(p));
        const inspectedPairs = data.pairs.filter((p) => isPairInspected(p));

        const renderPairCard = (pair: ExamAnswerPairDto, inspected: boolean) => {
          const cats = categoriesByPair[pair.id] ?? pair.inspected_categories ?? undefined;
          const selectedCats = selectedCatsByPair[pair.id] ?? [];
          const isInspecting = Boolean(inspectingPairIds[pair.id]);
          const isExtracted = pair.exam_document?.status === "EXTRACTED";

          return (
            <article
              key={pair.id}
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
                    Gabarito:{" "}
                    {pair.answer_key_document?.filename ?? "Sem gabarito (extração direta)"}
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
                      onClick={() => void handleInspectCategories(pair.id, true)}
                      className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200 hover:bg-amber-100 disabled:opacity-50"
                    >
                      <MaterialIcon name="refresh" className="text-sm" />
                      {isInspecting ? "Refazendo…" : "Refazer Inspeção"}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || isInspecting}
                      onClick={() => void handleInspectCategories(pair.id, false)}
                      className="rounded-full bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 ring-1 ring-indigo-200 hover:bg-indigo-100 disabled:opacity-50"
                    >
                      {isInspecting ? "Inspecionando…" : "Inspecionar Categorias"}
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy || isInspecting}
                    onClick={() => void vault.deletePair(pair.id).then(reload)}
                    className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Desfazer Par
                  </button>
                </div>
              </div>

              {cats && (
                <div className="space-y-3 rounded-2xl bg-white p-3 ring-1 ring-slate-200">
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
                      {isExtracted ? "Reextrair Selecionadas" : "Extrair Selecionadas"} (
                      {selectedCats.length})
                    </button>
                  </div>
                </div>
              )}
            </article>
          );
        };

        return (
          <div className="space-y-4">
            {data.pairs.length === 0 ? (
              <p className="rounded-2xl bg-white p-6 text-center text-xs text-slate-500 ring-1 ring-slate-200">
                Nenhum par pronto ainda. Envie PDFs e clique em &ldquo;Auto-Parear com IA&rdquo; ou
                pareie manualmente na aba Provas Órfãs.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-slate-50 px-4 py-2.5 text-xs ring-1 ring-slate-200">
                  <div className="flex flex-wrap items-center gap-3 text-slate-600">
                    <span>
                      Pendentes de inspeção:{" "}
                      <strong className="text-slate-900">{pendingPairs.length}</strong>
                    </span>
                    <span>·</span>
                    <span>
                      Já inspecionados:{" "}
                      <strong className="text-emerald-700">{inspectedPairs.length}</strong>
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busy || pendingPairs.length === 0}
                      onClick={() => void handleInspectBatch(pendingPairs, false)}
                      className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      <MaterialIcon name="playlist_add_check" className="text-sm" />
                      Inspecionar Pendentes ({pendingPairs.length})
                    </button>
                    {inspectedPairs.length > 0 && (() => {
                      const unextractedInspected = inspectedPairs.filter(
                        (p) => p.exam_document?.status !== "EXTRACTED"
                      );
                      const extractedInspected = inspectedPairs.filter(
                        (p) => p.exam_document?.status === "EXTRACTED"
                      );
                      return (
                        <>
                          {unextractedInspected.length > 0 && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleExtractBatch(unextractedInspected)}
                              className="inline-flex items-center gap-1.5 rounded-full bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                            >
                              <MaterialIcon name="download_done" className="text-sm" />
                              Extrair Pendentes ({unextractedInspected.length})
                            </button>
                          )}
                          {extractedInspected.length > 0 && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void handleExtractBatch(extractedInspected)}
                              className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800 ring-1 ring-emerald-200 hover:bg-emerald-100 disabled:opacity-50"
                            >
                              <MaterialIcon name="restart_alt" className="text-sm" />
                              Reextrair Todas ({extractedInspected.length})
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleInspectBatch(inspectedPairs, true)}
                            className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 ring-1 ring-amber-200 hover:bg-amber-100 disabled:opacity-50"
                          >
                            <MaterialIcon name="refresh" className="text-sm" />
                            Refazer Todas ({inspectedPairs.length})
                          </button>
                        </>
                      );
                    })()}
                  </div>
                </div>

                {batchInspectProgress && (
                  <div className="space-y-1.5 rounded-2xl bg-indigo-50 p-3 text-xs ring-1 ring-indigo-200">
                    <div className="flex items-center justify-between font-semibold text-indigo-900">
                      <span>
                        {batchInspectProgress.mode === "extract"
                          ? "Extraindo questões"
                          : "Inspecionando categorias"}
                        : {batchInspectProgress.completed} / {batchInspectProgress.total} ·{" "}
                        {batchInspectProgress.currentFile}
                      </span>
                      <span>{batchInspectProgress.percent}%</span>
                    </div>
                    <div
                      role="progressbar"
                      aria-label={
                        batchInspectProgress.mode === "extract"
                          ? "Progresso da extração de questões"
                          : "Progresso da inspeção de categorias"
                      }
                      aria-valuenow={batchInspectProgress.percent}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      className="h-2 w-full overflow-hidden rounded-full bg-indigo-100"
                    >
                      <div
                        className="h-full bg-indigo-600 transition-all"
                        style={{ width: `${batchInspectProgress.percent}%` }}
                      />
                    </div>
                  </div>
                )}

                {pendingPairs.length > 0 && (
                  <section aria-label="Pares pendentes de inspeção" className="space-y-3">
                    {pendingPairs.map((pair) => renderPairCard(pair, false))}
                  </section>
                )}

                {pendingPairs.length > 0 && inspectedPairs.length > 0 && (
                  <div
                    className="relative flex items-center py-2"
                    role="separator"
                    aria-label="Categorias já inspecionadas"
                  >
                    <hr aria-hidden="true" className="w-full border-t-2 border-slate-200" />
                    <span className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-emerald-50 px-3 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-200">
                      Categorias já inspecionadas ({inspectedPairs.length})
                    </span>
                  </div>
                )}

                {inspectedPairs.length > 0 && (
                  <section aria-label="Pares já inspecionados" className="space-y-3">
                    {pendingPairs.length === 0 && (
                      <div
                        className="relative flex items-center py-1"
                        role="separator"
                        aria-label="Todas as categorias inspecionadas"
                      >
                        <hr aria-hidden="true" className="w-full border-t-2 border-emerald-200" />
                        <span className="absolute left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-emerald-50 px-3 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-200">
                          Todas as categorias inspecionadas ({inspectedPairs.length})
                        </span>
                      </div>
                    )}
                    {inspectedPairs.map((pair) => renderPairCard(pair, true))}
                  </section>
                )}
              </>
            )}
          </div>
        );
      })()}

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
      {subTab === "discover" && (
        <ExamDiscoveryPanel
          notices={notices}
          onImported={async () => {
            await reload();
            setSubTab("orphan_exams");
          }}
          onNotify={onNotify}
        />
      )}
    </div>
  );
}
