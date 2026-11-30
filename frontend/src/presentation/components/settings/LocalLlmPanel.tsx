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
  const [pulls, setPulls] = useState<Record<string, ModelPullProgressDto>>({});
  const [busy, setBusy] = useState(false);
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

  const handleStart = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await localLlm.startService();
      setStatus(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao iniciar motor local.");
    } finally {
      setBusy(false);
    }
  };

  const handleStop = async () => {
    setBusy(true);
    setError(null);
    try {
      const next = await localLlm.stopService();
      setStatus(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao parar motor local.");
    } finally {
      setBusy(false);
    }
  };

  const handlePullAndActivate = async (modelName: string) => {
    setError(null);
    try {
      const prog = await localLlm.pullModel(modelName);
      setPulls((prev) => ({ ...prev, [modelName]: prog }));
      if (prog.status !== "completed" && prog.status !== "failed") {
        const latest = await localLlm.getPullProgress(modelName);
        setPulls((prev) => ({ ...prev, [modelName]: latest }));
      }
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
        onChanged();
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : `Falha ao baixar ${modelName}.`);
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
    return <p className="py-4 text-xs text-slate-500">Consultando telemetria da GPU…</p>;
  }

  const vramPct = Math.min(
    100,
    Math.round((status.vram_used_mb / Math.max(status.vram_total_mb, 1)) * 100)
  );
  const statusLabel = status.running
    ? "Rodando"
    : status.installed
      ? "Parado"
      : "Não instalado";

  return (
    <div className="space-y-5">
      <section className="space-y-3 rounded-2xl bg-slate-50 p-4 ring-1 ring-slate-200">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold text-slate-500">{status.gpu_detected}</p>
            <p className="font-mono text-xs text-slate-500">{status.endpoint}</p>
          </div>
          <span
            data-testid="local-llm-status-badge"
            className={`rounded-full px-3 py-1 text-xs font-semibold ${
              status.running
                ? "bg-emerald-100 text-emerald-800"
                : status.installed
                  ? "bg-amber-100 text-amber-800"
                  : "bg-slate-200 text-slate-700"
            }`}
          >
            {statusLabel}
          </span>
        </div>

        <div className="space-y-1">
          <div className="flex items-center justify-between text-xs font-medium text-slate-700">
            <span>VRAM em uso</span>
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

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy || status.running}
            onClick={() => void handleStart()}
            className="flex items-center gap-1.5 rounded-full bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <MaterialIcon name="play_arrow" className="text-base" />
            Iniciar Motor Local Otimizado
          </button>
          <button
            type="button"
            disabled={busy || !status.running}
            onClick={() => void handleStop()}
            className="flex items-center gap-1.5 rounded-full border border-red-200 px-4 py-2 text-xs font-semibold text-red-600 hover:bg-red-50 disabled:opacity-50"
          >
            <MaterialIcon name="stop_circle" className="text-base" />
            Parar Motor (Liberar VRAM)
          </button>
        </div>
      </section>

      <section className="space-y-2">
        <h3 className="font-display text-sm font-bold text-slate-800">
          Catálogo de Presets Otimizados (GTX 1650 · 4 GB VRAM)
        </h3>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {status.presets.map((preset) => {
            const installed = status.available_models.includes(preset.model_name);
            const prog = pulls[preset.model_name];
            return (
              <div
                key={preset.model_name}
                className="flex flex-col justify-between gap-2 rounded-2xl bg-white p-3 text-xs ring-1 ring-slate-200"
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-slate-900">{preset.label}</span>
                    <span className="rounded-full bg-indigo-50 px-2 py-0.5 font-mono text-[11px] text-indigo-700">
                      ~{preset.vram_estimate_mb} MB
                    </span>
                  </div>
                  <p className="text-slate-600">{preset.description}</p>
                  <p className="text-[11px] text-slate-500">
                    {preset.size_gb} GB · {preset.speed_hint}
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

                <button
                  type="button"
                  onClick={() => void handlePullAndActivate(preset.model_name)}
                  className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  {installed ? `Ativar (${preset.model_name})` : `Baixar & Ativar (${preset.model_name})`}
                </button>
              </div>
            );
          })}
        </div>
      </section>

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
