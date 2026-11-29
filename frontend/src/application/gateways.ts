// SPDX-License-Identifier: AGPL-3.0-only

import type { IQuestionGeneratorGateway, LlmProviderProfile, ProviderKind } from "@/domain";

export const PROVIDER_PRESETS: Readonly<Record<ProviderKind, { label: string; baseUrl: string }>> = {
  openrouter: { label: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1" },
  groq: { label: "Groq", baseUrl: "https://api.groq.com/openai/v1" },
  ollama: { label: "Ollama (local)", baseUrl: "http://localhost:11434/v1" },
  cliproxyapi: { label: "CLIProxyAPI", baseUrl: "http://localhost:8317/v1" },
  custom: { label: "Endpoint Custom", baseUrl: "" },
};

export type GatewayCreator = (profile: LlmProviderProfile) => IQuestionGeneratorGateway;

/** Factory: builds OpenAI-compatible gateway adapters per provider kind (no cloud vendor coupling). */
export class LlmGatewayFactory {
  private readonly creators = new Map<ProviderKind, GatewayCreator>();

  constructor(fallback?: GatewayCreator) {
    if (fallback) {
      (Object.keys(PROVIDER_PRESETS) as ProviderKind[]).forEach((k) => this.creators.set(k, fallback));
    }
  }

  register(kind: ProviderKind, creator: GatewayCreator): this {
    this.creators.set(kind, creator);
    return this;
  }

  create(profile: LlmProviderProfile): IQuestionGeneratorGateway {
    const creator = this.creators.get(profile.kind);
    if (!creator) throw new Error(`No gateway registered for provider kind "${profile.kind}".`);
    return creator(profile);
  }
}

import type {
  AlternativeLetter, DistractorJustification, ExamQuestion, GenerationRequest,
} from "@/domain";

/** Adapter: routes every call to the gateway of the currently active provider profile. */
export class ActiveProfileGateway implements IQuestionGeneratorGateway {
  constructor(
    private readonly factory: LlmGatewayFactory,
    private readonly resolveActive: () => Promise<LlmProviderProfile | null>
  ) {}

  private async current(): Promise<IQuestionGeneratorGateway> {
    const profile = await this.resolveActive();
    if (!profile) throw new Error("Nenhum perfil LLM ativo. Configure um provedor.");
    return this.factory.create(profile);
  }

  async generate(request: GenerationRequest): Promise<readonly ExamQuestion[]> {
    return (await this.current()).generate(request);
  }
  async regenerateDistractors(q: ExamQuestion, letters: readonly AlternativeLetter[]): Promise<ExamQuestion> {
    return (await this.current()).regenerateDistractors(q, letters);
  }
  async explainDistractors(q: ExamQuestion): Promise<readonly DistractorJustification[]> {
    return (await this.current()).explainDistractors(q);
  }
  async blindSolve(q: ExamQuestion): Promise<AlternativeLetter | null> {
    return (await this.current()).blindSolve(q);
  }
}
