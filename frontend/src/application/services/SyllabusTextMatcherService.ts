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
/** Generic cross-domain Portuguese stems that must NOT trigger a technical topic match on their own. */
const GENERIC_QUESTION_STEMS = new Set([
  "ciclo",
  "vida",
  "gesta",
  "siste",
  "proce",
  "model",
  "avali",
  "contr",
  "plane",
  "recur",
  "servi",
  "publi",
  "nacio",
  "polit",
  "imple",
  "aplic",
  "desen",
  "anali",
  "funda",
  "princ",
  "conce",
  "abord",
  "metod",
  "ferra",
  "organ",
  "padro",
  "nivel",
  "geral",
  "basic",
  "espec",
  "forma",
  "intro",
  "teori",
  "prati",
  "norma",
  "regra",
  "valor",
  "tipol",
  "quali",
]);
const STEM = 5;
const THRESHOLD = 0.6;
const QUESTION_THRESHOLD = 0.75;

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

  /**
   * Stricter lexical matcher for classifying an exam question against a syllabus tree.
   * Prevents cross-domain false positives (e.g. "ciclo de vida dos produtos" in PNRS
   * matching "ciclo de vida de software" in Engenharia de Software).
   */
  matchQuestion(questionText: string, tree: readonly SyllabusNode[]): readonly string[] {
    const norm = normalizeText(questionText);
    if (!norm) return [];
    const qStems = new Set(stems(norm));
    if (qStems.size === 0) return [];

    const nodes = tree.flatMap((root) => this.flatten(root));
    const matchedIds = new Set<string>();
    for (const node of nodes) {
      if (this.questionMatchesNode(node, norm, qStems)) {
        matchedIds.add(node.id);
      }
    }
    return [...matchedIds];
  }

  private flatten(node: SyllabusNode): SyllabusNode[] {
    return [node, ...node.children.flatMap((c) => this.flatten(c))];
  }

  private questionMatchesNode(
    node: SyllabusNode,
    normalizedQuestion: string,
    questionStems: ReadonlySet<string>
  ): boolean {
    const title = normalizeText(node.title);
    if (!title) return false;
    const titleStems = stems(title);
    if (titleStems.length === 0) return false;

    const distinctive = titleStems.filter((s) => !GENERIC_QUESTION_STEMS.has(s));
    // Exact full title phrase match (requires >= 6 chars and at least one distinctive stem)
    if (title.length >= 6 && distinctive.length > 0 && ` ${normalizedQuestion} `.includes(` ${title} `)) {
      return true;
    }
    // Stem-overlap match requires distinctive domain stems to actually be present
    if (distinctive.length === 0) return false;
    const distinctiveHits = distinctive.filter((s) => questionStems.has(s)).length;
    if (distinctiveHits === 0) return false;
    // Pure technical list titles (e.g. "Scrum e Kanban", "Java, Python e Go"): matching any distinctive term suffices
    if (distinctive.length === titleStems.length && distinctiveHits >= 1) {
      return true;
    }
    if (distinctive.length >= 2 && distinctiveHits / distinctive.length < QUESTION_THRESHOLD) {
      return false;
    }
    const totalHits = titleStems.filter((s) => questionStems.has(s)).length;
    return totalHits / titleStems.length >= QUESTION_THRESHOLD;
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
