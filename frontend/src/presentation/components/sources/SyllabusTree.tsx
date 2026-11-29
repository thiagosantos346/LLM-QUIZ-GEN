// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import type { SyllabusNode } from "@/domain";

interface Props {
  readonly nodes: readonly SyllabusNode[];
  readonly selected: readonly string[];
  readonly onChange: (ids: readonly string[]) => void;
}

export function SyllabusTree({ nodes, selected, onChange }: Props) {
  const toggle = (node: SyllabusNode) => {
    if (selected.includes(node.id)) {
      onChange(selected.filter((id) => id !== node.id));
    } else {
      const descendants = new Set(node.collectIds());
      onChange([...selected.filter((id) => !descendants.has(id)), node.id]);
    }
  };

  const render = (list: readonly SyllabusNode[], inherited: boolean, depth: number) => (
    <ul className={depth > 0 ? "ml-4 border-l border-slate-200 pl-2" : ""} role={depth === 0 ? "tree" : "group"}>
      {list.map((n) => {
        const own = selected.includes(n.id);
        const checked = own || inherited;
        return (
          <li key={n.id} role="treeitem" aria-selected={checked}>
            <label className={`flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1 text-sm hover:bg-slate-50 ${inherited ? "text-slate-400" : "text-slate-700"}`}>
              <input
                type="checkbox"
                checked={checked}
                disabled={inherited}
                onChange={() => toggle(n)}
                className="mt-0.5 accent-indigo-600"
              />
              <span>{n.title}</span>
            </label>
            {n.children.length > 0 && render(n.children, checked, depth + 1)}
          </li>
        );
      })}
    </ul>
  );

  return <nav aria-label="Árvore do edital">{render(nodes, false, 0)}</nav>;
}
