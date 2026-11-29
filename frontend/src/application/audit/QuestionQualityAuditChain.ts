// SPDX-License-Identifier: AGPL-3.0-only

import {
  GeneratedItemAudit,
  type AlternativeLetter,
  type AuditFinding,
  type BlindSolverResult,
  type DistractorJustification,
  type ExamQuestion,
} from "@/domain";

export interface AuditState {
  readonly question: ExamQuestion;
  findings: AuditFinding[];
  blindSolver: BlindSolverResult | null;
  lengthRatio: number;
  lengthBiasDetected: boolean;
}

/** Chain of Responsibility: each handler inspects the item and passes it on. */
export abstract class AuditHandler {
  private next: AuditHandler | null = null;

  setNext(next: AuditHandler): AuditHandler {
    this.next = next;
    return next;
  }

  async handle(state: AuditState): Promise<AuditState> {
    await this.inspect(state);
    return this.next ? this.next.handle(state) : state;
  }

  protected abstract inspect(state: AuditState): Promise<void>;
}

export interface LengthBiasOptions {
  readonly maxRatio: number;
  readonly correctLongestTolerance: number;
}

export class LengthBiasValidator extends AuditHandler {
  constructor(
    private readonly options: LengthBiasOptions = { maxRatio: 1.8, correctLongestTolerance: 0.25 }
  ) {
    super();
  }

  protected async inspect(state: AuditState): Promise<void> {
    const { question } = state;
    const m = question.alternatives.lengthMetrics();
    state.lengthRatio = m.ratio;
    const correctDeviation = m.deviations[question.answer] ?? 0;
    const correctIsLongest = m.longestLetter === question.answer;
    if (correctIsLongest && correctDeviation > this.options.correctLongestTolerance) {
      state.lengthBiasDetected = true;
      state.findings.push({
        validator: "LengthBiasValidator", severity: "error", letter: question.answer,
        message: `O gabarito é a alternativa mais longa (${Math.round(correctDeviation * 100)}% acima da média).`,
      });
    } else if (m.ratio > this.options.maxRatio) {
      state.lengthBiasDetected = true;
      state.findings.push({
        validator: "LengthBiasValidator", severity: "warning",
        message: `Razão de tamanho entre alternativas (${m.ratio.toFixed(2)}) excede ${this.options.maxRatio}.`,
      });
    }
  }
}

const ABSOLUTE_TERMS = [
  "sempre", "nunca", "jamais", "somente", "apenas", "exclusivamente",
  "todos", "nenhum", "absolutamente", "em hipótese alguma",
];

export class CaricatureDistractorValidator extends AuditHandler {
  protected async inspect(state: AuditState): Promise<void> {
    const { question } = state;
    const hasAbsolute = (t: string) =>
      ABSOLUTE_TERMS.some((w) => new RegExp(`(^|[^\\p{L}])${w}([^\\p{L}]|$)`, "iu").test(t));
    const correctAbsolute = hasAbsolute(question.alternatives.get(question.answer).text.raw);
    for (const letter of question.distractorLetters) {
      const text = question.alternatives.get(letter).text.raw;
      if (!correctAbsolute && hasAbsolute(text)) {
        state.findings.push({
          validator: "CaricatureDistractorValidator", severity: "warning", letter,
          message: `Distrator ${letter} usa termo absoluto, facilmente descartável (caricato).`,
        });
      }
    }
  }
}

export interface IBlindSolver {
  blindSolve(question: ExamQuestion): Promise<AlternativeLetter | null>;
}

export class BlindSolverValidator extends AuditHandler {
  constructor(private readonly solver: IBlindSolver) {
    super();
  }

  protected async inspect(state: AuditState): Promise<void> {
    const chosen = await this.solver.blindSolve(state.question);
    const expected = state.question.answer;
    const passed = chosen === expected;
    state.blindSolver = { passed, chosen, expected };
    if (!passed) {
      state.findings.push({
        validator: "BlindSolverValidator", severity: "error",
        message: `Blind Solver respondeu ${chosen ?? "nenhuma"}, gabarito é ${expected}: item ambíguo ou incorreto.`,
      });
    }
  }
}

export class QuestionQualityAuditChain {
  private readonly head: AuditHandler;

  constructor(handlers: readonly AuditHandler[]) {
    if (handlers.length === 0) throw new Error("Audit chain requires at least one handler.");
    this.head = handlers[0]!;
    handlers.slice(1).reduce<AuditHandler>((prev, h) => prev.setNext(h), this.head);
  }

  static default(solver: IBlindSolver): QuestionQualityAuditChain {
    return new QuestionQualityAuditChain([
      new LengthBiasValidator(), new CaricatureDistractorValidator(), new BlindSolverValidator(solver),
    ]);
  }

  async run(
    question: ExamQuestion,
    distractors: readonly DistractorJustification[] = []
  ): Promise<GeneratedItemAudit> {
    const state: AuditState = {
      question, findings: [], blindSolver: null, lengthRatio: 1, lengthBiasDetected: false,
    };
    await this.head.handle(state);
    return new GeneratedItemAudit({
      questionId: question.id,
      lengthRatio: state.lengthRatio,
      lengthBiasDetected: state.lengthBiasDetected,
      blindSolver: state.blindSolver,
      distractors,
      findings: state.findings,
    });
  }
}
