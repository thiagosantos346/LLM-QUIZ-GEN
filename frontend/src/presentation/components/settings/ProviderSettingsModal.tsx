// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useState, type FormEvent } from "react";
import { PROVIDER_PRESETS } from "@/application";
import type { LlmProviderProfile, PipelineRole, ProviderKind } from "@/domain";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";
import { LocalLlmPanel } from "./LocalLlmPanel";

const ROLES: ReadonlyArray<{ value: PipelineRole; label: string }> = [
  { value: "generator", label: "Gerador" }, { value: "blind_solver", label: "Blind Solver" }, { value: "auditor", label: "Auditor" },
];

interface FormState {
  id: string | null; name: string; kind: ProviderKind; baseUrl: string; apiKey: string; modelId: string; role: PipelineRole;
}
const empty: FormState = {
  id: null, name: "", kind: "openrouter", baseUrl: PROVIDER_PRESETS.openrouter.baseUrl, apiKey: "", modelId: "", role: "generator",
};

export interface ProviderSettingsModalProps {
  readonly profiles: readonly LlmProviderProfile[];
  readonly activeId: string | null;
  readonly onChanged: () => void;
  readonly onClose: () => void;
}

const field = "w-full rounded-xl bg-slate-50 px-3 py-2 text-sm ring-1 ring-slate-200 focus:outline-none focus:ring-indigo-400";

export function ProviderSettingsModal({ profiles, activeId, onChanged, onClose }: ProviderSettingsModalProps) {
  const { providers } = useServices();
  const [section, setSection] = useState<"profiles" | "local">("profiles");
  const [form, setForm] = useState<FormState>(empty);
  const [error, setError] = useState<string | null>(null);
  const patch = (p: Partial<FormState>) => setForm((f) => ({ ...f, ...p }));

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const { id, ...rest } = form;
      if (id) await providers.update({ id, ...rest });
      else await providers.add(rest);
      setForm(empty);
      onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao salvar.");
    }
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4">
      <div role="dialog" aria-modal="true" aria-labelledby="providers-title"
        className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-3xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="providers-title" className="font-display text-xl font-bold text-slate-900">Configurações de Modelos</h2>
          <button type="button" onClick={onClose} aria-label="Fechar configurações" className="rounded-full p-2 hover:bg-slate-100">
            <MaterialIcon name="close" />
          </button>
        </div>
        <p className="mb-4 text-xs text-slate-500">Conectores compatíveis com a API da OpenAI e gerenciamento do motor local Ollama (GTX 1650 · 4 GB VRAM).</p>

        <div role="tablist" aria-label="Seções de modelos" className="mb-5 flex gap-2 border-b border-slate-200 pb-3">
          <button
            type="button"
            role="tab"
            aria-selected={section === "profiles"}
            onClick={() => setSection("profiles")}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold ${
              section === "profiles" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            Perfis & Endpoints
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={section === "local"}
            onClick={() => setSection("local")}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold ${
              section === "local" ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
            }`}
          >
            Motor Local (GTX 1650 • 4 GB VRAM)
          </button>
        </div>

        {section === "local" ? (
          <LocalLlmPanel profiles={profiles} onChanged={onChanged} />
        ) : (
          <>
            <ul aria-label="Perfis configurados" className="mb-6 space-y-2">
          {profiles.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-2 rounded-2xl p-3 text-sm ring-1 ring-slate-200">
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-slate-800">{p.name} {p.id === activeId && <span className="ml-1 rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">ativo</span>}</p>
                <p className="truncate font-mono text-xs text-slate-500">{p.baseUrl} · {p.modelId}</p>
              </div>
              <button type="button" onClick={() => void providers.setActive(p.id).then(onChanged)} className="rounded-full px-3 py-1 text-xs ring-1 ring-slate-300 hover:bg-slate-50" aria-label={`Ativar ${p.name}`}>Ativar</button>
              <button type="button" onClick={() => setForm({ id: p.id, name: p.name, kind: p.kind, baseUrl: p.baseUrl, apiKey: p.apiKey, modelId: p.modelId, role: p.role })} className="rounded-full px-3 py-1 text-xs ring-1 ring-slate-300 hover:bg-slate-50" aria-label={`Editar ${p.name}`}>Editar</button>
              <button type="button" onClick={() => void providers.remove(p.id).then(onChanged)} className="rounded-full px-3 py-1 text-xs text-red-700 ring-1 ring-red-200 hover:bg-red-50" aria-label={`Remover ${p.name}`}>Remover</button>
            </li>
          ))}
        </ul>

        <form onSubmit={(e) => void submit(e)} aria-label="Formulário de perfil" className="grid gap-3 sm:grid-cols-2">
          <h3 className="font-display text-sm font-bold text-slate-800 sm:col-span-2">{form.id ? "Editar perfil" : "Novo perfil"}</h3>
          <label className="space-y-1 text-xs font-medium text-slate-600">Nome
            <input className={field} value={form.name} onChange={(e) => patch({ name: e.target.value })} required />
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">Provedor
            <select className={field} value={form.kind}
              onChange={(e) => { const kind = e.target.value as ProviderKind; patch({ kind, baseUrl: PROVIDER_PRESETS[kind].baseUrl }); }}>
              {(Object.keys(PROVIDER_PRESETS) as ProviderKind[]).map((k) => <option key={k} value={k}>{PROVIDER_PRESETS[k].label}</option>)}
            </select>
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600 sm:col-span-2">Base URL
            <input className={`${field} font-mono`} value={form.baseUrl} onChange={(e) => patch({ baseUrl: e.target.value })} required />
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">API Key
            <input type="password" autoComplete="off" className={`${field} font-mono`} value={form.apiKey} onChange={(e) => patch({ apiKey: e.target.value })} />
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">Model ID
            <input className={`${field} font-mono`} value={form.modelId} onChange={(e) => patch({ modelId: e.target.value })} required />
          </label>
          <label className="space-y-1 text-xs font-medium text-slate-600">Papel no pipeline
            <select className={field} value={form.role} onChange={(e) => patch({ role: e.target.value as PipelineRole })}>
              {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
            </select>
          </label>
          <div className="flex items-end gap-2">
            <button type="submit" className="rounded-full bg-indigo-600 px-5 py-2 text-sm font-semibold text-white hover:bg-indigo-700">Salvar perfil</button>
            {form.id && <button type="button" onClick={() => setForm(empty)} className="rounded-full px-4 py-2 text-sm ring-1 ring-slate-300">Cancelar</button>}
          </div>
          {error && <p role="alert" className="text-sm text-red-600 sm:col-span-2">{error}</p>}
        </form>
          </>
        )}
      </div>
    </div>
  );
}
