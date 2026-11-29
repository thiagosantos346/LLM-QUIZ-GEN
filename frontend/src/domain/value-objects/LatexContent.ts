// SPDX-License-Identifier: AGPL-3.0-only

export type LatexSegment =
  | { readonly kind: "text"; readonly value: string }
  | { readonly kind: "inline"; readonly value: string }
  | { readonly kind: "block"; readonly value: string };

const MASK = "\u0000";

/**
 * Hides dollar signs that are NOT math delimiters, preserving string length:
 * escaped dollars (`\$`) and Brazilian currency (`R$ 1.500,00`).
 */
const maskNonMath = (raw: string): string =>
  raw
    .replace(/\\\$/g, `\\${MASK}`)
    .replace(/R\$(?=\s?\d)/g, `R${MASK}`);

/** Value Object: Markdown text that may embed LaTeX ($..$ inline, $$..$$ block). */
export class LatexContent {
  private constructor(readonly raw: string) {}

  static create(raw: string): LatexContent {
    const masked = maskNonMath(raw);
    const blockCount = (masked.match(/\$\$/g) ?? []).length;
    if (blockCount % 2 !== 0) throw new Error("Unbalanced $$ LaTeX delimiter.");
    const withoutBlocks = masked.replace(/\$\$/g, "");
    if ((withoutBlocks.match(/\$/g) ?? []).length % 2 !== 0) {
      throw new Error("Unbalanced $ LaTeX delimiter.");
    }
    return new LatexContent(raw);
  }

  get hasFormula(): boolean {
    return this.segments().some((s) => s.kind !== "text");
  }

  /** Plain text length with formulas counted by their source length. */
  get length(): number {
    return this.raw.trim().length;
  }

  segments(): readonly LatexSegment[] {
    const masked = maskNonMath(this.raw);
    const unmask = (s: string) => s.replaceAll(MASK, "$").replace(/\\\$/g, "$");
    const result: LatexSegment[] = [];
    const pattern = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g;
    let last = 0;
    for (const m of masked.matchAll(pattern)) {
      const index = m.index ?? 0;
      if (index > last) result.push({ kind: "text", value: unmask(this.raw.slice(last, index)) });
      const body = m[1] ?? m[2] ?? "";
      const value = unmask(body).trim();
      result.push({ kind: m[1] !== undefined ? "block" : "inline", value });
      last = index + m[0].length;
    }
    if (last < this.raw.length) result.push({ kind: "text", value: unmask(this.raw.slice(last)) });
    return result;
  }

  equals(other: LatexContent): boolean {
    return this.raw === other.raw;
  }
}
