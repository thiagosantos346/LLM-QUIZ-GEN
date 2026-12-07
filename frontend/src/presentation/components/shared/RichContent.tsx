// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { Fragment, useMemo } from "react";
import katex from "katex";
import { LatexContent } from "@/domain";

export function Formula({ tex, block = false }: { tex: string; block?: boolean }) {
  const html = useMemo(
    () => katex.renderToString(tex, { throwOnError: false, displayMode: block, output: "htmlAndMathml" }),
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
          return (
            <Fragment key={i}>
              {s.value.split(/(\*\*[^*]+\*\*)/g).map((part, j) =>
                part.startsWith("**") && part.endsWith("**") && part.length > 4
                  ? <strong key={j}>{part.slice(2, -2)}</strong>
                  : <Fragment key={j}>{part}</Fragment>
              )}
            </Fragment>
          );
        }
        return <Formula key={i} tex={s.value} block={s.kind === "block"} />;
      })}
    </>
  );
}

const splitRow = (line: string) =>
  line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

function Table({ lines }: { lines: string[] }) {
  const [head = [], , ...rows] = lines.map(splitRow);
  return (
    <div className="my-2 overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full text-left text-sm">
        <thead className="bg-slate-50 text-slate-600">
          <tr>{head.map((h, i) => <th key={i} className="px-3 py-2 font-semibold"><Inline text={h} /></th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-slate-100">
              {r.map((c, j) => <td key={j} className="px-3 py-2"><Inline text={c} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Renders Markdown-lite (paragraphs, **bold**, pipe tables) with embedded KaTeX formulas. */
export function RichContent({ text, className = "" }: { text: string; className?: string }) {
  const blocks = text.split(/\n\s*\n/);
  return (
    <div className={`space-y-2 leading-relaxed ${className}`}>
      {blocks.map((block, i) => {
        const lines = block.split("\n").filter((l) => l.trim());
        if (lines.length >= 2 && lines.every((l) => l.trim().startsWith("|"))) return <Table key={i} lines={lines} />;
        return <p key={i} className="whitespace-pre-line"><Inline text={block} /></p>;
      })}
    </div>
  );
}
