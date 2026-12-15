# SPDX-License-Identifier: AGPL-3.0-only
"""Layout- and typography-aware exam category/section inspector."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

import pymupdf

from src.domain import ExamCategorySection

# End-of-objective-exam banners (discursive, essay, draft paper)
_STOP_EXAM_RE = re.compile(
    r"^(?:"
    r"prova\s+discursiva|quest[õo]es?\s+discursivas?|discursiva\b|"
    r"reda[çc][ãa]o\b|discursiva\s*[-–]\s*reda[çc][ãa]o|"
    r"estudo\s+de\s+caso\b|pe[çc]a\s+t[ée]cnica\b|"
    r"folha\s+de\s+(?:rascunho|textos?\s+definitivos?|respostas?)|"
    r"espa[çc]o\s+(?:livre|para\s+rascunho)|rascunho\b|"
    r"realiza[çc][ãa]o\s*$"
    r")",
    re.IGNORECASE,
)

# Macro section wrappers that may be immediately followed by a specific discipline heading
_MACRO_BANNER_RE = re.compile(
    r"^(?:"
    r"(?:m[óo]dulo\s+[ivx0-9]+\s*[-–:]\s*)?conhecimentos\s+"
    r"(?:gerais|b[áa]sicos|espec[íi]ficos(?:\s+(?:b[áa]sicos|avan[çc]ados))?)|"
    r"parte\s+[ivx0-9]+(?:\s*[-–:]\s*.*)?|"
    r"bloco\s+[ivx0-9]+(?:\s*[-–:]\s*.*)?"
    r")$",
    re.IGNORECASE,
)

# Non-heading labels that frequently appear bold/centered inside passages or tables
_NON_HEADING_RE = re.compile(
    r"^(?:"
    r"texto\s*[ivx0-9]*\b|figura\s*\d*|tabela\s*\d*|quadro\s*\d*|gr[áa]fico\s*\d*|"
    r"quest[ãa]o\s*\d+|discursiva\b|estudo\s+de\s+caso\b|"
    r"aten[çc][ãa]o\s*:|instru[çc][õo]es\b|observa[çc][ãa]o\s*:|"
    r"leia\b|considere\b|assinale\b|analise\b|julgue\b|marque\b|indique\b|selecione\b|"
    r"com\s+base\b|de\s+acordo\b|segundo\b|conforme\b|acerca\b|a\s+respeito\b|"
    r"adaptado\s+de|fonte\s*:|dispon[íi]vel\s+em|acesso\s+em|https?://|www\.|"
    r"sua\s+prova|tempo\b|n[ãa]o\s+ser[áa]\s+permitido|informa[çc][õo]es\s+gerais|"
    r"voc[êe]\s+deve|caderno\s+de\s+prova|boa\s+sorte|"
    r"tipo\s*\d|prova\s+objetiva|concurso\s+p[úu]blico|edital\s+n|"
    r"est[áa]\s+correto|as\s+afirmativas|s[ãa]o\s+corretas|o\s+resultado"
    r")",
    re.IGNORECASE,
)

# Sentence-like verbs/connectors that disqualify a normal bold line from being a heading
_SENTENCE_CLUE_RE = re.compile(
    r"\b(?:assinale|considere|julgue|analise|correto\s+afirmar|incorreto\s+afirmar|"
    r"op[çc][ãa]o\s+que|alternativa\s+que|afirmativas?\s+a\s+seguir|"
    r"pode-se\s+afirmar|de\s+acordo\s+com|com\s+base\s+no|segundo\s+o)\b",
    re.IGNORECASE,
)

_COVER_MARKER_RE = re.compile(
    r"(?:sua\s+prova|informa[çc][õo]es\s+gerais|n[ãa]o\s+ser[áa]\s+permitido|"
    r"instru[çc][õo]es|voc[êe]\s+deve|folha\s+de\s+respostas|cart[ãa]o\s+de\s+respostas)",
    re.IGNORECASE,
)

_ALT_PREFIX_RE = re.compile(r"^(?:\([A-E]\)|[A-E][\)\.]\s|\(\s*\)\s|[IVX]{1,4}\.\s)")
_Q_EXPLICIT_RE = re.compile(r"^(?:QUEST[ÃA]O|Quest[ãa]o)\s*0*(\d{1,3})\b")
_Q_DOT_RE = re.compile(r"^0*(\d{1,3})\s*[\.\-–]\s+\S")
_Q_BARE_RE = re.compile(r"^0*(\d{1,3})\.?$")
_Q_CEBRASPE_RE = re.compile(r"^0*(\d{1,3})\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ\"“‘\(]")


@dataclass(frozen=True)
class _LayoutLine:
    text: str
    page_idx: int
    col: int  # 0 = full/left, 1 = right
    x0: float
    x1: float
    y0: float
    y1: float
    font_size: float
    is_bold: bool
    col_x0: float
    col_width: float
    page_width: float


class ExamCategoryInspector:
    """Detects internal exam sections and strictly monotonic objective question ranges."""

    def inspect_pdf_bytes(self, raw_bytes: bytes) -> list[ExamCategorySection]:
        """Extract ordered, disjoint (section -> Qstart..Qend) categories from an exam PDF."""
        doc: Any = pymupdf.open(stream=raw_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        try:
            if len(doc) == 0:
                return []
            lines, body_size = self._extract_layout_lines(doc)
        finally:
            doc.close()

        if not lines:
            return []

        merged_lines = self._merge_multiline_headings(lines, body_size)
        return self._segment_sections(merged_lines, body_size)

    # ------------------------------------------------------------------
    # Layout & Typography Extraction
    # ------------------------------------------------------------------

    def _extract_layout_lines(self, doc: Any) -> tuple[list[_LayoutLine], float]:
        # 1. Estimate modal body font size across interior pages
        size_counts: Counter[float] = Counter()
        start_sample = 1 if len(doc) > 2 else 0
        for pno in range(start_sample, min(len(doc), 16)):
            page = doc[pno]
            h = float(page.rect.height)
            pdict = page.get_text("dict")
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    y0 = float(ln["bbox"][1])
                    if y0 < 45.0 or y0 > h - 45.0:
                        continue
                    spans = ln.get("spans", [])
                    if not spans:
                        continue
                    txt = "".join(str(s.get("text", "")) for s in spans).strip()
                    if len(txt) < 15 or self._is_watermark(txt):
                        continue
                    dominant = round(max(float(s.get("size", 10.0)) for s in spans), 1)
                    size_counts[dominant] += len(txt)

        body_size = size_counts.most_common(1)[0][0] if size_counts else 10.0

        # 2. Extract reading-order lines per page, skipping cover page
        all_lines: list[_LayoutLine] = []
        for pno in range(len(doc)):
            page = doc[pno]
            w = float(page.rect.width)
            h = float(page.rect.height)
            if pno == 0 and len(doc) > 1 and self._is_cover_page(page):
                continue

            raw_items: list[tuple[float, float, float, float, str, float, bool]] = []
            pdict = page.get_text("dict")
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    x0, y0, x1, y1 = (float(v) for v in ln["bbox"])
                    if y0 < 25.0 or y1 > h - 32.0:
                        continue
                    spans = ln.get("spans", [])
                    if not spans:
                        continue
                    txt = " ".join(
                        "".join(str(s.get("text", "")) for s in spans).split()
                    ).strip()
                    if not txt or self._is_watermark(txt):
                        continue
                    max_sz = round(max(float(s.get("size", body_size)) for s in spans), 1)
                    bold_chars = sum(
                        len(str(s.get("text", "")).strip())
                        for s in spans
                        if (int(s.get("flags", 0)) & 16) or "bold" in str(s.get("font", "")).lower()
                    )
                    total_chars = max(1, sum(len(str(s.get("text", "")).strip()) for s in spans))
                    is_bold = (bold_chars / total_chars) >= 0.65
                    raw_items.append((x0, y0, x1, y1, txt, max_sz, is_bold))

            if not raw_items:
                continue

            # Detect 2-column layout on this page
            mid = w / 2.0
            crossing = [
                it for it in raw_items if it[0] < (mid - 12.0) and it[2] > (mid + 12.0)
            ]
            # Full-width centered banners are allowed even on 2-column pages
            non_banner_crossing = [
                it for it in crossing if not (it[6] and len(it[4]) <= 70)
            ]
            is_two_col = len(non_banner_crossing) <= 2 and any(
                it[0] >= mid - 5.0 for it in raw_items
            )

            if is_two_col:
                left_items: list[_LayoutLine] = []
                right_items: list[_LayoutLine] = []
                full_banners: list[_LayoutLine] = []
                for x0, y0, x1, y1, txt, sz, is_b in raw_items:
                    if x0 < (mid - 12.0) and x1 > (mid + 12.0):
                        full_banners.append(
                            _LayoutLine(txt, pno, 0, x0, x1, y0, y1, sz, is_b, 30.0, w - 60.0, w)
                        )
                    elif x0 < mid:
                        left_items.append(
                            _LayoutLine(
                                txt, pno, 0, x0, x1, y0, y1, sz, is_b, 30.0, mid - 35.0, w
                            )
                        )
                    else:
                        right_items.append(
                            _LayoutLine(
                                txt, pno, 1, x0, x1, y0, y1, sz, is_b, mid + 5.0, mid - 35.0, w
                            )
                        )
                left_items.sort(key=lambda it: (round(it.y0, 1), it.x0))
                right_items.sort(key=lambda it: (round(it.y0, 1), it.x0))
                full_banners.sort(key=lambda it: (round(it.y0, 1), it.x0))
                # Place full-width banners before the column items below them
                top_banners = [b for b in full_banners if b.y0 < 140.0]
                other_banners = [b for b in full_banners if b.y0 >= 140.0]
                all_lines.extend(top_banners)
                all_lines.extend(left_items)
                all_lines.extend(other_banners)
                all_lines.extend(right_items)
            else:
                single = [
                    _LayoutLine(txt, pno, 0, x0, x1, y0, y1, sz, is_b, 30.0, w - 60.0, w)
                    for x0, y0, x1, y1, txt, sz, is_b in raw_items
                ]
                single.sort(key=lambda it: (round(it.y0, 1), it.x0))
                all_lines.extend(single)

        return all_lines, body_size

    @staticmethod
    def _is_watermark(txt: str) -> bool:
        low = txt.lower()
        return (
            "pcimarkpci" in low
            or "pciconcursos" in low
            or low.startswith("página ")
            or "tipo branca" in low
            or "tipo verde" in low
            or "tipo amarela" in low
            or "tipo azul" in low
        )

    @staticmethod
    def _is_cover_page(page: Any) -> bool:
        text = str(page.get_text("text") or "")
        # If page 1 already has "(A)" and "(B)" options, it's NOT a cover page
        if re.search(r"\(A\)\s+\S", text) and re.search(r"\(B\)\s+\S", text):
            return False
        if re.search(r"(?:^|\n)A\)\s+\S", text) and re.search(r"(?:^|\n)B\)\s+\S", text):
            return False
        return bool(_COVER_MARKER_RE.search(text))

    # ------------------------------------------------------------------
    # Multi-line Heading Merging
    # ------------------------------------------------------------------

    def _merge_multiline_headings(
        self, lines: list[_LayoutLine], body_size: float
    ) -> list[_LayoutLine]:
        """Merge consecutive large bold heading lines (e.g. 3-line FGV discipline titles)."""
        out: list[_LayoutLine] = []
        i = 0
        while i < len(lines):
            cur = lines[i]
            if self._is_large_bold_heading(cur, body_size) and not _MACRO_BANNER_RE.match(cur.text):
                parts = [cur.text]
                last = cur
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    if (
                        nxt.page_idx == last.page_idx
                        and nxt.col == last.col
                        and abs(nxt.font_size - last.font_size) <= 0.6
                        and nxt.is_bold
                        and (nxt.y0 - last.y1) <= max(14.0, last.font_size * 1.1)
                        and not _Q_BARE_RE.match(nxt.text)
                        and not _Q_EXPLICIT_RE.match(nxt.text)
                        and not _MACRO_BANNER_RE.match(nxt.text)
                        and not _STOP_EXAM_RE.match(nxt.text)
                    ):
                        parts.append(nxt.text)
                        last = nxt
                        j += 1
                    else:
                        break
                merged_text = " ".join(parts)
                out.append(
                    _LayoutLine(
                        text=merged_text,
                        page_idx=cur.page_idx,
                        col=cur.col,
                        x0=min(cur.x0, last.x0),
                        x1=max(cur.x1, last.x1),
                        y0=cur.y0,
                        y1=last.y1,
                        font_size=cur.font_size,
                        is_bold=True,
                        col_x0=cur.col_x0,
                        col_width=cur.col_width,
                        page_width=cur.page_width,
                    )
                )
                i = j
            else:
                out.append(cur)
                i += 1
        return out

    # ------------------------------------------------------------------
    # Heading & Question Classification
    # ------------------------------------------------------------------

    @staticmethod
    def _is_large_bold_heading(line: _LayoutLine, body_size: float) -> bool:
        return (
            line.is_bold
            and line.font_size >= body_size + 1.5
            and len(line.text) >= 4
            and not line.text[0].isdigit()
            and not _ALT_PREFIX_RE.match(line.text)
        )

    def _is_section_heading(
        self,
        line: _LayoutLine,
        body_size: float,
        *,
        has_large_headings: bool = False,
    ) -> bool:
        txt = line.text.strip()
        if len(txt) < 4 or len(txt) > 130:
            return False
        if txt[0].isdigit() or txt[0].islower():
            return False
        if _ALT_PREFIX_RE.match(txt) or _NON_HEADING_RE.match(txt):
            return False
        if _SENTENCE_CLUE_RE.search(txt):
            return False
        # Reject lines ending in sentence punctuation
        if txt[-1] in ".;?!,:":
            return False
        # Reject code/math/table fragments
        if any(ch in txt for ch in ("=", "{", "}", "[", "]", ";", "→", "↔", "==")):
            return False

        # Signal A: Large bold heading (FGV, modern layouts)
        if line.is_bold and line.font_size >= body_size + 1.5:
            return True

        # Signal B: Macro banner regardless of font size (FCC, CEBRASPE, FUMARC, IBFC)
        if _MACRO_BANNER_RE.match(txt) and (line.is_bold or txt.isupper()):
            return True

        # If this exam already uses large bold discipline headings (e.g. FGV 14pt),
        # ignore same-size bold centered labels (they are table/chart headers).
        if has_large_headings:
            return False

        # Signal C: Bold centered or ALL-CAPS discipline title (FCC, IBFC, CEBRASPE)
        if line.font_size >= body_size - 0.3 and len(txt) <= 75:
            words = txt.split()
            if len(words) > 10:
                return False
            letters = [c for c in txt if c.isalpha()]
            is_all_caps = len(letters) >= 5 and all(c.isupper() for c in letters)
            if line.is_bold:
                line_center = (line.x0 + line.x1) / 2.0
                col_center = line.col_x0 + (line.col_width / 2.0)
                page_center = line.page_width / 2.0
                is_centered = (
                    (abs(line_center - col_center) <= 38.0 and (line.x0 - line.col_x0) >= 22.0)
                    or (abs(line_center - page_center) <= 45.0 and line.x0 >= 90.0)
                )
                if is_centered or (is_all_caps and len(words) <= 6):
                    return True
            elif is_all_caps and 2 <= len(words) <= 6 and not any(ch.isdigit() for ch in txt):
                # Fallback for plain/OCR PDFs without embedded bold font metadata
                return True

        return False

    @staticmethod
    def _extract_question_number(
        line: _LayoutLine,
        *,
        last_q: int,
        seen_any: bool,
    ) -> int | None:
        txt = line.text.strip()
        if not txt:
            return None

        # 1. Explicit "Questão 15"
        m = _Q_EXPLICIT_RE.match(txt)
        if m:
            qnum = int(m.group(1))
            if _is_valid_next_q(qnum, last_q, seen_any):
                return qnum
            return None

        # 2. "15. Enunciado..." or "15 - Enunciado..."
        m = _Q_DOT_RE.match(txt)
        if m:
            qnum = int(m.group(1))
            near_left = (line.x0 - line.col_x0) <= 35.0
            if near_left and _is_valid_next_q(qnum, last_q, seen_any):
                return qnum
            return None

        # 3. Standalone number "15" or "15." (FGV / FCC / CEBRASPE)
        m = _Q_BARE_RE.match(txt)
        if m:
            qnum = int(m.group(1))
            near_left = (line.x0 - line.col_x0) <= 42.0
            if not near_left:
                return None
            if not seen_any:
                # First question must be 1 (or 51/61 for CEBRASPE specific-only booklets)
                if qnum in (1, 2, 51, 61):
                    return qnum
                return None
            # For bare numbers, require either bold OR exact next sequential number
            if qnum == last_q + 1:
                return qnum
            if line.is_bold and last_q < qnum <= last_q + 4:
                return qnum
            return None

        # 4. CEBRASPE style: "51 Em relação ao..." (bold/left-aligned number + capital letter)
        m = _Q_CEBRASPE_RE.match(txt)
        if m:
            qnum = int(m.group(1))
            near_left = (line.x0 - line.col_x0) <= 30.0
            if near_left and len(txt) >= 18 and _is_valid_next_q(qnum, last_q, seen_any):
                return qnum

        return None

    # ------------------------------------------------------------------
    # Section Segmentation
    # ------------------------------------------------------------------

    def _segment_sections(
        self, lines: list[_LayoutLine], body_size: float
    ) -> list[ExamCategorySection]:
        large_heading_count = sum(
            1
            for ln in lines
            if self._is_large_bold_heading(ln, body_size)
            and not _NON_HEADING_RE.match(ln.text)
            and not _STOP_EXAM_RE.match(ln.text)
        )
        has_large_headings = large_heading_count >= 2

        sections: list[tuple[str, list[int]]] = []
        current_name = "Prova Completa"
        current_nums: list[int] = []
        pending_macro: str | None = None
        last_q = 0
        seen_any = False

        def flush_current() -> None:
            nonlocal current_nums
            if current_nums:
                sections.append((current_name, list(current_nums)))
                current_nums = []

        for line in lines:
            txt = line.text.strip()
            # Stop immediately upon entering Discursive / Essay / Draft banner
            if (
                seen_any
                and last_q >= 5
                and (line.is_bold or txt.isupper() or line.font_size >= body_size + 1.0)
                and _STOP_EXAM_RE.match(txt)
            ):
                break

            # Check question number first if it's clearly a question header
            qnum = self._extract_question_number(line, last_q=last_q, seen_any=seen_any)
            if qnum is not None:
                if pending_macro is not None:
                    flush_current()
                    current_name = pending_macro
                    pending_macro = None
                seen_any = True
                last_q = qnum
                current_nums.append(qnum)
                continue

            # Check section heading
            if self._is_section_heading(line, body_size, has_large_headings=has_large_headings):
                clean_name = _normalize_heading_name(txt)
                if _MACRO_BANNER_RE.match(txt):
                    # Defer committing macro banner in case a specific discipline follows
                    pending_macro = clean_name
                else:
                    pending_macro = None
                    if clean_name.lower() != current_name.lower():
                        flush_current()
                        current_name = clean_name

        flush_current()

        return [
            ExamCategorySection(
                name=name,
                start_question=nums[0],
                end_question=nums[-1],
                question_count=len(nums),
            )
            for name, nums in sections
            if nums
        ]


def _is_valid_next_q(qnum: int, last_q: int, seen_any: bool) -> bool:
    if not (1 <= qnum <= 150):
        return False
    if not seen_any:
        return qnum <= 5 or qnum in (51, 61)
    return last_q < qnum <= last_q + 5


def _normalize_heading_name(raw: str) -> str:
    collapsed = " ".join(raw.split()).strip(" -–:")
    if collapsed.isupper():
        # Convert ALL-CAPS to readable Portuguese title case while keeping acronyms
        acronyms = {"TI", "TIC", "SQL", "LGPD", "LAI", "TRT", "TRF", "TCE", "TJ", "STJ", "STF"}
        minor = {"de", "da", "do", "das", "dos", "e", "em", "no", "na", "nos", "nas", "para", "por"}
        words = collapsed.split()
        titled: list[str] = []
        for idx, w in enumerate(words):
            clean = w.strip("(),.-")
            if clean in acronyms:
                titled.append(w)
            elif idx > 0 and w.lower() in minor:
                titled.append(w.lower())
            else:
                titled.append(w.capitalize())
        return " ".join(titled)
    return collapsed
