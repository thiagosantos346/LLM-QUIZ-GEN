// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { Fragment, useMemo } from "react";
import katex from "katex";
import { LatexContent } from "@/domain";

const LIST_ITEM_RE =
  /^((?:I|II|III|IV|V|VI|VII|VIII|IX|X)\s*[\.\-–\)]|(?:i|ii|iii|iv|v|vi)\)|[a-f]\)|\d{1,2}\s*[\.\)]|\(\s*\)|[•●▪◦\-\*–])\s+(.+)$/;
const CITATION_RE =
  /^(?:Fonte:\s*|https?:\/\/|[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{3,},\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-zà-ÿ]+)/;
const KEY_VALUE_RE = /^[A-ZÀ-Ý][A-Za-zÀ-ÿ\s]{1,28}:\s+\S+/;

export function Formula({ tex, block = false }: { tex: string; block?: boolean }) {
  const html = useMemo(
    () =>
      katex.renderToString(tex, {
        throwOnError: false,
        displayMode: block,
        output: "htmlAndMathml",
      }),
    [tex, block]
  );
  return (
    <span
      data-testid="katex-formula"
      className={block ? "my-2 block overflow-x-auto text-center" : "inline-block align-baseline"}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

function InlineFormatting({ text }: { text: string }) {
  // Split inline code (`...`), underline (<u>...</u>), and bold (**...**)
  const tokens = text.split(/(`[^`\n]+`|<u>[^<\n]+<\/u>|\*\*[^*\n]+\*\*)/g);
  return (
    <>
      {tokens.map((part, idx) => {
        if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
          return (
            <code
              key={idx}
              className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[0.85em] text-indigo-800"
            >
              {part.slice(1, -1)}
            </code>
          );
        }
        if (part.startsWith("<u>") && part.endsWith("</u>") && part.length > 7) {
          return (
            <u
              key={idx}
              className="underline decoration-slate-700 decoration-1 underline-offset-2"
            >
              {part.slice(3, -4)}
            </u>
          );
        }
        if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
          return <strong key={idx}>{part.slice(2, -2)}</strong>;
        }
        return <Fragment key={idx}>{part}</Fragment>;
      })}
    </>
  );
}

function Inline({ text }: { text: string }) {
  let segments: ReturnType<LatexContent["segments"]>;
  try {
    segments = LatexContent.create(text).segments();
  } catch {
    segments = [{ kind: "text", value: text }];
  }
  return (
    <>
      {segments.map((s, i) => {
        if (s.kind === "text") {
          return <InlineFormatting key={i} text={s.value} />;
        }
        return <Formula key={i} tex={s.value} block={s.kind === "block"} />;
      })}
    </>
  );
}

const splitRow = (line: string) =>
  line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());

function Table({ lines }: { lines: string[] }) {
  const parsed = lines.map(splitRow);
  const hasDivider = parsed.length >= 2 && parsed[1]!.every((c) => /^:?-{2,}:?$/.test(c));
  const head = parsed[0] ?? [];
  const rows = hasDivider ? parsed.slice(2) : parsed.slice(1);
  return (
    <div className="my-2.5 overflow-x-auto rounded-xl border border-slate-200 bg-white">
      <table className="w-full border-collapse text-left text-sm">
        <thead className="bg-slate-50 text-slate-700">
          <tr className="divide-x divide-slate-200 border-b border-slate-200">
            {head.map((h, i) => (
              <th key={i} className="px-3 py-2 font-semibold">
                <Inline text={h} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200">
          {rows.map((r, i) => (
            <tr key={i} className="divide-x divide-slate-200">
              {r.map((c, j) => (
                <td key={j} className={j === 0 ? "min-w-[9rem] px-3 py-2 align-top" : "px-3 py-2 align-top"}>
                  <Inline text={c} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const SQL_FORMAT_CLAUSE_RE =
  /^\s+(?:FROM|INNER\s+JOIN|LEFT\s+(?:OUTER\s+)?JOIN|RIGHT\s+(?:OUTER\s+)?JOIN|FULL\s+JOIN|JOIN|SET|WHERE|GROUP\s+BY|HAVING|ORDER\s+BY|LIMIT|VALUES)\b/i;
const SQL_SUBCLAUSE_RE = /^\s+(?:ON|AND|OR)\b/i;

function formatSingleLineSql(code: string): string {
  const trimmed = code.trim();
  if (trimmed.includes("\n") || trimmed.length < 48) return code;
  if (!/^(?:SELECT|UPDATE|DELETE\s+FROM|INSERT\s+INTO|CREATE\s+TABLE|ALTER\s+TABLE)\b/i.test(trimmed)) {
    return code;
  }
  // Break top-level SQL clauses outside parentheses cleanly
  let depth = 0;
  let inQuote = false;
  let quoteChar = "";
  let out = "";
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i]!;
    if (inQuote) {
      out += ch;
      if (ch === quoteChar) inQuote = false;
      continue;
    }
    if (ch === "'" || ch === '"') {
      inQuote = true;
      quoteChar = ch;
      out += ch;
      continue;
    }
    if (ch === "(") {
      depth += 1;
      out += ch;
      continue;
    }
    if (ch === ")") {
      depth = Math.max(0, depth - 1);
      out += ch;
      continue;
    }
    if (depth === 0 && ch === " ") {
      const rest = trimmed.slice(i);
      if (SQL_FORMAT_CLAUSE_RE.test(rest)) {
        const isJoinOrSet = /^\s+(?:INNER|LEFT|RIGHT|FULL|JOIN|SET)\b/i.test(rest);
        out += isJoinOrSet ? "\n  " : "\n";
        continue;
      }
      if (SQL_SUBCLAUSE_RE.test(rest)) {
        out += "\n    ";
        continue;
      }
    }
    out += ch;
  }
  return out;
}

const CODE_TOKEN_RE =
  /(--[^\n]*|\/\/[^\n]*|\/\*[\s\S]*?\*\/|'[^'\n]*'|"[^"\n]*"|\b(?:SELECT|FROM|WHERE|INNER|LEFT|RIGHT|FULL|OUTER|JOIN|ON|UPDATE|DELETE|INSERT|INTO|VALUES|CREATE|ALTER|DROP|TABLE|SET|GROUP|ORDER|BY|HAVING|LIMIT|AS|AND|OR|NOT|IN|IS|NULL|EXISTS|DISTINCT|CASE|WHEN|THEN|ELSE|END|COUNT|SUM|AVG|MIN|MAX|PRIMARY|KEY|FOREIGN|REFERENCES|CONSTRAINT|DEFAULT|public|private|protected|static|final|class|interface|struct|enum|void|return|if|else|for|while|switch|try|catch|finally|new|import|package|from|def|function|const|let|var|int|varchar|char|boolean|bool|string|String|float|double|true|false|True|False|None)\b|\b\d+(?:\.\d+)?\b)/g;

function HighlightedCode({ code }: { code: string }) {
  const parts: Array<{ kind: "comment" | "string" | "keyword" | "number" | "plain"; text: string }> = [];
  let last = 0;
  let m: RegExpExecArray | null;
  CODE_TOKEN_RE.lastIndex = 0;
  while ((m = CODE_TOKEN_RE.exec(code)) !== null) {
    if (m.index > last) {
      parts.push({ kind: "plain", text: code.slice(last, m.index) });
    }
    const tok = m[0];
    if (tok.startsWith("--") || tok.startsWith("//") || tok.startsWith("/*")) {
      parts.push({ kind: "comment", text: tok });
    } else if (tok.startsWith("'") || tok.startsWith('"')) {
      parts.push({ kind: "string", text: tok });
    } else if (/^\d/.test(tok)) {
      parts.push({ kind: "number", text: tok });
    } else {
      parts.push({ kind: "keyword", text: tok });
    }
    last = m.index + tok.length;
  }
  if (last < code.length) {
    parts.push({ kind: "plain", text: code.slice(last) });
  }
  return (
    <>
      {parts.map((p, idx) => {
        if (p.kind === "comment") {
          return (
            <span key={idx} className="italic text-slate-400">
              {p.text}
            </span>
          );
        }
        if (p.kind === "string") {
          return (
            <span key={idx} className="text-emerald-700">
              {p.text}
            </span>
          );
        }
        if (p.kind === "keyword") {
          return (
            <span key={idx} className="font-semibold text-indigo-700">
              {p.text}
            </span>
          );
        }
        if (p.kind === "number") {
          return (
            <span key={idx} className="text-amber-700">
              {p.text}
            </span>
          );
        }
        return <Fragment key={idx}>{p.text}</Fragment>;
      })}
    </>
  );
}

function CodeBlock({ raw }: { raw: string }) {
  const stripped = raw.replace(/^```[^\n]*\n?/, "").replace(/\n?```$/, "");
  const formatted = formatSingleLineSql(stripped);
  return (
    <pre
      data-testid="code-block"
      className="my-1.5 max-w-full overflow-x-auto whitespace-pre-wrap break-words rounded-lg border border-slate-200/90 border-l-2 border-l-indigo-400 bg-slate-50/70 px-3 py-2 font-mono text-xs leading-relaxed text-slate-800"
    >
      <code>
        <HighlightedCode code={formatted} />
      </code>
    </pre>
  );
}

function TextBlocks({ chunk }: { chunk: string }) {
  const blocks = chunk.split(/\n\s*\n/).filter((b) => b.trim());
  return (
    <>
      {blocks.map((block, bIdx) => {
        const lines = block
          .split("\n")
          .map((l) => l.trim())
          .filter(Boolean);
        if (lines.length >= 2 && lines.every((l) => l.startsWith("|"))) {
          return <Table key={bIdx} lines={lines} />;
        }

        // Bibliographic reference / source URL -> smaller font, right-aligned
        if (lines.length <= 2 && CITATION_RE.test(lines[0]!)) {
          return (
            <p key={bIdx} className="text-right text-xs text-slate-500">
              <Inline text={lines.join(" ")} />
            </p>
          );
        }

        // Centered bold title (e.g. "**Acrobata da Dor**", "**Perfil do Acadêmico**")
        if (lines.length === 1 && lines[0]!.startsWith("**") && lines[0]!.endsWith("**") && lines[0]!.length <= 80) {
          return (
            <p key={bIdx} className="pt-1 text-center font-bold text-slate-900">
              <Inline text={lines[0]!} />
            </p>
          );
        }

        // Poem stanza (>=3 short lines) -> keep verse line breaks and subtle left indent
        if (
          lines.length >= 3 &&
          lines.every((l) => !LIST_ITEM_RE.test(l) && l.length <= 56) &&
          lines.reduce((acc, l) => acc + l.length, 0) / lines.length <= 46
        ) {
          return (
            <div key={bIdx} className="whitespace-pre-line pl-6 italic text-slate-700">
              {lines.map((ln, lIdx) => (
                <div key={lIdx}>
                  <Inline text={ln} />
                </div>
              ))}
            </div>
          );
        }

        // Key-value profile block (e.g. "Cadeira: 35\nPosição: Atual")
        if (lines.length >= 2 && lines.filter((l) => KEY_VALUE_RE.test(l)).length >= 2) {
          return (
            <div key={bIdx} className="space-y-0.5 text-sm">
              {lines.map((ln, lIdx) => (
                <p key={lIdx}>
                  <Inline text={ln} />
                </p>
              ))}
            </div>
          );
        }

        // Render structured sub-blocks (pipe tables, prose lines, and list items)
        const elements: Array<
          | { kind: "prose"; text: string }
          | { kind: "list"; items: Array<{ marker: string; body: string }> }
          | { kind: "table"; lines: string[] }
        > = [];

        for (const line of lines) {
          if (line.startsWith("|") && line.endsWith("|")) {
            const last = elements[elements.length - 1];
            if (last && last.kind === "table") {
              last.lines.push(line);
            } else {
              elements.push({ kind: "table", lines: [line] });
            }
            continue;
          }
          const lm = LIST_ITEM_RE.exec(line);
          if (lm) {
            const last = elements[elements.length - 1];
            const item = { marker: lm[1]!, body: lm[2]! };
            if (last && last.kind === "list") {
              last.items.push(item);
            } else {
              elements.push({ kind: "list", items: [item] });
            }
          } else {
            const last = elements[elements.length - 1];
            if (last && last.kind === "prose") {
              last.text = `${last.text} ${line}`;
            } else {
              elements.push({ kind: "prose", text: line });
            }
          }
        }

        return (
          <Fragment key={bIdx}>
            {elements.map((el, eIdx) =>
              el.kind === "table" && el.lines.length >= 2 ? (
                <Table key={eIdx} lines={el.lines} />
              ) : el.kind === "list" ? (
                <ul key={eIdx} className="space-y-1.5 pl-1">
                  {el.items.map((it, iIdx) => (
                    <li key={iIdx} className="flex gap-2">
                      <span className="shrink-0 font-semibold text-indigo-700">{it.marker}</span>
                      <span>
                        <Inline text={it.body} />
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p key={eIdx} className="leading-relaxed">
                  <Inline text={el.kind === "table" ? el.lines.join(" ") : el.text} />
                </p>
              )
            )}
          </Fragment>
        );
      })}
    </>
  );
}

/** Renders Markdown-lite (paragraphs, code fences, structured lists, **bold**, pipe tables) + KaTeX. */
export function RichContent({ text, className = "" }: { text: string; className?: string }) {
  const parts = text.split(/(```[\s\S]*?```)/g);
  return (
    <div className={`space-y-2 leading-relaxed ${className}`}>
      {parts.map((part, idx) => {
        if (!part.trim()) return null;
        if (part.startsWith("```") && part.endsWith("```")) {
          return <CodeBlock key={idx} raw={part} />;
        }
        return <TextBlocks key={idx} chunk={part} />;
      })}
    </div>
  );
}
