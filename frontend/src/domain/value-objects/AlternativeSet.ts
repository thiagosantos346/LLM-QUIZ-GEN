// SPDX-License-Identifier: AGPL-3.0-only

import { LatexContent } from "./LatexContent";

export const ALTERNATIVE_LETTERS = ["A", "B", "C", "D", "E"] as const;
export type AlternativeLetter = (typeof ALTERNATIVE_LETTERS)[number];

export interface Alternative {
  readonly letter: AlternativeLetter;
  readonly text: LatexContent;
}

export interface AlternativeInput {
  readonly letter: AlternativeLetter;
  readonly text: string;
}

export interface LengthMetrics {
  readonly lengths: Readonly<Record<string, number>>;
  readonly mean: number;
  readonly maxLength: number;
  readonly minLength: number;
  /** maxLength / minLength */
  readonly ratio: number;
  readonly longestLetter: AlternativeLetter;
  /** Relative deviation of each alternative from the mean: (len - mean) / mean */
  readonly deviations: Readonly<Record<string, number>>;
}

const normalize = (t: string) => t.trim().toLowerCase().replace(/\s+/g, " ");

/** Value Object: validated set of 2..5 alternatives with unique letters (A-E) and texts. */
export class AlternativeSet {
  private constructor(readonly items: readonly Alternative[]) {}

  static create(inputs: readonly AlternativeInput[]): AlternativeSet {
    if (inputs.length < 2 || inputs.length > ALTERNATIVE_LETTERS.length) {
      throw new Error("An alternative set must have between 2 and 5 alternatives.");
    }
    const letters = new Set<string>();
    const texts = new Set<string>();
    for (const input of inputs) {
      if (!ALTERNATIVE_LETTERS.includes(input.letter)) {
        throw new Error(`Invalid alternative letter: ${input.letter}`);
      }
      if (letters.has(input.letter)) throw new Error(`Duplicate alternative letter: ${input.letter}`);
      letters.add(input.letter);
      const norm = normalize(input.text);
      if (!norm) throw new Error(`Alternative ${input.letter} cannot be empty.`);
      if (texts.has(norm)) throw new Error("Alternatives must be unique.");
      texts.add(norm);
    }
    const sorted = [...inputs]
      .sort((a, b) => a.letter.localeCompare(b.letter))
      .map((i) => ({ letter: i.letter, text: LatexContent.create(i.text) }));
    return new AlternativeSet(sorted);
  }

  get letters(): readonly AlternativeLetter[] {
    return this.items.map((i) => i.letter);
  }

  get(letter: AlternativeLetter): Alternative {
    const found = this.items.find((i) => i.letter === letter);
    if (!found) throw new Error(`Alternative ${letter} not found.`);
    return found;
  }

  has(letter: AlternativeLetter): boolean {
    return this.items.some((i) => i.letter === letter);
  }

  lengthMetrics(): LengthMetrics {
    const lengths: Record<string, number> = {};
    for (const i of this.items) lengths[i.letter] = i.text.length;
    const values = Object.values(lengths);
    const mean = values.reduce((a, b) => a + b, 0) / values.length;
    const maxLength = Math.max(...values);
    const minLength = Math.min(...values);
    const deviations: Record<string, number> = {};
    for (const [k, v] of Object.entries(lengths)) deviations[k] = mean === 0 ? 0 : (v - mean) / mean;
    const longestLetter = this.items.find((i) => lengths[i.letter] === maxLength)!.letter;
    return {
      lengths,
      mean,
      maxLength,
      minLength,
      ratio: minLength === 0 ? Number.POSITIVE_INFINITY : maxLength / minLength,
      longestLetter,
      deviations,
    };
  }
}
