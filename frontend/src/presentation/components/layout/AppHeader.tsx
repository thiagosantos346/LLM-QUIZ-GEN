// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import type { LlmProviderProfile } from "@/domain";
import { MaterialIcon } from "../shared/MaterialIcon";

export interface AppHeaderProps {
  readonly title: string;
  readonly profiles: readonly LlmProviderProfile[];
  readonly activeId: string | null;
  readonly onSelectProfile: (id: string) => void;
  readonly onOpenNotices: () => void;
  readonly onOpenSettings: () => void;
}

export function AppHeader({
  title,
  profiles,
  activeId,
  onSelectProfile,
  onOpenNotices,
  onOpenSettings,
}: AppHeaderProps) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3 px-2 py-1">
      <div className="flex items-center gap-3">
        <span className="grid size-10 place-items-center rounded-2xl bg-indigo-600 text-white">
          <MaterialIcon name="auto_stories" />
        </span>
        <h1 className="font-display text-lg font-bold tracking-tight text-slate-900">{title}</h1>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-sm text-slate-600 ring-1 ring-slate-200">
          <MaterialIcon name="neurology" className="text-indigo-600" />
          <span className="sr-only">Perfil LLM ativo</span>
          <select
            aria-label="Perfil LLM ativo"
            value={activeId ?? ""}
            onChange={(e) => onSelectProfile(e.target.value)}
            className="bg-transparent font-medium text-slate-800 focus:outline-none"
          >
            {activeId === null && <option value="">Nenhum perfil</option>}
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} · {p.modelId}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={onOpenNotices}
          className="flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50"
        >
          <MaterialIcon name="menu_book" /> Gerenciar Editais
        </button>
        <button
          type="button"
          onClick={onOpenSettings}
          className="flex items-center gap-2 rounded-full bg-white px-4 py-2 text-sm font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50"
        >
          <MaterialIcon name="settings" /> Configurações de Modelos
        </button>
      </div>
    </header>
  );
}
