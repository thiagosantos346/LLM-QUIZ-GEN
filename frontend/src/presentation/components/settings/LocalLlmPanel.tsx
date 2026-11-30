// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useEffect, useState } from "react";
import type { LlmProviderProfile } from "@/domain";
import type {
  LocalPipelineRoleId,
  LocalRuntimeStatusDto,
  ModelPullProgressDto,
} from "@/infrastructure";
import { useServices } from "../../composition/services";
import { MaterialIcon } from "../shared/MaterialIcon";

const PIPELINE_ROLES: ReadonlyArray<{ id: LocalPipelineRoleId; label: string }> = [
  { id: "embeddings", label: "Embeddings (RAG)" },
  { id: "generation", label: "Geração de Questões" },
  { id: "blind_solver", label: "Auditor (Blind Solver)" },
  { id: "vision_enricher", label: "Visão (Imagens)" },
];

export interface LocalLlmPanelProps {
  readonly profiles: readonly LlmProviderProfile[];
  readonly onChanged: () => void;
}

export function LocalLlmPanel({ profiles, onChanged }: LocalLlmPanelProps) {
  const { localLlm, providers } = useServices();
  const [status, setStatus] = useState<LocalRuntimeStatusDto | null>(null);
  const [bindings, setBindings] = useState<Partial<Record<LocalPipelineRoleId, string>>>({});
  const [updates, setUpdates] = useState<Record<string, ModelPullProgressDto>>({});
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    const [st, b] = await Promise.all([localLlm.getStatus(), localLlm.getRoleBindings()]);
    setStatus(st);
    setBindings(b);
  };

  useEffect(() => {
    let cancelled = false;
    void Promise.all([localLlm.getStatus(), localLlm.getRoleBindings()]).then(([st, b]) => {
      if (!cancelled) {
        setStatus(st);
        setBindings(b);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [localLlm]);

  const activateModelInRole = async (modelName: string, role?: LocalPipelineRoleId) => {
    setError(null);
    const ollamaProfile = profiles.find((p) => p.kind === "ollama");
    if (ollamaProfile) {
      await providers.update({
        id: ollamaProfile.id,
        name: ollamaProfile.name,
        kind: ollamaProfile.kind,
        baseUrl: ollamaProfile.baseUrl,
        apiKey: ollamaProfile.apiKey,
        modelId: modelName,
        role: ollamaProfile.role,
      });
      if (role) {
        const updatedBindings = await localLlm.setRoleBinding(role, ollamaProfile.id);
        setBindings(updatedBindings);
      }
      onChanged();
    }
  };

  const handleUpdateModel = async (modelName: string) => {
    setError(null);
    try {
      const prog = await localLlm.updateModel(modelName);
      setUpdates((prev) => ({ ...prev, [modelName]: prog }));
      if (prog.status !== "completed" && prog.status !== "failed") {
        const latest = await localLlm.getUpdateProgress(modelName);
        setUpdates((prev) => ({ ...prev, [modelName]: latest }));
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : `Falha ao atualizar ${modelName}.`);
    }
  };

  const handleRoleChange = async (role: LocalPipelineRoleId, profileId: string) => {
    setError(null);
    try {
      const updated = await localLlm.setRoleBinding(role, profileId);
      setBindings(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao atualizar roteamento por papel.");
    }
  };

  if (!status) {
    return <p className="py-4 text-xs text-slate-500">Consultando servidor local via HTTP…</p>;
  }

  const vramPct = Math.min(
    100,
    Math.round((status.vram_used_mb / Math.max(status.vram_total_mb, 1)) * 100)
  );
  const presetBaseNames = new Set(status.presets.map((p) => p.model_name.split(":")[0]));
  const extraModels = status.installed_models.filter(
    (m) => !presetBaseNames.has(m.name.split(":")[0]) && !status.presets.some((p) => p.model_name === m.name)
  );
  const hostDisplay = status.endpoint.replace(/^https?:\/\//, "");

  return (
    <div className="space-y-5">
      <section className="space-y-3 rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold text-slate-700">Conexão HTTP com Ollama Externo</p>
            <p className="font-mono text-xs text-slate-500">{status.endpoint}</p>
          </div>
          <span
            data-testid="local-llm-status-badge"
            className={`rounded-full px-3 py-1 text-xs font-semibold ${
              status.online ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
            }`}
          >
            {status.online
              ? `Conectado em ${hostDisplay}`
              : "Desconectado — execute local-llm/provision.ps1"}
          </span>
        </div>

        <div className="space-y-1">
          <div className="flex items-center justify-between text-xs font-medium text-slate-700">
            <span>VRAM em uso (GTX 1650)</span>
            <span>
              {status.vram_used_mb} / {status.vram_total_mb} MB ({vramPct}%)
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="VRAM utilizada"
            aria-valuenow={status.vram_used_mb}
            aria-valuemin={0}
            aria-valuemax={status.vram_total_mb}
            className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200"
          >
            <div
              className={`h-full transition-all ${vramPct > 85 ? "bg-amber-500" : "bg-indigo-600"}`}
              style={{ width: `${vramPct}%` }}
            />
          </div>
          {status.loaded_models.length > 0 && (
            <p className="text-xs text-slate-600">
              Na GPU agora:{" "}
              {status.loaded_models.map((m) => `${m.name} (${m.size_vram_mb} MB)`).join(", ")}
            </p>
          )}
        </div>
      </section>

      <section className="space-y-2">
        <h3 className="font-display text-sm font-bold text-slate-800">
          Catálogo de Presets Otimizados (GTX 1650 · 4 GB VRAM)
        </h3>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {status.presets.map((preset) => {
            const prog = updates[preset.model_name];
            return (
              <div
                key={preset.model_name}
                className="flex flex-col justify-between gap-2 rounded-2xl bg-white p-3 text-xs ring-1 ring-slate-200"
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{preset.label}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        preset.is_installed
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {preset.is_installed ? "Pronto na Máquina" : "Não Provisionado"}
                    </span>
                  </div>
                  <p className="text-slate-600">{preset.description}</p>
                  <p className="text-[11px] text-slate-500">
                    ~{preset.vram_estimate_mb} MB VRAM · {preset.size_gb} GB · {preset.speed_hint}
                  </p>
                </div>

                {prog && prog.status !== "idle" && (
                  <div className="space-y-1">
                    <div className="flex justify-between text-[11px] text-indigo-700">
                      <span>{prog.status}</span>
                      <span>{prog.percent}%</span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-indigo-100">
                      <div className="h-full bg-indigo-600" style={{ width: `${prog.percent}%` }} />
                    </div>
                  </div>
                )}

                <div className="flex flex-wrap gap-1.5">
                  {preset.is_installed ? (
                    <>
                      <button
                        type="button"
                        onClick={() => void activateModelInRole(preset.model_name, preset.role)}
                        className="flex-1 rounded-xl bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
                        aria-label={`Ativar no Papel (${preset.model_name})`}
                      >
                        Ativar no Papel
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleUpdateModel(preset.model_name)}
                        className="flex items-center gap-1 rounded-xl border border-slate-200 px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        aria-label={`Atualizar Modelo (${preset.model_name})`}
                      >
                        <MaterialIcon name="refresh" className="text-sm" />
                        Atualizar Modelo
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      onClick={() => void handleUpdateModel(preset.model_name)}
                      className="w-full rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                      aria-label={`Baixar / Provisionar (${preset.model_name})`}
                    >
                      Baixar / Provisionar
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {extraModels.length > 0 && (
        <section className="space-y-2 rounded-2xl bg-white p-4 ring-1 ring-slate-200">
          <h3 className="font-display text-sm font-bold text-slate-800">
            Outros Modelos Locais Detectados
          </h3>
          <ul className="space-y-2">
            {extraModels.map((m) => (
              <li
                key={m.name}
                className="flex items-center justify-between gap-2 rounded-xl bg-slate-50 px-3 py-2 text-xs"
              >
                <div>
                  <span className="font-mono font-semibold text-slate-800">{m.name}</span>
                  <span className="ml-2 text-slate-500">{m.size_mb} MB</span>
                </div>
                <button
                  type="button"
                  onClick={() => void activateModelInRole(m.name, "generation")}
                  className="rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-700"
                  aria-label={`Ativar ${m.name} no Papel`}
                >
                  Ativar no Papel
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="space-y-2 rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200">
        <h3 className="font-display text-sm font-bold text-slate-800">
          Atribuição por Papel no Pipeline (Roteamento Simultâneo)
        </h3>
        <div className="grid gap-3 sm:grid-cols-2">
          {PIPELINE_ROLES.map((r) => (
            <label key={r.id} className="space-y-1 text-xs font-medium text-slate-700">
              <span>{r.label}</span>
              <select
                aria-label={r.label}
                value={bindings[r.id] ?? ""}
                onChange={(e) => void handleRoleChange(r.id, e.target.value)}
                className="w-full rounded-xl bg-white px-3 py-2 text-xs ring-1 ring-slate-200"
              >
                <option value="">Usar perfil ativo padrão</option>
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.modelId})
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </section>

      {error && (
        <p role="alert" className="text-xs text-red-600">
          {error}
        </p>
      )}
    </div>
  );
}
