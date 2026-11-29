# SPDX-License-Identifier: AGPL-3.0-only
"""Strategy Pattern for agnostic exam question segmentation."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

from src.domain import (
    AlternativeMap,
    AnswerKeyEntry,
    AssetReference,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
    ParsedPage,
)

_ASSOC_HEADER_RE = re.compile(
    r"(?:texto(?:\s+associado)?\s+(?:para\s+as|às|para\s+a)\s+quest[õo]es?"
    r"|leia\s+o\s+texto.*?quest[õo]es?)\s*(\d+)\s*(?:a|ate|até|-|e)\s*(\d+)",
    re.IGNORECASE,
)
_QUESTION_HEADER_RE = re.compile(
    r"^\s*(?:QUEST[ÃA]O\s+(\d+)|(\d{1,3})\s*[\.\)\-])\s*(.*)$",
    re.IGNORECASE,
)
_ALT_RE = re.compile(r"^\s*\(?([A-E])\)?\s*[\)\.\-:]\s+(.+)$")


class IExamParserStrategy(ABC):
    """Strategy interface for segmenting parsed pages into agnostic questions."""

    @abstractmethod
    def segment(
        self,
        pages: list[ParsedPage],
        exam_uid: str,
        metadata: BoardMetadata,
        answer_key: dict[int, AnswerKeyEntry] | None = None,
    ) -> list[ExtractedQuestion]: ...


class GenericExamParserStrategy(IExamParserStrategy):
    """Deterministic segmenter handling associated text ranges, A-E / Certo-Errado and assets."""

    def segment(
        self,
        pages: list[ParsedPage],
        exam_uid: str,
        metadata: BoardMetadata,
        answer_key: dict[int, AnswerKeyEntry] | None = None,
    ) -> list[ExtractedQuestion]:
        full_lines: list[tuple[str, tuple[AssetReference, ...]]] = []
        for page in pages:
            for line in page.markdown_text.splitlines():
                full_lines.append((line, page.assets))

        associated_ranges: list[tuple[int, int, str]] = []
        raw_blocks: list[tuple[int, list[str], tuple[AssetReference, ...]]] = []

        current_assoc: tuple[int, int, list[str]] | None = None
        current_q: tuple[int, list[str], set[AssetReference]] | None = None

        def flush_assoc() -> None:
            nonlocal current_assoc
            if current_assoc is not None:
                start_n, end_n, buf = current_assoc
                body = "\n".join(buf).strip()
                if body:
                    associated_ranges.append((start_n, end_n, body))
                current_assoc = None

        def flush_q() -> None:
            nonlocal current_q
            if current_q is not None:
                num, buf, asset_set = current_q
                raw_blocks.append((num, buf, tuple(sorted(asset_set, key=lambda a: a.filename))))
                current_q = None

        for line, page_assets in full_lines:
            assoc_match = _ASSOC_HEADER_RE.search(line)
            if assoc_match:
                flush_q()
                flush_assoc()
                start_n = int(assoc_match.group(1))
                end_n = int(assoc_match.group(2))
                current_assoc = (min(start_n, end_n), max(start_n, end_n), [])
                continue

            q_match = _QUESTION_HEADER_RE.match(line)
            if q_match and not _ALT_RE.match(line):
                flush_assoc()
                flush_q()
                num = int(q_match.group(1) or q_match.group(2))
                tail = (q_match.group(3) or "").strip()
                buf = [tail] if tail else []
                current_q = (num, buf, set(page_assets))
                continue

            if current_q is not None:
                current_q[1].append(line)
                current_q[2].update(page_assets)
            elif current_assoc is not None:
                current_assoc[2].append(line)

        flush_assoc()
        flush_q()

        questions: list[ExtractedQuestion] = []
        for num, lines, assets in raw_blocks:
            statement_text, alts = self._split_statement_and_alternatives(lines)
            if not statement_text:
                continue
            assoc_text = self._find_associated_text(num, associated_ranges)
            uid = f"{exam_uid}-q{num}"
            entry = answer_key.get(num) if answer_key else None
            q = ExtractedQuestion(
                uid=uid,
                exam_uid=exam_uid,
                original_number=num,
                metadata=metadata,
                associated_text=assoc_text,
                statement=LatexText(statement_text),
                alternatives=alts,
                assets=assets,
            )
            if entry is not None:
                q = q.with_answer_key(entry)
            questions.append(q)
        return questions

    def _find_associated_text(
        self, number: int, ranges: list[tuple[int, int, str]]
    ) -> str | None:
        matches = [body for start, end, body in ranges if start <= number <= end]
        return "\n\n".join(matches) if matches else None

    def _split_statement_and_alternatives(
        self, lines: list[str]
    ) -> tuple[str, AlternativeMap]:
        stmt_lines: list[str] = []
        alts: dict[str, str] = {}
        current_key: str | None = None

        for raw in lines:
            m = _ALT_RE.match(raw)
            if m:
                current_key = m.group(1).upper()
                alts[current_key] = m.group(2).strip()
            elif current_key is not None and raw.strip():
                alts[current_key] = f"{alts[current_key]} {raw.strip()}"
            elif current_key is None and raw.strip():
                stmt_lines.append(raw.strip())

        if len(alts) < 2:
            alts = {"A": "Certo", "B": "Errado"}

        return "\n".join(stmt_lines).strip(), AlternativeMap.from_mapping(alts)


class TwoColumnExamParserStrategy(GenericExamParserStrategy):
    """Strategy specialized for two-column exam layouts (already linearized left-to-right)."""


class WebHtmlParserStrategy(GenericExamParserStrategy):
    """Strategy specialized for clean text extracted from HTML exam pages."""
