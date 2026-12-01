// SPDX-License-Identifier: AGPL-3.0-only

import { resolveDefaultBaseUrl, resolveFetch } from "./apiClient";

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

export const FALLBACK_GTX_1650_PRESETS: readonly HardwarePresetDto[] = [
  {
    model_name: "deepseek-r1:1.5b",
    label: "DeepSeek R1 Distill 1.5B • Q4_K_M",
    role: "blind_solver",
    vram_estimate_mb: 1100,
    size_gb: 1.1,
    speed_hint: "Ultra rápido (~65 tok/s na GTX 1650)",
    description:
      "100% residente nos 4 GB de VRAM (~1.1 GB) para raciocínio, Blind Solver e geração local rápida.",
    is_installed: false,
  },
  {
    model_name: "nomic-embed-text",
    label: "Nomic Embed Text • RAG Local",
    role: "embeddings",
    vram_estimate_mb: 275,
    size_gb: 0.27,
    speed_hint: "Ultra rápido (~15 ms/chunk)",
    description: "Embeddings vetoriais locais com custo zero e ~275 MB de VRAM.",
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
    this.fetchFn = resolveFetch(options.fetchImpl);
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
  private readonly installed: InstalledModelDto[] = [
    { name: "deepseek-r1:1.5b", size_mb: 1120, modified_at: "2026-12-01T09:00:00Z" },
    { name: "nomic-embed-text:latest", size_mb: 274, modified_at: "2026-12-01T09:01:00Z" },
    { name: "llama3.2:3b", size_mb: 2048, modified_at: "2026-12-01T09:05:00Z" },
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
      vram_used_mb: 1100,
      loaded_models: [{ name: "deepseek-r1:1.5b", size_vram_mb: 1100, size_total_mb: 1120 }],
      installed_models: this.installed,
      presets: FALLBACK_GTX_1650_PRESETS.map((p) => ({
        ...p,
        is_installed: hasModel(p.model_name),
      })),
    };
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
