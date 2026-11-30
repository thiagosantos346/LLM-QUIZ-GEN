// SPDX-License-Identifier: AGPL-3.0-only

import { resolveDefaultBaseUrl } from "./apiClient";

export type LocalPipelineRoleId = "embeddings" | "generation" | "blind_solver" | "vision_enricher";

export interface LoadedModelDto {
  readonly name: string;
  readonly size_vram_mb: number;
  readonly size_total_mb: number;
}

export interface InstalledModelDto {
  readonly name: string;
  readonly size_mb: number;
  readonly modified_at: string;
}

export interface HardwarePresetDto {
  readonly model_name: string;
  readonly label: string;
  readonly role: LocalPipelineRoleId;
  readonly vram_estimate_mb: number;
  readonly size_gb: number;
  readonly speed_hint: string;
  readonly description: string;
  readonly is_installed: boolean;
}

export interface LocalRuntimeStatusDto {
  readonly online: boolean;
  readonly endpoint: string;
  readonly vram_total_mb: number;
  readonly vram_used_mb: number;
  readonly loaded_models: readonly LoadedModelDto[];
  readonly installed_models: readonly InstalledModelDto[];
  readonly presets: readonly HardwarePresetDto[];
}

export interface ModelPullProgressDto {
  readonly model_name: string;
  readonly status: string;
  readonly completed_bytes: number;
  readonly total_bytes: number;
  readonly percent: number;
  readonly error: string | null;
}

export const FALLBACK_GTX_1650_PRESETS: readonly HardwarePresetDto[] = [
  {
    model_name: "nomic-embed-text",
    label: "Nomic Embed Text (RAG Local)",
    role: "embeddings",
    vram_estimate_mb: 320,
    size_gb: 0.3,
    speed_hint: "Ultra rápido (~15 ms/chunk)",
    description: "Embeddings vetoriais locais com custo zero e ~320 MB de VRAM.",
    is_installed: false,
  },
  {
    model_name: "qwen3:4b",
    label: "Qwen 3 4B (Blind Solver / Raciocínio)",
    role: "blind_solver",
    vram_estimate_mb: 2800,
    size_gb: 2.5,
    speed_hint: "Rápido (~35 tok/s na GTX 1650)",
    description: "100% residente nos 4 GB de VRAM com KV Cache q8_0 para auditoria cega.",
    is_installed: false,
  },
  {
    model_name: "qwen2.5vl:3b",
    label: "Qwen 2.5 VL 3B (Visão / Diagramas)",
    role: "vision_enricher",
    vram_estimate_mb: 2600,
    size_gb: 2.3,
    speed_hint: "Rápido (~30 tok/s)",
    description: "Extração e descrição multimodal de gráficos, tabelas e diagramas.",
    is_installed: false,
  },
  {
    model_name: "qwen2.5:7b",
    label: "Qwen 2.5 7B (Híbrido GPU + RAM)",
    role: "generation",
    vram_estimate_mb: 3700,
    size_gb: 4.7,
    speed_hint: "Moderado (22 camadas GPU + 16 GB RAM)",
    description: "Maior capacidade para geração usando offloading parcial seguro (sem OOM).",
    is_installed: false,
  },
];

export const FALLBACK_LOCAL_STATUS: LocalRuntimeStatusDto = {
  online: false,
  endpoint: "http://127.0.0.1:11434",
  vram_total_mb: 4096,
  vram_used_mb: 0,
  loaded_models: [],
  installed_models: [],
  presets: FALLBACK_GTX_1650_PRESETS,
};

export interface ILocalLlmGateway {
  getStatus(): Promise<LocalRuntimeStatusDto>;
  updateModel(modelName: string): Promise<ModelPullProgressDto>;
  getUpdateProgress(modelName: string): Promise<ModelPullProgressDto>;
  getRoleBindings(): Promise<Partial<Record<LocalPipelineRoleId, string>>>;
  setRoleBinding(
    role: LocalPipelineRoleId,
    profileId: string
  ): Promise<Partial<Record<LocalPipelineRoleId, string>>>;
}

export class HttpLocalLlmGateway implements ILocalLlmGateway {
  readonly baseUrl: string;
  private readonly fetchFn: typeof fetch;

  constructor(options: { baseUrl?: string; fetchImpl?: typeof fetch } = {}) {
    this.baseUrl = resolveDefaultBaseUrl(options.baseUrl);
    const rawFetch = options.fetchImpl ?? globalThis.fetch;
    this.fetchFn = (...args) => rawFetch(...args);
  }

  async getStatus(): Promise<LocalRuntimeStatusDto> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/local-llm/status`);
      if (!resp.ok) return FALLBACK_LOCAL_STATUS;
      return (await resp.json()) as LocalRuntimeStatusDto;
    } catch {
      return FALLBACK_LOCAL_STATUS;
    }
  }

  async updateModel(modelName: string): Promise<ModelPullProgressDto> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/local-llm/models/update`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model_name: modelName }),
    });
    if (!resp.ok) throw new Error(`Falha ao atualizar ${modelName} (HTTP ${resp.status}).`);
    return (await resp.json()) as ModelPullProgressDto;
  }

  async getUpdateProgress(modelName: string): Promise<ModelPullProgressDto> {
    const resp = await this.fetchFn(
      `${this.baseUrl}/api/v1/local-llm/models/update/${encodeURIComponent(modelName)}`
    );
    if (!resp.ok) {
      return {
        model_name: modelName,
        status: "idle",
        completed_bytes: 0,
        total_bytes: 0,
        percent: 0,
        error: null,
      };
    }
    return (await resp.json()) as ModelPullProgressDto;
  }

  async getRoleBindings(): Promise<Partial<Record<LocalPipelineRoleId, string>>> {
    try {
      const resp = await this.fetchFn(`${this.baseUrl}/api/v1/local-llm/roles`);
      if (!resp.ok) return {};
      const data = (await resp.json()) as {
        bindings: Partial<Record<LocalPipelineRoleId, string>>;
      };
      return data.bindings ?? {};
    } catch {
      return {};
    }
  }

  async setRoleBinding(
    role: LocalPipelineRoleId,
    profileId: string
  ): Promise<Partial<Record<LocalPipelineRoleId, string>>> {
    const resp = await this.fetchFn(`${this.baseUrl}/api/v1/local-llm/roles`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role, profile_id: profileId }),
    });
    if (!resp.ok) throw new Error(`Falha ao atribuir papel ${role} (HTTP ${resp.status}).`);
    const data = (await resp.json()) as {
      bindings: Partial<Record<LocalPipelineRoleId, string>>;
    };
    return data.bindings ?? {};
  }
}

export class InMemoryLocalLlmGateway implements ILocalLlmGateway {
  private installed: InstalledModelDto[] = [
    { name: "nomic-embed-text:latest", size_mb: 274, modified_at: "2026-11-30T10:00:00Z" },
    { name: "qwen3:4b", size_mb: 2560, modified_at: "2026-11-30T10:05:00Z" },
    { name: "llama3.2:3b", size_mb: 2048, modified_at: "2026-11-30T10:10:00Z" },
  ];
  private bindings: Partial<Record<LocalPipelineRoleId, string>> = {};

  async getStatus(): Promise<LocalRuntimeStatusDto> {
    const names = new Set(this.installed.map((m) => m.name));
    const hasModel = (modelName: string) =>
      names.has(modelName) ||
      names.has(`${modelName}:latest`) ||
      this.installed.some((m) => m.name.split(":")[0] === modelName && !modelName.includes(":"));

    return {
      online: true,
      endpoint: "http://127.0.0.1:11434",
      vram_total_mb: 4096,
      vram_used_mb: 320,
      loaded_models: [{ name: "nomic-embed-text:latest", size_vram_mb: 320, size_total_mb: 320 }],
      installed_models: this.installed,
      presets: FALLBACK_GTX_1650_PRESETS.map((p) => ({
        ...p,
        is_installed: hasModel(p.model_name),
      })),
    };
  }

  async updateModel(modelName: string): Promise<ModelPullProgressDto> {
    if (!this.installed.some((m) => m.name === modelName)) {
      this.installed = [
        ...this.installed,
        { name: modelName, size_mb: 2300, modified_at: new Date().toISOString() },
      ];
    }
    return {
      model_name: modelName,
      status: "completed",
      completed_bytes: 100,
      total_bytes: 100,
      percent: 100,
      error: null,
    };
  }

  async getUpdateProgress(modelName: string): Promise<ModelPullProgressDto> {
    return this.updateModel(modelName);
  }

  async getRoleBindings(): Promise<Partial<Record<LocalPipelineRoleId, string>>> {
    return { ...this.bindings };
  }

  async setRoleBinding(
    role: LocalPipelineRoleId,
    profileId: string
  ): Promise<Partial<Record<LocalPipelineRoleId, string>>> {
    this.bindings = { ...this.bindings, [role]: profileId };
    return { ...this.bindings };
  }
}
