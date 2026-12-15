// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useMemo, useState } from "react";
import type { SyllabusNode } from "@/domain";
import { MaterialIcon } from "./MaterialIcon";

function normalizeSearch(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

interface TopicSelectionInfo {
  readonly id: string;
  readonly title: string;
  readonly parentTitle: string | null;
}

function findSelectionInfo(
  nodes: readonly SyllabusNode[],
  selectedId: string
): TopicSelectionInfo | null {
  for (const root of nodes) {
    if (root.id === selectedId) {
      return { id: root.id, title: root.title, parentTitle: null };
    }
    for (const child of root.children) {
      if (child.id === selectedId) {
        return { id: child.id, title: child.title, parentTitle: root.title };
      }
      const deep = findSelectionInfo(child.children, selectedId);
      if (deep) return deep;
    }
  }
  return null;
}

export interface SyllabusTopicPickerProps {
  readonly nodes: readonly SyllabusNode[];
  readonly selectedId: string;
  readonly onChange: (topicId: string) => void;
  readonly label?: string;
}

export function SyllabusTopicPicker({
  nodes,
  selectedId,
  onChange,
  label = "Tópico do Edital",
}: SyllabusTopicPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [expandedRoots, setExpandedRoots] = useState<ReadonlySet<string>>(() => {
    const initial = new Set<string>();
    for (const root of nodes) {
      if (root.id === selectedId || root.children.some((c) => c.id === selectedId)) {
        initial.add(root.id);
      }
    }
    if (initial.size === 0 && nodes[0]) initial.add(nodes[0].id);
    return initial;
  });

  const selectedInfo = useMemo(
    () => findSelectionInfo(nodes, selectedId),
    [nodes, selectedId]
  );

  const normQuery = normalizeSearch(query);

  const filteredGroups = useMemo(() => {
    if (!normQuery) {
      return nodes.map((root) => ({
        root,
        children: root.children,
        rootMatches: true,
      }));
    }
    const groups: Array<{
      root: SyllabusNode;
      children: readonly SyllabusNode[];
      rootMatches: boolean;
    }> = [];
    for (const root of nodes) {
      const rootMatches = normalizeSearch(root.title).includes(normQuery);
      const matchingChildren = root.children.filter((c) =>
        normalizeSearch(c.title).includes(normQuery)
      );
      if (rootMatches || matchingChildren.length > 0) {
        groups.push({
          root,
          children: rootMatches ? root.children : matchingChildren,
          rootMatches,
        });
      }
    }
    return groups;
  }, [nodes, normQuery]);

  const toggleRoot = (rootId: string) => {
    setExpandedRoots((prev) => {
      const next = new Set(prev);
      if (next.has(rootId)) next.delete(rootId);
      else next.add(rootId);
      return next;
    });
  };

  const handleSelect = (id: string) => {
    onChange(id);
    setOpen(false);
    setQuery("");
  };

  if (nodes.length === 0) {
    return (
      <div className="space-y-1 text-xs font-medium text-slate-600">
        <span>{label}</span>
        <p className="rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-500 ring-1 ring-slate-200">
          Nenhum tópico estruturado neste edital.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-slate-600">{label}</span>
        <span className="text-[11px] text-slate-400">
          {nodes.length} disciplina(s)
        </span>
      </div>

      {/* Selected topic preview trigger (multi-line, never truncated) */}
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className={`flex w-full items-start justify-between gap-3 rounded-2xl px-3.5 py-2.5 text-left transition ring-1 ${
          open
            ? "bg-indigo-50/60 ring-indigo-400"
            : "bg-slate-50 ring-slate-200 hover:bg-slate-100/70"
        }`}
      >
        <div className="min-w-0 flex-1 space-y-1">
          {selectedInfo?.parentTitle && (
            <span className="inline-block rounded-full bg-indigo-100 px-2 py-0.5 text-[10px] font-semibold text-indigo-800">
              {selectedInfo.parentTitle}
            </span>
          )}
          <p className="whitespace-normal break-words text-xs font-semibold leading-snug text-slate-800">
            {selectedInfo?.title ?? "Selecione um tópico do edital…"}
          </p>
        </div>
        <span className="mt-0.5 flex shrink-0 items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-indigo-700 ring-1 ring-indigo-200">
          <MaterialIcon name={open ? "expand_less" : "search"} className="text-sm" />
          {open ? "Fechar" : "Escolher"}
        </span>
      </button>

      {/* Expandable searchable hierarchy panel */}
      {open && (
        <div
          role="region"
          aria-label={`Seletor de ${label}`}
          onKeyDown={(e) => {
            if (e.key === "Escape") setOpen(false);
          }}
          className="space-y-2.5 rounded-2xl border border-indigo-200 bg-white p-3 shadow-md"
        >
          <div className="relative">
            <MaterialIcon
              name="search"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-base text-slate-400"
            />
            <input
              type="search"
              aria-label="Filtrar disciplinas e subtópicos"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar disciplina ou subtópico (ex.: crase, bancos de dados, IA)…"
              autoFocus
              className="w-full rounded-xl bg-slate-50 py-2 pl-9 pr-3 text-xs text-slate-800 ring-1 ring-slate-200 focus:bg-white focus:outline-none focus:ring-indigo-400"
            />
          </div>

          {filteredGroups.length === 0 ? (
            <p className="py-4 text-center text-xs text-slate-500">
              Nenhum tópico encontrado para &ldquo;{query}&rdquo;.
            </p>
          ) : (
            <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {filteredGroups.map(({ root, children }) => {
                const isExpanded = normQuery.length > 0 || expandedRoots.has(root.id);
                const isRootSelected = selectedId === root.id;
                const hasChildren = children.length > 0;

                return (
                  <div
                    key={root.id}
                    className="overflow-hidden rounded-xl border border-slate-200 bg-slate-50/60"
                  >
                    <div className="flex items-center gap-1.5 px-2 py-1.5">
                      {hasChildren ? (
                        <button
                          type="button"
                          onClick={() => toggleRoot(root.id)}
                          aria-expanded={isExpanded}
                          aria-label={`${isExpanded ? "Recolher" : "Expandir"} ${root.title}`}
                          className="flex size-6 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
                        >
                          <MaterialIcon
                            name={isExpanded ? "expand_more" : "chevron_right"}
                            className="text-base"
                          />
                        </button>
                      ) : (
                        <span className="size-6 shrink-0" aria-hidden="true" />
                      )}

                      <button
                        type="button"
                        onClick={() => handleSelect(root.id)}
                        className={`flex min-w-0 flex-1 items-start justify-between gap-2 rounded-lg px-2 py-1 text-left text-xs transition ${
                          isRootSelected
                            ? "bg-indigo-600 font-semibold text-white"
                            : "font-semibold text-slate-800 hover:bg-indigo-50 hover:text-indigo-900"
                        }`}
                      >
                        <span className="whitespace-normal break-words leading-snug">
                          {root.title}
                        </span>
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                            isRootSelected
                              ? "bg-indigo-500 text-white"
                              : "bg-white text-slate-500 ring-1 ring-slate-200"
                          }`}
                        >
                          {hasChildren ? `${children.length} subtópicos` : "Disciplina"}
                        </span>
                      </button>
                    </div>

                    {hasChildren && isExpanded && (
                      <ul className="space-y-1 border-t border-slate-200/80 bg-white p-2">
                        {children.map((child) => {
                          const isChildSelected = selectedId === child.id;
                          return (
                            <li key={child.id}>
                              <button
                                type="button"
                                onClick={() => handleSelect(child.id)}
                                className={`flex w-full items-start justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs transition ${
                                  isChildSelected
                                    ? "bg-indigo-600 font-semibold text-white shadow-sm"
                                    : "text-slate-700 hover:bg-indigo-50 hover:text-indigo-900"
                                }`}
                              >
                                <span className="whitespace-normal break-words leading-snug">
                                  {child.title}
                                </span>
                                {isChildSelected && (
                                  <MaterialIcon
                                    name="check_circle"
                                    className="mt-0.5 shrink-0 text-sm text-white"
                                  />
                                )}
                              </button>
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
        </div>
      )}
    </div>
  );
}
