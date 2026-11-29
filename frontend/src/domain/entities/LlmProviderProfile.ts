// SPDX-License-Identifier: AGPL-3.0-only

export type ProviderKind = "openrouter" | "groq" | "ollama" | "cliproxyapi" | "custom";
export type PipelineRole = "generator" | "blind_solver" | "auditor";

export interface LlmProviderProfileProps {
  readonly id: string;
  readonly name: string;
  readonly kind: ProviderKind;
  readonly baseUrl: string;
  readonly apiKey: string;
  readonly modelId: string;
  readonly role: PipelineRole;
}

/** Entity: OpenAI-compatible provider configuration. */
export class LlmProviderProfile {
  readonly id: string;
  readonly name: string;
  readonly kind: ProviderKind;
  readonly baseUrl: string;
  readonly apiKey: string;
  readonly modelId: string;
  readonly role: PipelineRole;

  private constructor(p: LlmProviderProfileProps) {
    this.id = p.id;
    this.name = p.name;
    this.kind = p.kind;
    this.baseUrl = p.baseUrl.replace(/\/+$/, "");
    this.apiKey = p.apiKey;
    this.modelId = p.modelId;
    this.role = p.role;
  }

  static create(p: LlmProviderProfileProps): LlmProviderProfile {
    if (!p.name.trim()) throw new Error("Profile name is required.");
    if (!p.modelId.trim()) throw new Error("Model id is required.");
    try {
      const url = new URL(p.baseUrl);
      if (url.protocol !== "http:" && url.protocol !== "https:") throw new Error();
    } catch {
      throw new Error("Invalid baseUrl.");
    }
    return new LlmProviderProfile(p);
  }

  get requiresApiKey(): boolean {
    return this.kind !== "ollama";
  }

  get isFreeTier(): boolean {
    return this.modelId.endsWith(":free");
  }

  toProps(): LlmProviderProfileProps {
    return {
      id: this.id, name: this.name, kind: this.kind, baseUrl: this.baseUrl,
      apiKey: this.apiKey, modelId: this.modelId, role: this.role,
    };
  }
}

