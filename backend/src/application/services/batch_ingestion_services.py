# SPDX-License-Identifier: AGPL-3.0-only
"""Services for PDF role classification and 3-layer Exam <-> AnswerKey matching."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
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
_QUESTION_HDR_RE = re.compile(r"(?m)^\s*(?:QUEST[ÃA]O\s+(\d+)|(\d{1,3})\s*[\.\)\-])\s+")
_ALT_MARKER_RE = re.compile(r"(?m)^\s*\(?[A-E]\)?[\)\.\-:]\s+")
_KEY_PAIR_RE = re.compile(
    r"(?:^|\s)(\d{1,3})\s*[,;:\-\s]+\s*(?:[A-E]|ANULADA|ALTERADA|CERTO|ERRADO|X|\*)(?=\s|$)",
    re.IGNORECASE,
)
_ROLE_HINT_RE = re.compile(
    r"(?:cargo|especialidade|emprego|fun[çc][ãa]o)\s*[:\-]?\s*([^\n.;]{3,80})",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_IGNORED_TOKENS = frozenset(
    {"pdf", "prova", "gabarito", "caderno", "oficial", "preliminar", "definitivo", "recurso"}
)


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
    question_numbers: frozenset[int] = frozenset()
    role_tokens: frozenset[str] = frozenset()
    header_preview: str = ""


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
        if any(
            marker in low_text
            for marker in (
                "prova objetiva",
                "caderno de questoes",
                "caderno de prova",
                "questoes objetivas",
                "folha de respostas",
            )
        ):
            return "EXAM_BOOKLET"
        return "KNOWLEDGE_MATERIAL"

    def extract_signature(
        self,
        filename: str,
        text_sample: str,
        *,
        question_numbers: frozenset[int] | None = None,
    ) -> ExamSignature:
        combined = f"{filename}\n{text_sample[:1400]}"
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
        tokens = frozenset(t for t in raw_tokens if t not in _IGNORED_TOKENS)

        role_tokens: set[str] = set()
        for rm in _ROLE_HINT_RE.finditer(combined):
            role_tokens.update(
                t for t in _WORD_RE.findall(_ascii_lower(rm.group(1))) if t not in _IGNORED_TOKENS
            )

        if question_numbers is not None:
            q_nums = question_numbers
        else:
            found_q = {
                int(m.group(1) or m.group(2))
                for m in _QUESTION_HDR_RE.finditer(text_sample)
                if 1 <= int(m.group(1) or m.group(2)) <= 200
            }
            if not found_q:
                found_q = {
                    int(m.group(1))
                    for m in _KEY_PAIR_RE.finditer(text_sample)
                    if 1 <= int(m.group(1)) <= 200
                }
            q_nums = frozenset(found_q)

        return ExamSignature(
            filename=filename,
            board=board,
            year=year,
            organ=organ,
            exam_type=exam_type,
            tokens=tokens,
            is_definitive=is_definitive,
            is_preliminar=is_preliminar,
            question_numbers=q_nums,
            role_tokens=frozenset(role_tokens),
            header_preview=text_sample[:600],
        )


class ExamAnswerKeyMatcherService:
    """3-Layer matcher: structural number filter, weighted attributes, LLM tie-break."""

    def is_structurally_compatible(self, exam: ExamSignature, key: ExamSignature) -> bool:
        """Layer 1: numeric interval/overlap compatibility before scoring text."""
        if not exam.question_numbers or not key.question_numbers:
            return True
        overlap = len(exam.question_numbers & key.question_numbers)
        if overlap == 0:
            return False
        if overlap / len(exam.question_numbers) < 0.50:
            return False
        diff = abs(len(exam.question_numbers) - len(key.question_numbers))
        allowed = max(5, int(0.35 * max(len(exam.question_numbers), len(key.question_numbers))))
        return diff <= allowed

    def score_affinity(self, exam: ExamSignature, key: ExamSignature) -> float:
        """Layer 2: multi-attribute weighted score + definitive priority."""
        if not self.is_structurally_compatible(exam, key):
            return -1.0

        score = 0.0
        if exam.board != "Desconhecida" and key.board != "Desconhecida":
            if exam.board == key.board:
                score += 3.0
            else:
                return -1.0

        if exam.year is not None and key.year is not None:
            if exam.year == key.year:
                score += 3.0
            else:
                return -1.0

        if exam.organ and key.organ:
            if exam.organ == key.organ:
                score += 2.0
            else:
                score -= 2.0

        if exam.exam_type and key.exam_type:
            if exam.exam_type == key.exam_type:
                score += 4.0
            else:
                return -1.0

        if exam.role_tokens and key.role_tokens:
            union = exam.role_tokens | key.role_tokens
            jaccard = len(exam.role_tokens & key.role_tokens) / len(union)
            score += 2.0 * jaccard

        score += len(exam.tokens & key.tokens) * 1.0

        if exam.question_numbers and key.question_numbers:
            overlap = len(exam.question_numbers & key.question_numbers)
            score += (overlap / len(exam.question_numbers)) * 1.5

        if key.is_definitive:
            score += 1.0
        elif key.is_preliminar:
            score += 0.2
        return score

    def match_batch(
        self,
        exams: list[ExamSignature],
        keys: list[ExamSignature],
        *,
        min_score: float = 1.5,
        tie_breaker: Callable[[ExamSignature, list[ExamSignature]], ExamSignature | None]
        | None = None,
    ) -> dict[str, tuple[ExamSignature, float]]:
        """Matches exams to keys; applies Layer-3 LLM tie-breaker when top candidates tie."""
        candidates: list[tuple[float, int, int]] = []
        for e_idx, exam in enumerate(exams):
            scored_for_exam: list[tuple[float, int]] = []
            for k_idx, key in enumerate(keys):
                s = self.score_affinity(exam, key)
                if s >= min_score:
                    scored_for_exam.append((s, k_idx))
            if not scored_for_exam:
                continue
            scored_for_exam.sort(key=lambda x: x[0], reverse=True)
            if (
                tie_breaker is not None
                and len(scored_for_exam) >= 2
                and abs(scored_for_exam[0][0] - scored_for_exam[1][0]) < 0.15
                and keys[scored_for_exam[0][1]].is_definitive
                == keys[scored_for_exam[1][1]].is_definitive
            ):
                tied_keys = [keys[idx] for _, idx in scored_for_exam[:2]]
                chosen = tie_breaker(exam, tied_keys)
                if chosen is not None:
                    for s, k_idx in scored_for_exam:
                        if keys[k_idx].filename == chosen.filename:
                            candidates.append((s + 0.5, e_idx, k_idx))
                        else:
                            candidates.append((s, e_idx, k_idx))
                    continue
            for s, k_idx in scored_for_exam:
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
