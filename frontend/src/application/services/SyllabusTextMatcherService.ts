// SPDX-License-Identifier: AGPL-3.0-only

import { SyllabusNode } from "@/domain";

export interface SyllabusMatch {
  readonly matchedTopicIds: readonly string[];
  /** Share (0..1) of pasted syllabus items matched to at least one topic of the bank. */
  readonly coverage: number;
  readonly matchedItems: readonly string[];
  readonly unmatchedItems: readonly string[];
}

const STOPWORDS = new Set(["para", "como", "pelo", "pela", "entre", "sobre", "suas", "seus", "dentre", "assim"]);
const STEM = 5;
const THRESHOLD = 0.6;

export const normalizeText = (s: string): string =>
  s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

const stems = (normalized: string): string[] =>
  normalized.split(" ").filter((t) => t.length >= 4 && !STOPWORDS.has(t)).map((t) => t.slice(0, STEM));

/** Application service: lexical, accent/case-insensitive matching of a pasted syllabus against the topic tree. */
export class SyllabusTextMatcherService {
  match(
    rawText: string,
    tree: readonly SyllabusNode[],
    availableTopicIds?: ReadonlySet<string>
  ): SyllabusMatch {
    const nodes = tree.flatMap((root) => this.flatten(root)).filter(
      (n) => !availableTopicIds || n.collectIds().some((id) => availableTopicIds.has(id))
    );
    const items = rawText
      .split(/[\n;•]+/)
      .map((i) => i.replace(/^\s*[\d]+[.)\-]*\s*/, "").trim())
      .filter((i) => stems(normalizeText(i)).length > 0);

    const matchedIds = new Set<string>();
    const matchedItems: string[] = [];
    const unmatchedItems: string[] = [];
    for (const item of items) {
      const norm = normalizeText(item);
      const itemStems = new Set(stems(norm));
      let hit = false;
      for (const node of nodes) {
        if (this.nodeMatches(node, norm, itemStems)) {
          matchedIds.add(node.id);
          hit = true;
        }
      }
      (hit ? matchedItems : unmatchedItems).push(item);
    }
    return {
      matchedTopicIds: [...matchedIds],
      coverage: items.length === 0 ? 0 : matchedItems.length / items.length,
      matchedItems,
      unmatchedItems,
    };
  }

  private flatten(node: SyllabusNode): SyllabusNode[] {
    return [node, ...node.children.flatMap((c) => this.flatten(c))];
  }

  private nodeMatches(node: SyllabusNode, normalizedItem: string, itemStems: ReadonlySet<string>): boolean {
    const title = normalizeText(node.title);
    if (title.length > 0 && ` ${normalizedItem} `.includes(` ${title} `)) return true;
    const titleStems = stems(title);
    if (titleStems.length === 0) return false;
    const hits = titleStems.filter((s) => itemStems.has(s)).length;
    return hits / titleStems.length >= THRESHOLD;
  }
}
