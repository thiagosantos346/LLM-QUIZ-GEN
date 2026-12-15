// SPDX-License-Identifier: AGPL-3.0-only

import { SyllabusNode } from "@/domain";
import { normalizeText } from "./SyllabusTextMatcherService";

const slug = (text: string): string =>
  normalizeText(text).replace(/\s+/g, "-").slice(0, 48) || "topico";

const isAllUpper = (line: string): boolean => !/[a-záéíóúâêôãõç]/.test(line);

const isHeadingLine = (line: string, nextLine?: string): boolean => {
  if (!line || isAllUpper(line)) return false;
  if (line.length > 120) return false;
  if (/[.;:]$/.test(line) || line.includes(";") || line.includes(":") || line.includes(". ")) {
    return false;
  }
  if (line.startsWith("(") || (line.includes(")") && !line.includes("("))) return false;
  if (nextLine && /^[a-záéíóúâêôãõç(]/.test(nextLine)) return false;
  return true;
};

const hasUnclosedParens = (text: string): boolean =>
  (text.match(/\(/g)?.length ?? 0) > (text.match(/\)/g)?.length ?? 0);

/** Splits a content paragraph by `;` or sentence-ending `.` ONLY outside parentheses `(...)`. */
const splitSubtopics = (paragraph: string): string[] => {
  const parts: string[] = [];
  let buf = "";
  let depth = 0;

  for (let i = 0; i < paragraph.length; i += 1) {
    const ch = paragraph[i]!;
    if (ch === "(") {
      depth += 1;
      buf += ch;
    } else if (ch === ")") {
      depth = Math.max(0, depth - 1);
      buf += ch;
    } else if (depth === 0 && ch === ";") {
      const clean = buf.trim().replace(/\.$/, "").trim();
      if (clean) parts.push(clean);
      buf = "";
    } else if (depth === 0 && ch === ".") {
      const rest = paragraph.slice(i + 1);
      if (!rest.trim() || /^\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ(]/.test(rest)) {
        const clean = buf.trim();
        if (clean) parts.push(clean);
        buf = "";
      } else {
        buf += ch;
      }
    } else {
      buf += ch;
    }
  }
  const tail = buf.trim().replace(/\.$/, "").trim();
  if (tail) parts.push(tail);
  return parts;
};

const TRAILING_CONNECTOR_RE =
  /(?:,|\b(?:de|da|do|das|dos|e|ou|em|na|no|nas|nos|à|ao|aos|às|a|o|as|os|que|sobre|para|com|por|pelo|pela|entre|nº|n\.º))$/i;

const isContinuationLine = (prevItem: string, nextLine: string): boolean => {
  if (!prevItem || !nextLine) return false;
  if (hasUnclosedParens(prevItem)) return true;
  if (/[.;:]$/.test(prevItem)) return false;
  if (TRAILING_CONNECTOR_RE.test(prevItem)) return true;
  if (/^[a-záéíóúâêôãõç(]/.test(nextLine)) return true;
  return false;
};

/**
 * Parenthesis-safe deterministic fallback parser that converts raw syllabus text
 * into a hierarchical `SyllabusNode[]` tree without mid-sentence or parenthetical breaks.
 */
export class SyllabusExtractorService {
  extract(rawText: string, idPrefix = "edital"): readonly SyllabusNode[] {
    const lines = rawText
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l.length > 0);

    const blocks: Array<{ title: string; rawLines: string[] }> = [];
    let current: { title: string; rawLines: string[] } | null = null;
    const usedIds = new Map<string, number>();

    const uniqueId = (base: string): string => {
      const count = usedIds.get(base) ?? 0;
      usedIds.set(base, count + 1);
      return count === 0 ? base : `${base}-${count + 1}`;
    };

    for (let idx = 0; idx < lines.length; idx += 1) {
      const line = lines[idx]!;
      const nextLine = lines[idx + 1];
      const prev =
        current && current.rawLines.length > 0 ? current.rawLines[current.rawLines.length - 1]! : "";
      if (current && prev && isContinuationLine(prev, line)) {
        current.rawLines[current.rawLines.length - 1] = `${prev} ${line}`;
      } else if (isHeadingLine(line, nextLine)) {
        current = { title: line, rawLines: [] };
        blocks.push(current);
      } else if (!isAllUpper(line)) {
        if (!current) {
          current = { title: "Conteúdo Geral", rawLines: [] };
          blocks.push(current);
        }
        current.rawLines.push(line);
      }
    }

    return blocks.map((b) => {
      const blockId = uniqueId(`${idPrefix}-${slug(b.title)}`);
      const items = splitSubtopics(b.rawLines.join(" "));
      const children = items.map(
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
