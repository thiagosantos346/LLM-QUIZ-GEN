// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useMemo, useState } from "react";
import type { ExamQuestion, QuestionStatus } from "@/domain";
import { createServices, ServicesProvider, useServices, type AppServices } from "../composition/services";
import { useAsyncData } from "../hooks/useAsyncData";
import { AppHeader } from "./layout/AppHeader";
import { ResizablePanel } from "./layout/ResizablePanel";
import { QualityStudio } from "./quality/QualityStudio";
import { ProviderSettingsModal } from "./settings/ProviderSettingsModal";
import { PublicNoticeModal } from "./settings/PublicNoticeModal";
import { SourcesPanel, type SourceFilters, type UploadedSource } from "./sources/SourcesPanel";
import { AnalyticsTab } from "./workspace/AnalyticsTab";
import { ExamTab } from "./workspace/ExamTab";
import { GeneratorTab } from "./workspace/GeneratorTab";
import { QuestionExplorer } from "./workspace/QuestionExplorer";

type TabId = "exam" | "explorer" | "generator" | "analytics";
const TABS: ReadonlyArray<{ id: TabId; label: string; icon: string }> = [
  { id: "exam", label: "Simulado", icon: "quiz" },
  { id: "explorer", label: "Explorador de Banco", icon: "travel_explore" },
  { id: "generator", label: "Gerador & Emulador de Banca", icon: "auto_awesome" },
  { id: "analytics", label: "Estatísticas", icon: "analytics" },
];

function Notebook({ title }: { title: string }) {
  const { syllabus, questions, filter, providers, importPdf, notices: noticeService } = useServices();
  const [tab, setTab] = useState<TabId>("exam");
  const [focusMode, setFocusMode] = useState(false);
  const [bankRevision, setBankRevision] = useState(0);
  const [analyticsRevision, setAnalyticsRevision] = useState(0);
  const [topics, setTopics] = useState<readonly string[]>([]);
  const [filters, setFilters] = useState<SourceFilters>({ board: "", year: "", status: "" });
  const [auditId, setAuditId] = useState<string | null>(null);
  const [sources, setSources] = useState<readonly UploadedSource[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [noticesOpen, setNoticesOpen] = useState(false);
  const [layout, setLayout] = useState({ left: 320, right: 360, leftCollapsed: false, rightCollapsed: false });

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
    () => filter.execute({
      selectedTopicIds: topics,
      board: filters.board || undefined,
      year: filters.year ? Number(filters.year) : undefined,
      status: (filters.status || undefined) as QuestionStatus | undefined,
    }),
    [filter, topics, filters]
  );
  const matches = useAsyncData(runFilter);

  const boards = useMemo(() => [...new Set((all.data ?? []).map((q) => q.board))], [all.data]);
  const years = useMemo(() => [...new Set((all.data ?? []).map((q) => q.year))].sort((a, b) => b - a), [all.data]);
  const topicTitles = useMemo(
    () => topics.flatMap((id) => {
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

  const upload = async (name: string, onProgress: (p: number, s: string) => void) => {
    const out = await importPdf.execute(name, (p) => onProgress(p.percent, p.stage));
    setSources((s) => [...s, { name, extracted: out.length }]);
    refreshBank();
  };

  const onGenerated = (qs: readonly ExamQuestion[]) => {
    refreshBank();
    if (qs[0]) setAuditId(qs[0].id);
  };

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
      <main className="flex min-h-0 flex-1 gap-1">
        {!focusMode && (
          <ResizablePanel title="Fontes" icon="library_books" side="left" width={layout.left} collapsed={layout.leftCollapsed}
            onWidthChange={(left) => setLayout((l) => ({ ...l, left }))}
            onToggle={() => setLayout((l) => ({ ...l, leftCollapsed: !l.leftCollapsed }))}>
            <SourcesPanel tree={tree.data ?? []} selectedTopicIds={topics} onTopicsChange={setTopics}
              filters={filters} onFiltersChange={setFilters} boards={boards} years={years} sources={sources} onUpload={upload} />
          </ResizablePanel>
        )}

        <section aria-label="Workspace" className="mx-1 flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-3xl bg-white/60 ring-1 ring-slate-200">
          {!focusMode && (
            <div role="tablist" aria-label="Estúdio" className="flex gap-1 overflow-x-auto p-2">
              {TABS.map((t) => (
                <button key={t.id} role="tab" type="button" id={`tab-${t.id}`} aria-selected={tab === t.id} aria-controls={`panel-${t.id}`}
                  onClick={() => setTab(t.id)}
                  className={`flex shrink-0 items-center gap-2 rounded-full px-4 py-2 text-sm font-medium ${tab === t.id ? "bg-indigo-100 text-indigo-800" : "text-slate-600 hover:bg-slate-100"}`}>
                  <span aria-hidden="true" className="material-symbols-outlined text-lg">{t.icon}</span>{t.label}
                </button>
              ))}
            </div>
          )}
          <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="min-h-0 flex-1 overflow-y-auto p-4">
            {tab === "exam" && (
              <ExamTab
                focusMode={focusMode}
                onFocusModeChange={setFocusMode}
                bankRevision={bankRevision}
                notices={notices.data ?? []}
                onAttemptRecorded={() => setAnalyticsRevision((r) => r + 1)}
              />
            )}
            {tab === "explorer" && (
              <QuestionExplorer matches={matches.data ?? []} loading={matches.loading} selectedForAudit={auditId}
                onAudit={setAuditId} />
            )}
            {tab === "generator" && (
              <GeneratorTab selectedTopicIds={topics} topicTitles={topicTitles} onGenerated={onGenerated} onAudit={setAuditId} />
            )}
            {tab === "analytics" && (
              <AnalyticsTab notices={notices.data ?? []} revision={analyticsRevision} />
            )}
          </div>
        </section>

        {!focusMode && (
          <ResizablePanel title="Quality Studio" icon="rule" side="right" width={layout.right} collapsed={layout.rightCollapsed}
            onWidthChange={(right) => setLayout((l) => ({ ...l, right }))}
            onToggle={() => setLayout((l) => ({ ...l, rightCollapsed: !l.rightCollapsed }))}>
            <QualityStudio questionId={auditId} onQuestionUpdated={refreshBank} />
          </ResizablePanel>
        )}
      </main>

      {noticesOpen && (
        <PublicNoticeModal notices={notices.data ?? []} onChanged={notices.reload} onClose={() => setNoticesOpen(false)} />
      )}
      {settingsOpen && (
        <ProviderSettingsModal profiles={profiles.data?.list ?? []} activeId={profiles.data?.activeId ?? null}
          onChanged={profiles.reload} onClose={() => setSettingsOpen(false)} />
      )}
    </div>
  );
}

export interface NotebookAppProps {
  readonly title?: string;
  readonly services?: AppServices;
}

export function NotebookApp({ title = "Concurso Base: TCE-GO / Engenharia de Questões", services }: NotebookAppProps) {
  const [fallback] = useState(() => services ?? createServices());
  return (
    <ServicesProvider services={services ?? fallback}>
      <Notebook title={title} />
    </ServicesProvider>
  );
}
