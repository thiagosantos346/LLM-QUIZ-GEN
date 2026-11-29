// SPDX-License-Identifier: AGPL-3.0-only

import {
  AlternativeSet,
  ExamQuestion,
  type DistractorJustification,
  type IQuestionGeneratorGateway,
} from "@/domain";
import { delay } from "../delay";

const LETTERS = ["A", "B", "C", "D", "E"] as const;

export interface FakeGeneratorOptions {
  readonly latencyMs?: number;
  readonly unsolvableIds?: readonly string[];
  readonly justifications?: Readonly<Record<string, readonly DistractorJustification[]>>;
}

export class FakeQuestionGeneratorGateway implements IQuestionGeneratorGateway {
  private counter = 0;
  private readonly latency: number;
  private readonly unsolvable: Set<string>;
  private readonly justifications: Map<string, readonly DistractorJustification[]>;

  constructor(options: FakeGeneratorOptions = {}) {
    this.latency = options.latencyMs ?? 0;
    this.unsolvable = new Set(options.unsolvableIds ?? ["gen-seed-2"]);
    this.justifications = new Map(Object.entries(options.justifications ?? {}));
  }

  async generate(request: Parameters<IQuestionGeneratorGateway["generate"]>[0]): Promise<readonly ExamQuestion[]> {
    await delay(this.latency);
    const out: ExamQuestion[] = [];
    for (let i = 0; i < request.quantity; i++) {
      this.counter += 1;
      const id = `gen-${request.board.toLowerCase()}-${this.counter}`;
      const n = request.alternativeCount;
      const answerIndex = this.counter % n;
      const letters = LETTERS.slice(0, n);
      const binary = n === 2;
      const texts = letters.map((_, idx) =>
        binary
          ? idx === 0
            ? "Certo"
            : "Errado"
          : `Alternativa ${idx === answerIndex ? "correta" : "plausível"} ${idx + 1} sobre o tema ${this.counter}`
      );
      const alternatives = AlternativeSet.create(
        letters.map((letter, idx) => ({ letter, text: texts[idx]! }))
      );
      const answer = letters[answerIndex]!;
      out.push(
        ExamQuestion.create({
          id,
          board: request.board,
          year: new Date().getFullYear(),
          organ: "TCE-GO",
          role: "Analista de Controle Externo",
          discipline: "Gerada",
          topicIds: request.topicIds,
          status: "generated",
          origin: "generated",
          statement: `[${request.bloomLevel}] Questão simulada ${this.counter} no estilo ${request.board}: assinale a alternativa correta.`,
          alternatives,
          answer,
        })
      );
      this.justifications.set(
        id,
        letters
          .filter((l) => l !== answer)
          .map((letter) => ({
            letter,
            cognitiveError: "Erro conceitual simulado",
            rationale: `Distrator ${letter} representa uma confusão comum no tema.`,
          }))
      );
    }
    return out;
  }

  async regenerateDistractors(
    question: ExamQuestion,
    letters: readonly (typeof LETTERS)[number][]
  ): Promise<ExamQuestion> {
    await delay(this.latency);
    const target = question.alternatives.get(question.answer).text.length;
    const set = new Set(letters.filter((l) => l !== question.answer));
    const inputs = question.alternatives.items.map((alt) => {
      if (!set.has(alt.letter)) return { letter: alt.letter, text: alt.text.raw };
      const stem = `Hipótese ${alt.letter} reformulada com plausibilidade técnica`;
      const text = stem.length >= target ? stem.slice(0, Math.max(target, 1)) : stem.padEnd(target, ".");
      return { letter: alt.letter, text: `${text.trimEnd()} (${alt.letter})` };
    });
    this.unsolvable.delete(question.id);
    this.justifications.set(
      question.id,
      question.distractorLetters.map((letter) => ({
        letter,
        cognitiveError: set.has(letter) ? "Distrator reformulado" : "Erro conceitual mantido",
        rationale: `Distrator ${letter} revisado para eliminar pistas de forma ou absolutismo.`,
      }))
    );
    return question.with({ alternatives: AlternativeSet.create(inputs) });
  }

  async explainDistractors(question: ExamQuestion): Promise<readonly DistractorJustification[]> {
    await delay(this.latency / 2);
    return this.justifications.get(question.id) ?? [];
  }

  async blindSolve(question: ExamQuestion): Promise<(typeof LETTERS)[number] | null> {
    await delay(this.latency / 2);
    if (this.unsolvable.has(question.id)) return question.distractorLetters[0] ?? null;
    return question.answer;
  }
}
