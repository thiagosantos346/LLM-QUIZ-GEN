# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic parser for official exam answer keys (PDF, CSV, or plain text)."""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from src.domain import AnswerKeyEntry, AnswerKeyStatus, IAnswerKeyParserPort

_LINE_RE = re.compile(
    r"^\s*(?:Q\s*)?0*(\d{1,3})\s*[,;:\-–\s]+\s*"
    r"(ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*)(?:\b|(?=\s|$|\())"
    r"(?:\s*[\(\[]?(ANULADA|ALTERADA)[\)\]]?)?",
    re.IGNORECASE,
)

_PAIR_RE = re.compile(
    r"(?:^|\s)0*(\d{1,3})\s*[:\-–]\s*(ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*)(?:\b|(?=\s|$))",
    re.IGNORECASE,
)


def _normalize_token(raw_token: str, raw_flag: str | None) -> tuple[str | None, AnswerKeyStatus]:
    token = raw_token.strip().upper()
    flag = raw_flag.strip().upper() if raw_flag else None

    if token in ("ANULADA", "X", "*") or flag == "ANULADA":
        return None, "anulada"

    status: AnswerKeyStatus = "alterada" if flag == "ALTERADA" else "valida"
    if token == "CERTO":
        return "A", status
    if token == "ERRADO":
        return "B", status
    return token, status


def _parse_parallel_rows(lines: list[str], entries: dict[int, AnswerKeyEntry]) -> None:
    """Extracts FGV/CEBRASPE tabular answer keys (row of numbers followed by row of letters)."""
    for idx in range(len(lines) - 1):
        l_num = re.sub(
            r"^(?:Item|Quest[ãa]o|Itens|Quest[õo]es)\s+", "", lines[idx], flags=re.IGNORECASE
        ).strip()
        l_let = re.sub(
            r"^(?:Gabarito|Resposta|Respostas)\s+", "", lines[idx + 1], flags=re.IGNORECASE
        ).strip()
        toks_num = l_num.split()
        toks_let = l_let.split()
        if (
            len(toks_num) >= 3
            and len(toks_num) == len(toks_let)
            and all(re.fullmatch(r"0*\d{1,3}", x) for x in toks_num)
            and all(re.fullmatch(r"[A-EX*]", x.upper()) for x in toks_let)
        ):
            for n_s, l_s in zip(toks_num, toks_let, strict=False):
                qn = int(n_s)
                if 1 <= qn <= 150 and qn not in entries:
                    ans, status = _normalize_token(l_s, None)
                    entries[qn] = AnswerKeyEntry(
                        question_number=qn,
                        answer=ans,
                        status=status,
                    )


class PdfAnswerKeyParser(IAnswerKeyParserPort):
    """Parses answer key text or PDF bytes into `{question_number: AnswerKeyEntry}`."""

    def parse(self, content: str) -> dict[int, AnswerKeyEntry]:
        entries: dict[int, AnswerKeyEntry] = {}
        non_empty = [ln.strip() for ln in content.splitlines() if ln.strip()]
        for line in non_empty:
            m = _LINE_RE.match(line)
            if m:
                num = int(m.group(1))
                if 1 <= num <= 150:
                    answer, status = _normalize_token(m.group(2), m.group(3))
                    entries[num] = AnswerKeyEntry(
                        question_number=num,
                        answer=answer,
                        status=status,
                    )
                continue
            for pair in _PAIR_RE.finditer(line):
                num = int(pair.group(1))
                if 1 <= num <= 150:
                    answer, status = _normalize_token(pair.group(2), None)
                    entries[num] = AnswerKeyEntry(
                        question_number=num,
                        answer=answer,
                        status=status,
                    )
        _parse_parallel_rows(non_empty, entries)
        return entries

    def parse_pdf_bytes(self, pdf_bytes: bytes) -> dict[int, AnswerKeyEntry]:
        entries: dict[int, AnswerKeyEntry] = {}
        doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        try:
            all_texts: list[str] = []
            for page in doc:
                # 1. Table extraction (horizontal "001 - E" and vertical number/letter rows)
                try:
                    finder = page.find_tables()
                    for tb in getattr(finder, "tables", []) or []:
                        rows = tb.extract() or []
                        for r_idx, raw_row in enumerate(rows):
                            row = [str(c or "").strip() for c in raw_row]
                            for cell in row:
                                for pair in _PAIR_RE.finditer(cell):
                                    qn = int(pair.group(1))
                                    if 1 <= qn <= 150 and qn not in entries:
                                        ans, status = _normalize_token(pair.group(2), None)
                                        entries[qn] = AnswerKeyEntry(
                                            question_number=qn,
                                            answer=ans,
                                            status=status,
                                        )
                            if r_idx + 1 < len(rows):
                                next_row = [str(c or "").strip() for c in rows[r_idx + 1]]
                                if len(row) == len(next_row) and len(row) >= 3:
                                    for c_num, c_let in zip(row, next_row, strict=False):
                                        if re.fullmatch(r"0*\d{1,3}", c_num) and re.fullmatch(
                                            r"[A-EX*]", c_let.upper()
                                        ):
                                            qn = int(c_num)
                                            if 1 <= qn <= 150 and qn not in entries:
                                                ans, status = _normalize_token(c_let, None)
                                                entries[qn] = AnswerKeyEntry(
                                                    question_number=qn,
                                                    answer=ans,
                                                    status=status,
                                                )
                except Exception:
                    pass
                all_texts.append(str(page.get_text("text") or ""))
        finally:
            doc.close()

        text_entries = self.parse("\n".join(all_texts))
        for qn, entry in text_entries.items():
            entries.setdefault(qn, entry)
        return entries
