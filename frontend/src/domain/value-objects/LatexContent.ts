// SPDX-License-Identifier: AGPL-3.0-only

export type LatexSegment =
  | { readonly kind: "text"; readonly value: string }
  | { readonly kind: "inline"; readonly value: string }
  | { readonly kind: "block"; readonly value: string };

/** Value Object: Markdown text that may embed LaTeX ($..$ inline, $$..$$ block). */
export class LatexContent {
  private constructor(readonly raw: string) {}

  static create(raw: string): LatexContent {
    const stripped = raw.replace(/\\\$/g, "");
    const blockCount = (stripped.match(/\$\$/g) ?? []).length;
    if (blockCount % 2 !== 0) throw new Error("Unbalanced $$ LaTeX delimiter.");
    const withoutBlocks = stripped.replace(/\$\$/g, "");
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
    const result: LatexSegment[] = [];
    const pattern = /\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g;
    let last = 0;
    for (const m of this.raw.matchAll(pattern)) {
      const index = m.index ?? 0;
      if (index > last) result.push({ kind: "text", value: this.raw.slice(last, index) });
      if (m[1] !== undefined) result.push({ kind: "block", value: m[1].trim() });
      else result.push({ kind: "inline", value: (m[2] ?? "").trim() });
      last = index + m[0].length;
    }
    if (last < this.raw.length) result.push({ kind: "text", value: this.raw.slice(last) });
    return result;
  }

  equals(other: LatexContent): boolean {
    return this.raw === other.raw;
  }
}
