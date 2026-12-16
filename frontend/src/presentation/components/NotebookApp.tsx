// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { ExamQuestion, QuestionStatus } from "@/domain";
import type {
  BatchIngestionReportDto,
  BatchJobStatusDto,
  HealthProbeResult,
  OrphanKeyDto,
} from "@/infrastructure";
import { createServices, ServicesProvider, useServices, type AppServices } from "../composition/services";
import { useAsyncData } from "../hooks/useAsyncData";
import { AppHeader } from "./layout/AppHeader";
import { ResizablePanel } from "./layout/ResizablePanel";
import { OnboardingEmptyState } from "./onboarding/OnboardingEmptyState";
import { QualityStudio } from "./quality/QualityStudio";
import { ProviderSettingsModal } from "./settings/ProviderSettingsModal";
import { PublicNoticeModal } from "./settings/PublicNoticeModal";
import { ClearBankDialog } from "./sources/ClearBankDialog";
import { ManualPairingDialog } from "./sources/ManualPairingDialog";
import { SourcesPanel, type SourceFilters, type UploadedSource } from "./sources/SourcesPanel";
import { AnalyticsTab } from "./workspace/AnalyticsTab";
import { BoardDnaTab } from "./workspace/BoardDnaTab";
import { DocumentVaultTab } from "./workspace/DocumentVaultTab";
import { ExamTab } from "./workspace/ExamTab";
import { GeneratorTab } from "./workspace/GeneratorTab";
import { QuestionExplorer } from "./workspace/QuestionExplorer";

type TabId = "exam" | "vault" | "explorer" | "generator" | "board_dna" | "analytics";
const TABS: ReadonlyArray<{ id: TabId; label: string; icon: string }> = [
  { id: "exam", label: "Simulado", icon: "quiz" },
  { id: "vault", label: "Cofre de PDFs", icon: "folder_managed" },
  { id: "explorer", label: "Explorador de Banco", icon: "travel_explore" },
  { id: "generator", label: "Gerador & Emulador de Banca", icon: "auto_awesome" },
  { id: "board_dna", label: "Engenharia de Bancas", icon: "psychology" },
  { id: "analytics", label: "Estatísticas", icon: "analytics" },
];

function Notebook({ title }: { title: string }) {
  const {
    syllabus,
    questions,
    filter,
    providers,
    batchExtract,
    clearBank,
    listOrphanKeys,
    pairManual,
    notices: noticeService,
    isBackendOffline,
    getBackendApiError,
    probeBackendHealth,
  } = useServices();
  const [tab, setTab] = useState<TabId>("exam");
  const [focusMode, setFocusMode] = useState(false);
  const [bankRevision, setBankRevision] = useState(0);
  const [analyticsRevision, setAnalyticsRevision] = useState(0);
  const [topics, setTopics] = useState<readonly string[]>([]);
  const [filters, setFilters] = useState<SourceFilters>({ board: "", year: "", status: "" });
  const [unmatchedExams, setUnmatchedExams] = useState<BatchIngestionReportDto["unmatched_exams"]>([]);
  const [orphanKeys, setOrphanKeys] = useState<readonly OrphanKeyDto[]>([]);
  const [pairingOpen, setPairingOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);
  const [auditId, setAuditId] = useState<string | null>(null);
  const [sources, setSources] = useState<readonly UploadedSource[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const [healthProbe, setHealthProbe] = useState<HealthProbeResult | null>(null);
  const [probeBusy, setProbeBusy] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  const showToast = useCallback((kind: "success" | "error", message: string) => {
    setToast({ kind, message });
  }, []);

  const runHealthProbe = useCallback(async () => {
    if (!probeBackendHealth) return;
    setProbeBusy(true);
    try {
      const res = await probeBackendHealth();
      setHealthProbe(res);
    } finally {
      setProbeBusy(false);
    }
  }, [probeBackendHealth]);

  useEffect(() => {
    if (!probeBackendHealth) return;
    let cancelled = false;
    void probeBackendHealth().then((res) => {
      if (!cancelled) setHealthProbe(res);
    });
    return () => {
      cancelled = true;
    };
  }, [probeBackendHealth]);
  const [layout, setLayout] = useState({
    left: 320,
    right: 360,
    leftCollapsed: false,
    rightCollapsed: false,
  });

  const loadTree = useCallback(() => syllabus.getTree(), [syllabus]);
  const tree = useAsyncData(loadTree);
  const loadAll = useCallback(() => questions.list(), [questions]);
  const all = useAsyncData(loadAll);
  const loadNotices = useCallback(() => noticeService.list(), [noticeService]);
  const notices = useAsyncData(loadNotices);
  const loadProfiles = useCallback(async () => ({
    list: await providers.list(),
    activeId: (await providers.getActive())?.id ?? null,
  }), [providers]);
  const profiles = useAsyncData(loadProfiles);

  const runFilter = useCallback(
    () =>
      filter.execute({
        selectedTopicIds: topics,
        board: filters.board || undefined,
        year: filters.year ? Number(filters.year) : undefined,
        status: (filters.status || undefined) as QuestionStatus | undefined,
      }),
    [filter, topics, filters]
  );
  const matches = useAsyncData(runFilter);

  const boards = useMemo(() => [...new Set((all.data ?? []).map((q) => q.board))], [all.data]);
  const years = useMemo(
    () => [...new Set((all.data ?? []).map((q) => q.year))].sort((a, b) => b - a),
    [all.data]
  );
  const topicTitles = useMemo(
    () =>
      topics.flatMap((id) => {
        for (const r of tree.data ?? []) {
          const n = r.find(id);
          if (n) return [n.title];
        }
        return [];
      }),
    [topics, tree.data]
  );

  const refreshBank = () => {
    all.reload();
    matches.reload();
    setBankRevision((r) => r + 1);
  };

  const handleBatchUpload = async (
    files: readonly File[],
    onProgress?: (job: BatchJobStatusDto) => void
  ): Promise<BatchIngestionReportDto> => {
    try {
      const report = await batchExtract(files, onProgress);
      const items: UploadedSource[] = [
        ...report.matched_pairs.map((p) => ({
          name: p.exam_filename,
          extracted: p.question_count,
          status: "matched" as const,
          pairedWith: p.answer_key_filename,
        })),
        ...report.unmatched_exams.map((u) => ({
          name: u.exam_filename,
          extracted: u.question_count,
          status: "pending" as const,
        })),
        ...report.unmatched_answer_keys.map((k) => ({
          name: k.answer_key_filename,
          extracted: k.entry_count,
          status: "orphan" as const,
        })),
        ...report.knowledge_materials.map((m) => ({
          name: m.filename,
          extracted: 0,
          status: "material" as const,
        })),
      ];
      setSources((prev) => [...prev, ...items]);
      setUnmatchedExams((prev) => [...prev, ...report.unmatched_exams]);
      if (report.unmatched_exams.length > 0 || report.unmatched_answer_keys.length > 0) {
        void listOrphanKeys().then(setOrphanKeys);
      }
      refreshBank();
      showToast(
        "success",
        `Lote processado: ${report.matched_pairs.length} par(es) casado(s), ${report.unmatched_exams.length} pendente(s).`
      );
      return report;
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Falha ao processar lote.");
      throw err;
    }
  };

  const onGenerated = (qs: readonly ExamQuestion[]) => {
    refreshBank();
    if (qs[0]) setAuditId(qs[0].id);
  };

  const showOnboarding =
    tab === "exam" &&
    !all.loading &&
    !notices.loading &&
    (all.data?.length ?? 0) === 0 &&
    (notices.data?.length ?? 0) === 0;

  const offline = probeBackendHealth ? (healthProbe ? !healthProbe.ok : false) : isBackendOffline();
  const apiError = getBackendApiError?.() ?? null;

  return (
    <div className="flex h-screen flex-col gap-3 bg-[#f0f4f9] p-3" data-focus-mode={focusMode ? "true" : "false"}>
      {!focusMode && (
        <AppHeader
          title={title}
          profiles={profiles.data?.list ?? []}
          activeId={profiles.data?.activeId ?? null}
          onSelectProfile={(id) => void providers.setActive(id).then(profiles.reload)}
          onOpenNotices={() => setNoticesOpen(true)}
          onOpenSettings={() => setSettingsOpen(true)}
        />
      )}
      {!focusMode && offline && (
        <div
          role="status"
          aria-label="Status do Backend"
          className="mx-2 flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-amber-50 px-4 py-2 text-xs font-medium text-amber-900 ring-1 ring-amber-200"
        >
          <span>
            Backend Offline ({healthProbe?.url ?? "localhost:8000"}) —{" "}
            {healthProbe?.error
              ? `Erro: ${healthProbe.error}. `
              : "Inicie o servidor FastAPI para carregar e salvar seus dados."}
          </span>
          <div className="flex items-center gap-2">
            {probeBackendHealth && (
              <button
                type="button"
                disabled={probeBusy}
                onClick={() => void runHealthProbe()}
                className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-amber-900 ring-1 ring-amber-300 hover:bg-amber-100 disabled:opacity-50"
              >
                {probeBusy ? "Testando…" : "Testar Conexão Agora"}
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                void runHealthProbe();
                all.reload();
                notices.reload();
                profiles.reload();
                matches.reload();
              }}
              className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-amber-900 ring-1 ring-amber-300 hover:bg-amber-100"
            >
              Reconectar
            </button>
          </div>
        </div>
      )}
      {!focusMode && !offline && apiError && (
        <div
          role="alert"
          aria-label="Erro de API"
          className="mx-2 flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-red-50 px-4 py-2 text-xs font-medium text-red-900 ring-1 ring-red-200"
        >
          <span>{apiError}</span>
          <div className="flex items-center gap-2">
            {probeBackendHealth && (
              <button
                type="button"
                disabled={probeBusy}
                onClick={() => void runHealthProbe()}
                className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-red-900 ring-1 ring-red-300 hover:bg-red-100 disabled:opacity-50"
              >
                {probeBusy
                  ? "Testando…"
                  : healthProbe?.ok
                    ? `Testar Conexão Agora (OK · ${healthProbe.latencyMs} ms)`
                    : "Testar Conexão Agora"}
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                all.reload();
                notices.reload();
                matches.reload();
              }}
              className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-red-900 ring-1 ring-red-300 hover:bg-red-100"
            >
              Tentar novamente
            </button>
          </div>
        </div>
      )}
      {!focusMode && toast && (
        <div
          role="status"
          aria-live="polite"
          aria-label="Notificação"
          className={`mx-2 flex items-center justify-between gap-2 rounded-2xl px-4 py-2 text-xs font-medium ring-1 ${
            toast.kind === "success"
              ? "bg-emerald-50 text-emerald-900 ring-emerald-200"
              : "bg-red-50 text-red-900 ring-red-200"
          }`}
        >
          <span>{toast.message}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Fechar notificação"
            className="rounded-full px-2 py-0.5 text-[11px] font-semibold hover:bg-black/5"
          >
            Fechar
          </button>
        </div>
      )}
      <main className="flex min-h-0 flex-1 gap-1">
        {!focusMode && (
          <ResizablePanel
            title="Fontes"
            icon="library_books"
            side="left"
            width={layout.left}
            collapsed={layout.leftCollapsed}
            onWidthChange={(left) => setLayout((l) => ({ ...l, left }))}
            onToggle={() => setLayout((l) => ({ ...l, leftCollapsed: !l.leftCollapsed }))}
          >
            <SourcesPanel
              tree={tree.data ?? []}
              selectedTopicIds={topics}
              onTopicsChange={setTopics}
              filters={filters}
              onFiltersChange={setFilters}
              boards={boards}
              years={years}
              sources={sources}
              onBatchUpload={handleBatchUpload}
              pendingPairCount={unmatchedExams.length}
              onOpenManualPairing={() => {
                void listOrphanKeys().then(setOrphanKeys);
                setPairingOpen(true);
              }}
              totalQuestions={all.data?.length ?? 0}
              onRequestClearBank={() => setClearOpen(true)}
            />
          </ResizablePanel>
        )}

        <section
          aria-label="Workspace"
          className="mx-1 flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-3xl bg-white/60 ring-1 ring-slate-200"
        >
          {!focusMode && (
            <div role="tablist" aria-label="Estúdio" className="flex gap-1 overflow-x-auto p-2">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  role="tab"
                  type="button"
                  id={`tab-${t.id}`}
                  aria-selected={tab === t.id}
                  aria-controls={`panel-${t.id}`}
                  onClick={() => setTab(t.id)}
                  className={`flex shrink-0 items-center gap-2 rounded-full px-4 py-2 text-sm font-medium ${
                    tab === t.id ? "bg-indigo-100 text-indigo-800" : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-lg">
                    {t.icon}
                  </span>
                  {t.label}
                </button>
              ))}
            </div>
          )}
          <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="relative min-h-0 flex-1 overflow-y-auto p-4">
            {tab === "exam" &&
              (showOnboarding ? (
                <OnboardingEmptyState
                  onBatchUpload={handleBatchUpload}
                  onOpenNotices={() => setNoticesOpen(true)}
                  onOpenSettings={() => setSettingsOpen(true)}
                />
              ) : (
                <ExamTab
                  focusMode={focusMode}
                  onFocusModeChange={setFocusMode}
                  bankRevision={bankRevision}
                  notices={notices.data ?? []}
                  onAttemptRecorded={() => setAnalyticsRevision((r) => r + 1)}
                />
              ))}
            {tab === "vault" && (
              <DocumentVaultTab
                notices={notices.data ?? []}
                onExtracted={() => refreshBank()}
                onNotify={showToast}
                onRequestClearBank={() => setClearOpen(true)}
                refreshKey={bankRevision}
              />
            )}
            {tab === "explorer" && (
              <QuestionExplorer
                matches={matches.data ?? []}
                loading={matches.loading}
                selectedForAudit={auditId}
                onAudit={setAuditId}
                onRequestClearBank={() => setClearOpen(true)}
              />
            )}
            {tab === "generator" && (
              <GeneratorTab
                selectedTopicIds={topics}
                topicTitles={topicTitles}
                notices={notices.data ?? []}
                onGenerated={onGenerated}
                onAudit={setAuditId}
                onBankChanged={refreshBank}
              />
            )}
            {tab === "board_dna" && <BoardDnaTab />}
            {tab === "analytics" && (
              <AnalyticsTab notices={notices.data ?? []} revision={analyticsRevision} />
            )}
          </div>
        </section>

        {!focusMode && (
          <ResizablePanel
            title="Quality Studio"
            icon="rule"
            side="right"
            width={layout.right}
            collapsed={layout.rightCollapsed}
            onWidthChange={(right) => setLayout((l) => ({ ...l, right }))}
            onToggle={() => setLayout((l) => ({ ...l, rightCollapsed: !l.rightCollapsed }))}
          >
            <QualityStudio questionId={auditId} onQuestionUpdated={refreshBank} />
          </ResizablePanel>
        )}
      </main>

      {noticesOpen && (
        <PublicNoticeModal
          notices={notices.data ?? []}
          onChanged={() => {
            notices.reload();
            showToast("success", "Editais atualizados com sucesso.");
          }}
          onClose={() => setNoticesOpen(false)}
        />
      )}
      {settingsOpen && (
        <ProviderSettingsModal
          profiles={profiles.data?.list ?? []}
          activeId={profiles.data?.activeId ?? null}
          onChanged={profiles.reload}
          onClose={() => setSettingsOpen(false)}
        />
      )}
      {pairingOpen && (
        <ManualPairingDialog
          unmatchedExams={unmatchedExams}
          orphanKeys={orphanKeys}
          onPair={async (payload) => {
            const res = await pairManual(payload);
            setUnmatchedExams((prev) => prev.filter((e) => e.exam_uid !== payload.exam_uid));
            refreshBank();
            return res.updated_count;
          }}
          onClose={() => setPairingOpen(false)}
        />
      )}
      {clearOpen && (
        <ClearBankDialog
          questionCount={all.data?.length ?? 0}
          onConfirm={async () => {
            await clearBank.execute();
            setSources([]);
            setUnmatchedExams([]);
            setOrphanKeys([]);
            setAuditId(null);
            refreshBank();
          }}
          onClose={() => setClearOpen(false)}
        />
      )}
    </div>
  );
}

export interface NotebookAppProps {
  readonly title?: string;
  readonly services?: AppServices;
}

export function NotebookApp({
  title = "Concurso Base: TCE-GO / Engenharia de Questões",
  services,
}: NotebookAppProps) {
  const [fallback] = useState(() => services ?? createServices());
  return (
    <ServicesProvider services={services ?? fallback}>
      <Notebook title={title} />
    </ServicesProvider>
  );
}
