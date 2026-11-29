// SPDX-License-Identifier: AGPL-3.0-only

import type { AlternativeLetter } from "../value-objects/AlternativeSet";

export type AuditSeverity = "info" | "warning" | "error";

export interface AuditFinding {
  readonly validator: string;
  readonly severity: AuditSeverity;
  readonly message: string;
  readonly letter?: AlternativeLetter;
}

export interface BlindSolverResult {
  readonly passed: boolean;
  readonly chosen: AlternativeLetter | null;
  readonly expected: AlternativeLetter;
}

export interface DistractorJustification {
  readonly letter: AlternativeLetter;
  readonly cognitiveError: string;
  readonly rationale: string;
}

export interface GeneratedItemAuditProps {
  readonly questionId: string;
  readonly lengthRatio: number;
  readonly lengthBiasDetected: boolean;
  readonly blindSolver: BlindSolverResult | null;
  readonly distractors: readonly DistractorJustification[];
  readonly findings: readonly AuditFinding[];
}

/** Entity: quality metrics of a generated item. */
export class GeneratedItemAudit {
  constructor(private readonly props: GeneratedItemAuditProps) {}

  get questionId() { return this.props.questionId; }
  get lengthRatio() { return this.props.lengthRatio; }
  get lengthBiasDetected() { return this.props.lengthBiasDetected; }
  get blindSolver() { return this.props.blindSolver; }
  get distractors() { return this.props.distractors; }
  get findings() { return this.props.findings; }

  get approved(): boolean {
    return !this.props.findings.some((f) => f.severity === "error");
  }

  weakDistractors(): readonly AlternativeLetter[] {
    return [...new Set(this.props.findings.filter((f) => f.letter).map((f) => f.letter!))];
  }
}
