// SPDX-License-Identifier: AGPL-3.0-only

import type { ExamQuestion } from "@/domain";
import { RichContent } from "./RichContent";

export function QuestionBody({ question, revealAnswer = false }: { question: ExamQuestion; revealAnswer?: boolean }) {
  return (
    <div className="space-y-3 text-sm text-slate-800">
      {question.associatedText && (
        <div className="rounded-2xl bg-slate-50 p-3 text-slate-700">
          <RichContent text={question.associatedText} />
        </div>
      )}
      <RichContent text={question.statement.raw} className="font-medium" />
      {question.images.map((img) => (
        // eslint-disable-next-line @next/next/no-img-element
        <img key={img.src} src={img.src} alt={img.alt} className="max-h-52 rounded-xl border border-slate-200" />
      ))}
      <ul className="space-y-1.5">
        {question.alternatives.items.map((a) => (
          <li
            key={a.letter}
            className={`flex gap-2 rounded-xl px-3 py-2 ${
              revealAnswer && a.letter === question.answer ? "bg-emerald-50 ring-1 ring-emerald-300" : "bg-white ring-1 ring-slate-200"
            }`}
          >
            <span className="font-display font-bold text-indigo-700">{a.letter})</span>
            <RichContent text={a.text.raw} />
          </li>
        ))}
      </ul>
    </div>
  );
}
