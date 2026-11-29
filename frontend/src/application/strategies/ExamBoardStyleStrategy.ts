// SPDX-License-Identifier: AGPL-3.0-only

import type { BloomLevel, GenerationRequest } from "@/domain";

export type BoardId = "FCC" | "FGV" | "CEBRASPE" | "VERBENA" | "ENEM";

export interface StyleContext {
  readonly topicTitles: readonly string[];
  readonly bloomLevel: BloomLevel;
  readonly quantity: number;
}

/** Strategy: encapsulates the stylistic conventions of an exam board. */
export interface IExamBoardStyleStrategy {
  readonly boardId: BoardId;
  readonly displayName: string;
  readonly alternativeCount: number;
  styleDirectives(): readonly string[];
  buildSystemPrompt(ctx: StyleContext): string;
  toRequest(ctx: StyleContext & { topicIds: readonly string[] }): GenerationRequest;
}

const BLOOM_LABEL: Record<BloomLevel, string> = {
  remember: "lembrar", understand: "compreender", apply: "aplicar",
  analyze: "analisar", evaluate: "avaliar", create: "criar",
};

export abstract class BaseBoardStyleStrategy implements IExamBoardStyleStrategy {
  abstract readonly boardId: BoardId;
  abstract readonly displayName: string;
  readonly alternativeCount: number = 5;
  abstract styleDirectives(): readonly string[];

  buildSystemPrompt(ctx: StyleContext): string {
    return [
      `Você é um elaborador de questões da banca ${this.displayName}.`,
      `Tópicos: ${ctx.topicTitles.join("; ") || "livre"}.`,
      `Nível cognitivo (Bloom): ${BLOOM_LABEL[ctx.bloomLevel]}.`,
      `Gere ${ctx.quantity} questão(ões) com ${this.alternativeCount} alternativas de tamanho equilibrado.`,
      "Diretrizes de estilo:",
      ...this.styleDirectives().map((d) => `- ${d}`),
      "Justifique cada distrator com o erro cognitivo que ele representa.",
    ].join("\n");
  }

  toRequest(ctx: StyleContext & { topicIds: readonly string[] }): GenerationRequest {
    return {
      board: this.boardId,
      topicIds: ctx.topicIds,
      bloomLevel: ctx.bloomLevel,
      quantity: ctx.quantity,
      systemPrompt: this.buildSystemPrompt(ctx),
      alternativeCount: this.alternativeCount,
    };
  }
}

export class FccStyleStrategy extends BaseBoardStyleStrategy {
  readonly boardId = "FCC" as const;
  readonly displayName = "FCC";
  styleDirectives() {
    return [
      "Enunciado direto, em linguagem formal e técnica.",
      "Cobrança literal de texto legal, doutrina e jurisprudência consolidada.",
      "Cinco alternativas (A-E) com um único gabarito.",
    ];
  }
}

export class FgvStyleStrategy extends BaseBoardStyleStrategy {
  readonly boardId = "FGV" as const;
  readonly displayName = "FGV";
  styleDirectives() {
    return [
      "Enunciado contextualizado em caso concreto ou situação-problema.",
      "Exige raciocínio e aplicação, não apenas memorização.",
      "Alternativas longas e plausíveis, sem pistas de extensão.",
    ];
  }
}

export class CebraspeStyleStrategy extends BaseBoardStyleStrategy {
  readonly boardId = "CEBRASPE" as const;
  readonly displayName = "CEBRASPE";
  override readonly alternativeCount = 2;
  styleDirectives() {
    return [
      "Item de julgamento Certo/Errado sobre uma assertiva.",
      "Assertivas erradas alteram um termo-chave da correta.",
      "Evitar pistas absolutas como 'sempre' e 'nunca' sem necessidade.",
    ];
  }
}

export class VerbenaStyleStrategy extends BaseBoardStyleStrategy {
  readonly boardId = "VERBENA" as const;
  readonly displayName = "Instituto Verbena";
  override readonly alternativeCount = 4;
  styleDirectives() {
    return [
      "Enunciado objetivo e de média extensão.",
      "Quatro alternativas (A-D).",
      "Foco em conteúdo básico do edital e legislação seca.",
    ];
  }
}

export class EnemStyleStrategy extends BaseBoardStyleStrategy {
  readonly boardId = "ENEM" as const;
  readonly displayName = "ENEM";
  styleDirectives() {
    return [
      "Texto-base (gráfico, tirinha, reportagem) seguido de comando.",
      "Interdisciplinaridade e contextualização social.",
      "Cinco alternativas homogêneas em extensão.",
    ];
  }
}

export class ExamBoardStyleRegistry {
  private readonly map = new Map<BoardId, IExamBoardStyleStrategy>();

  constructor(strategies: readonly IExamBoardStyleStrategy[] = [
    new FccStyleStrategy(), new FgvStyleStrategy(), new CebraspeStyleStrategy(),
    new VerbenaStyleStrategy(), new EnemStyleStrategy(),
  ]) {
    strategies.forEach((s) => this.map.set(s.boardId, s));
  }

  get(id: BoardId): IExamBoardStyleStrategy {
    const s = this.map.get(id);
    if (!s) throw new Error(`No style strategy for board ${id}`);
    return s;
  }

  all(): readonly IExamBoardStyleStrategy[] {
    return [...this.map.values()];
  }
}
