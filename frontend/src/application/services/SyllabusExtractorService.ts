// SPDX-License-Identifier: AGPL-3.0-only

import { SyllabusNode } from "@/domain";
import { normalizeText } from "./SyllabusTextMatcherService";

const slug = (text: string): string =>
  normalizeText(text).replace(/\s+/g, "-").slice(0, 48) || "topico";

const isAllUpper = (line: string): boolean => !/[a-záéíóúâêôãõç]/.test(line);

const isHeadingLine = (line: string): boolean => {
  if (!line || isAllUpper(line)) return false;
  if (line.length > 120) return false;
  if (/[.;:]$/.test(line) || line.includes(";")) return false;
  return true;
};

/** Splits a content paragraph by `;` or sentence-ending `.` (preserving abbreviations/numbers like `Node.js`, `14.133`, `nº`, `2.0`). */
const splitSubtopics = (paragraph: string): string[] =>
  paragraph
    .split(/;\s*|\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])|\.$/)
    .map((part) => part.trim())
    .filter((part) => part.length > 0);

/**
 * Deterministic parser that converts raw syllabus text into a hierarchical `SyllabusNode[]` tree.
 * Short mixed-case lines without trailing punctuation become parent blocks; subsequent lines are split into subtopics.
 */
export class SyllabusExtractorService {
  extract(rawText: string, idPrefix = "edital"): readonly SyllabusNode[] {
    const lines = rawText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l.length > 0);

    const blocks: Array<{ title: string; items: string[] }> = [];
    let current: { title: string; items: string[] } | null = null;
    const usedIds = new Map<string, number>();

    const uniqueId = (base: string): string => {
      const count = usedIds.get(base) ?? 0;
      usedIds.set(base, count + 1);
      return count === 0 ? base : `${base}-${count + 1}`;
    };

    for (const line of lines) {
      if (isHeadingLine(line)) {
        current = { title: line, items: [] };
        blocks.push(current);
      } else if (!isAllUpper(line)) {
        if (!current) {
          current = { title: "Conteúdo Geral", items: [] };
          blocks.push(current);
        }
        current.items.push(...splitSubtopics(line));
      }
    }

    return blocks.map((b) => {
      const blockId = uniqueId(`${idPrefix}-${slug(b.title)}`);
      const children = b.items.map(
        (item, idx) =>
          new SyllabusNode({
            id: `${blockId}-${idx + 1}`,
            title: item,
          })
      );
      return new SyllabusNode({
        id: blockId,
        title: b.title,
        children,
      });
    });
  }
}
