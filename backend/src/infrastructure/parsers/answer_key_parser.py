# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic parser for official exam answer keys (PDF, CSV, or plain text)."""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from src.domain import AnswerKeyEntry, AnswerKeyStatus, IAnswerKeyParserPort

_LINE_RE = re.compile(
    r"^\s*(?:Q\s*)?(\d{1,3})\s*[,;:\-\s]+\s*"
    r"(ANULADA|ALTERADA|[A-E]|CERTO|ERRADO|C|E|X|\*)"
    r"(?:\s*[\(\[]?(ANULADA|ALTERADA)[\)\]]?)?",
    re.IGNORECASE,
)

_PAIR_RE = re.compile(
    r"(?:^|\s)(\d{1,3})\s*[:\-]\s*(ANULADA|ALTERADA|[A-E]|CERTO|ERRADO|C|E|X|\*)",
    re.IGNORECASE,
)


def _normalize_token(raw_token: str, raw_flag: str | None) -> tuple[str | None, AnswerKeyStatus]:
    token = raw_token.strip().upper()
    flag = raw_flag.strip().upper() if raw_flag else None

    if token in ("ANULADA", "X", "*") or flag == "ANULADA":
        return None, "anulada"

    status: AnswerKeyStatus = "alterada" if flag == "ALTERADA" else "valida"
    if token in ("CERTO", "C"):
        return "A", status
    if token in ("ERRADO", "E") and token not in ("A", "B", "C", "D"):
        # Note: 'E' can be alternative E in A-E exams or Errado in C/E; keep 'E' as 'E'
        return "E", status
    return token, status


class PdfAnswerKeyParser(IAnswerKeyParserPort):
    """Parses answer key text or PDF bytes into `{question_number: AnswerKeyEntry}`."""

    def parse(self, content: str) -> dict[int, AnswerKeyEntry]:
        entries: dict[int, AnswerKeyEntry] = {}
        for line in content.splitlines():
            m = _LINE_RE.match(line)
            if m:
                num = int(m.group(1))
                answer, status = _normalize_token(m.group(2), m.group(3))
                entries[num] = AnswerKeyEntry(
                    question_number=num,
                    answer=answer,
                    status=status,
                )
                continue
            for pair in _PAIR_RE.finditer(line):
                num = int(pair.group(1))
                answer, status = _normalize_token(pair.group(2), None)
                entries[num] = AnswerKeyEntry(
                    question_number=num,
                    answer=answer,
                    status=status,
                )
        return entries

    def parse_pdf_bytes(self, pdf_bytes: bytes) -> dict[int, AnswerKeyEntry]:
        doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        try:
            text = "\n".join(page.get_text("text") for page in doc)
        finally:
            doc.close()
        return self.parse(text)
