// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useMemo, useState } from "react";
import { MaterialIcon } from "../../shared/MaterialIcon";
import {
  groupGapTopicsByAxis,
  type GapAxisGroup,
  type GapStatusFilter,
  type TopicGapDto,
} from "./discoveryModels";

export interface DiscoveryGapsTreeProps {
  readonly allTopics: readonly TopicGapDto[];
  readonly loading: boolean;
  readonly selectedTopicIds: readonly string[];
  readonly onToggleTopic: (topicId: string) => void;
  readonly onToggleAxisGroup: (group: GapAxisGroup) => void;
  readonly onClearSelection: () => void;
}

export function DiscoveryGapsTree({
  allTopics,
  loading,
  selectedTopicIds,
  onToggleTopic,
  onToggleAxisGroup,
  onClearSelection,
}: DiscoveryGapsTreeProps) {
  const [gapFilter, setGapFilter] = useState<GapStatusFilter>("ALL");
  const [gapSearch, setGapSearch] = useState("");
  const [expandedAxes, setExpandedAxes] = useState<Record<string, boolean>>({});

  const gapTopics = useMemo(
    () => allTopics.filter((t) => t.status !== "COVERED"),
    [allTopics]
  );

  const groupedGaps = useMemo(
    () => groupGapTopicsByAxis(allTopics, gapTopics, gapFilter, gapSearch),
    [allTopics, gapTopics, gapFilter, gapSearch]
  );

  const allExpanded =
    groupedGaps.length > 0 && groupedGaps.every((g) => Boolean(expandedAxes[g.axisTitle]));

  const toggleAxisCollapse = (axisTitle: string) => {
    setExpandedAxes((prev) => ({ ...prev, [axisTitle]: !prev[axisTitle] }));
  };

  const toggleAllCollapse = () => {
    if (allExpanded) {
      setExpandedAxes({});
    } else {
      const next: Record<string, boolean> = {};
      for (const g of groupedGaps) next[g.axisTitle] = true;
      setExpandedAxes(next);
    }
  };

  return (
    <div className="space-y-2.5 rounded-2xl bg-slate-50 p-3 ring-1 ring-slate-200">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-slate-800">
            {loading
              ? "Analisando lacunas do edital…"
              : gapTopics.length > 0
                ? `Tópicos prioritários sem cobertura suficiente (${gapTopics.length} em ${groupedGaps.length} eixo(s))`
                : "Todos os tópicos possuem ≥ 5 questões — você ainda pode enriquecer o banco!"}
          </span>
        </div>
        <div className="flex items-center gap-3">
          {groupedGaps.length > 1 && (
            <button
              type="button"
              onClick={toggleAllCollapse}
              className="text-[11px] font-medium text-slate-600 hover:text-indigo-700 hover:underline"
            >
              {allExpanded ? "Recolher eixos" : "Expandir eixos"}
            </button>
          )}
          {selectedTopicIds.length > 0 && (
            <button
              type="button"
              onClick={onClearSelection}
              className="text-[11px] font-semibold text-indigo-600 hover:underline"
            >
              Limpar seleção ({selectedTopicIds.length})
            </button>
          )}
        </div>
      </div>

      {gapTopics.length > 0 && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filtrar cobertura">
              {(
                [
                  { id: "ALL", label: `Todos (${gapTopics.length})` },
                  {
                    id: "GAP",
                    label: `Sem questões 0q (${gapTopics.filter((t) => t.status === "GAP").length})`,
                  },
                  {
                    id: "LOW",
                    label: `Baixa <5q (${gapTopics.filter((t) => t.status === "LOW").length})`,
                  },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setGapFilter(f.id)}
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold transition ${
                    gapFilter === f.id
                      ? "bg-indigo-600 text-white"
                      : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-100"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
            <input
              type="search"
              aria-label="Filtrar eixo ou subtópico"
              value={gapSearch}
              onChange={(e) => setGapSearch(e.target.value)}
              placeholder="Filtrar eixo ou subtópico…"
              className="w-full rounded-xl bg-white px-2.5 py-1 text-[11px] text-slate-700 ring-1 ring-slate-200 placeholder:text-slate-400 focus:outline-none focus:ring-indigo-400 sm:w-56"
            />
          </div>

          {groupedGaps.length === 0 ? (
            <p className="rounded-xl bg-white px-3 py-3 text-center text-[11px] text-slate-500 ring-1 ring-slate-200">
              Nenhum eixo ou subtópico corresponde ao filtro atual.
            </p>
          ) : (
            <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {groupedGaps.map((group) => {
                const isExpanded =
                  gapSearch.trim().length > 0 || Boolean(expandedAxes[group.axisTitle]);
                const isCollapsed = !isExpanded;
                const selectedInGroup = group.items.filter((t) =>
                  selectedTopicIds.includes(t.topic_id)
                ).length;
                const allGroupSelected =
                  group.items.length > 0 && selectedInGroup === group.items.length;

                return (
                  <div
                    key={group.axisTitle}
                    className="overflow-hidden rounded-xl bg-white ring-1 ring-slate-200"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 bg-slate-100/70 px-3 py-2">
                      <div className="flex min-w-0 flex-1 items-center gap-2">
                        <input
                          type="checkbox"
                          aria-label={`Selecionar todos os subtópicos de ${group.axisTitle}`}
                          checked={allGroupSelected}
                          ref={(el) => {
                            if (el) {
                              el.indeterminate =
                                selectedInGroup > 0 && selectedInGroup < group.items.length;
                            }
                          }}
                          onChange={() => onToggleAxisGroup(group)}
                          className="shrink-0 accent-indigo-600"
                        />
                        <button
                          type="button"
                          onClick={() => toggleAxisCollapse(group.axisTitle)}
                          aria-expanded={!isCollapsed}
                          className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                        >
                          <MaterialIcon
                            name={isCollapsed ? "chevron_right" : "expand_more"}
                            className="shrink-0 text-base text-slate-500"
                          />
                          <span className="truncate text-xs font-bold text-slate-800" title={group.axisTitle}>
                            {group.axisTitle}
                          </span>
                        </button>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-1 text-[10px] font-semibold">
                        {group.gapCount > 0 && (
                          <span className="rounded-full bg-red-50 px-2 py-0.5 text-red-700 ring-1 ring-red-200">
                            {group.gapCount} sem questões
                          </span>
                        )}
                        {group.lowCount > 0 && (
                          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-amber-800 ring-1 ring-amber-200">
                            {group.lowCount} baixa
                          </span>
                        )}
                        <span className="rounded-full bg-white px-2 py-0.5 text-slate-500 ring-1 ring-slate-200">
                          {group.items.length}/{group.totalInAxis} pendente(s)
                        </span>
                      </div>
                    </div>

                    {!isCollapsed && (
                      <ul className="divide-y divide-slate-100 border-t border-slate-100 pl-5">
                        {group.items.map((t) => {
                          const checked = selectedTopicIds.includes(t.topic_id);
                          return (
                            <li key={t.topic_id}>
                              <label
                                className={`flex cursor-pointer items-start justify-between gap-2 px-3 py-1.5 text-[11px] transition ${
                                  checked
                                    ? "bg-indigo-50/70 font-semibold text-indigo-950"
                                    : "hover:bg-slate-50"
                                }`}
                              >
                                <span className="flex min-w-0 items-start gap-2">
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={() => onToggleTopic(t.topic_id)}
                                    className="mt-0.5 shrink-0 accent-indigo-600"
                                  />
                                  <span className="leading-snug text-slate-700">{t.title}</span>
                                </span>
                                <span
                                  className={`shrink-0 rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ring-1 ${
                                    t.status === "GAP"
                                      ? "bg-red-50 text-red-700 ring-red-200"
                                      : "bg-amber-50 text-amber-800 ring-amber-200"
                                  }`}
                                >
                                  {t.question_count}q
                                </span>
                              </label>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
