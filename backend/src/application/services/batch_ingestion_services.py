# SPDX-License-Identifier: AGPL-3.0-only
"""Services for classifying PDF roles and matching exams with official answer keys."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

import pymupdf

PdfRole = Literal["EXAM_BOOKLET", "ANSWER_KEY", "KNOWLEDGE_MATERIAL"]

_BOARDS = ("CEBRASPE", "CESPE", "FGV", "FCC", "VERBENA", "ENEM", "VUNESP", "IBFC")
_YEAR_RE = re.compile(r"\b(20[1-3]\d)\b")
_EXAM_TYPE_RE = re.compile(
    r"\b(tipo\s*\d+|caderno\s*[a-e]|prova\s*(?:branca|azul|amarela|verde|rosa))\b",
    re.IGNORECASE,
)
_ORGAN_RE = re.compile(r"\b(TCE[-\s]?[A-Z]{2}|TCU|CGU|STF|STJ|INEP|TRT|TRF)\b", re.IGNORECASE)
_QUESTION_HDR_RE = re.compile(r"(?m)^\s*(?:QUEST[ÃA]O\s+\d+|\d{1,3}\s*[\.\)\-])\s+")
_ALT_MARKER_RE = re.compile(r"(?m)^\s*\(?[A-E]\)?[\)\.\-:]\s+")
_KEY_PAIR_RE = re.compile(
    r"(?:^|\s)\d{1,3}\s*[,;:\-\s]+\s*(?:[A-E]|ANULADA|ALTERADA|CERTO|ERRADO|X|\*)(?=\s|$)",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]{3,}")


def _ascii_lower(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()


def extract_first_pages_text(pdf_bytes: bytes, max_pages: int = 2) -> str:
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        chunks = [page.get_text("text") for page in list(doc)[:max_pages]]
        return "\n".join(str(c) for c in chunks)
    finally:
        doc.close()


def extract_all_text(pdf_bytes: bytes) -> str:
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        return "\n".join(str(page.get_text("text")) for page in doc)
    finally:
        doc.close()


@dataclass(frozen=True)
class ExamSignature:
    filename: str
    board: str
    year: int | None
    organ: str | None
    exam_type: str | None
    tokens: frozenset[str]
    is_definitive: bool
    is_preliminar: bool


class PdfRoleClassifierService:
    """Classifies an uploaded PDF as EXAM_BOOKLET, ANSWER_KEY or KNOWLEDGE_MATERIAL."""

    def classify(self, filename: str, text_sample: str) -> PdfRole:
        low_name = _ascii_lower(filename)
        low_text = _ascii_lower(text_sample)

        q_headers = len(_QUESTION_HDR_RE.findall(text_sample))
        alt_markers = len(_ALT_MARKER_RE.findall(text_sample))
        key_pairs = len(_KEY_PAIR_RE.findall(text_sample))

        has_gabarito_hint = "gabarito" in low_name or "gabarito" in low_text[:400]
        if (has_gabarito_hint and alt_markers < 3) or (key_pairs >= 4 and alt_markers < 3):
            return "ANSWER_KEY"
        if (q_headers >= 1 and alt_markers >= 2) or (
            q_headers >= 2 and ("certo" in low_text or "errado" in low_text)
        ):
            return "EXAM_BOOKLET"
        if has_gabarito_hint and key_pairs >= 1:
            return "ANSWER_KEY"
        return "KNOWLEDGE_MATERIAL"

    def extract_signature(self, filename: str, text_sample: str) -> ExamSignature:
        combined = f"{filename}\n{text_sample[:1200]}"
        upper = combined.upper()
        board = "Desconhecida"
        for b in _BOARDS:
            if b in upper:
                board = "CEBRASPE" if b == "CESPE" else b
                break

        year_m = _YEAR_RE.search(combined)
        year = int(year_m.group(1)) if year_m else None

        organ_m = _ORGAN_RE.search(combined)
        organ = organ_m.group(1).upper().replace(" ", "-") if organ_m else None

        type_m = _EXAM_TYPE_RE.search(combined)
        exam_type = _ascii_lower(type_m.group(1)) if type_m else None

        low = _ascii_lower(combined)
        is_definitive = "definitivo" in low or "pos-recurso" in low or "pos recurso" in low
        is_preliminar = "preliminar" in low

        raw_tokens = set(_WORD_RE.findall(_ascii_lower(filename)))
        ignored = {"pdf", "prova", "gabarito", "caderno", "oficial", "preliminar", "definitivo"}
        tokens = frozenset(t for t in raw_tokens if t not in ignored)

        return ExamSignature(
            filename=filename,
            board=board,
            year=year,
            organ=organ,
            exam_type=exam_type,
            tokens=tokens,
            is_definitive=is_definitive,
            is_preliminar=is_preliminar,
        )


class ExamAnswerKeyMatcherService:
    """Computes affinity between exam booklets and answer keys, preferring definitive keys."""

    def score_affinity(self, exam: ExamSignature, key: ExamSignature) -> float:
        score = 0.0
        if exam.board != "Desconhecida" and key.board != "Desconhecida":
            if exam.board == key.board:
                score += 4.0
            else:
                return -1.0  # Incompatible boards never match

        if exam.year is not None and key.year is not None:
            if exam.year == key.year:
                score += 3.0
            else:
                return -1.0  # Incompatible years never match

        if exam.organ and key.organ:
            if exam.organ == key.organ:
                score += 3.0
            else:
                score -= 2.0

        if exam.exam_type and key.exam_type:
            if exam.exam_type == key.exam_type:
                score += 3.0
            else:
                return -1.0  # Different exam booklet types (e.g. Tipo 1 vs Tipo 2)

        overlap = len(exam.tokens & key.tokens)
        score += overlap * 1.5

        if key.is_definitive:
            score += 0.8
        elif key.is_preliminar:
            score += 0.2
        return score

    def match_batch(
        self,
        exams: list[ExamSignature],
        keys: list[ExamSignature],
        min_score: float = 1.5,
    ) -> dict[str, tuple[ExamSignature, float]]:
        """Returns `{exam.filename: (best_key, score)}` prioritizing definitive keys."""
        candidates: list[tuple[float, int, int]] = []
        for e_idx, exam in enumerate(exams):
            for k_idx, key in enumerate(keys):
                s = self.score_affinity(exam, key)
                if s >= min_score:
                    candidates.append((s, e_idx, k_idx))

        candidates.sort(key=lambda item: item[0], reverse=True)
        matched: dict[str, tuple[ExamSignature, float]] = {}
        used_keys: set[int] = set()
        for s, e_idx, k_idx in candidates:
            exam_name = exams[e_idx].filename
            if exam_name in matched or k_idx in used_keys:
                continue
            matched[exam_name] = (keys[k_idx], s)
            used_keys.add(k_idx)
        return matched
