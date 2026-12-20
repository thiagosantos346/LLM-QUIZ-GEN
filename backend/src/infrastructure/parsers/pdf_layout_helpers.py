# SPDX-License-Identifier: AGPL-3.0-only
"""Pure layout, watermark, word-grouping, drawing-clustering, and 2-column sorting helpers."""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from src.domain import ParsedTextBlock

_WATERMARK_LINE_RES = (
    re.compile(r"(?i)www\.pciconcursos\.com\.br"),
    re.compile(r"(?i)pcimarkpci\s+[A-Za-z0-9:+/=.-]+"),
    re.compile(r"(?i)Caderno de Prova\s*['’\"]?[A-Z0-9]+['’\"]?,?\s*(?:Tipo\s*\d+)?"),
    re.compile(r"(?i)concursosfcc\.com"),
    re.compile(r"(?i)fgv\s+conhecimento"),
    re.compile(r"(?i)direitos\s+reservados"),
    re.compile(r"(?i)^p[áa]gina\s+\d+(?:\s+de\s+\d+)?$"),
    re.compile(r"(?i)^espa[çc]o\s+livre$"),
    re.compile(r"(?i)^fimdotexto$"),
    re.compile(r"(?i)^realiza[çc][ãa]o$"),
    re.compile(r"(?i)^--\s*(?:provas?\s+objetivas?|conhecimentos\s+(?:gerais|b[áa]sicos|espec[íi]ficos))\s*--$"),
    re.compile(r"(?i)^para\s+voc[êe]\s+destacar\s+e\s+conferir\s+o\s+seu\s+gabarito$"),
    re.compile(r"(?i)^aguarde\s+autoriza[çc][ãa]o\s+para\s+virar\s+o\s+caderno"),
    re.compile(r"^[_—–\-]{6,}$"),
)
_INLINE_ALT_SPLIT_RE = re.compile(r"\s+(?=\([A-E]\)\s)")
_QUESTION_START_RE = re.compile(
    r"^\s*(?:(?:QUEST[ÃA]O|Quest[ãa]o)\s*\d{1,3}\b|\d{1,3}\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ“\"(\d]))"
)
_ASSOC_START_RE = re.compile(
    r"(?:(?:Aten[çc][ãa]o\s*:\s*)?As\s+quest[õo]es\s+de\s+n[úu]meros"
    r"|Texto(?:\s+associado)?\s+(?:para\s+as|às|para\s+a)\s+quest[õo]es?"
    r"|(?:Leia|Considere)\s+o\s+texto|Para\s+responder\s+(?:às|as)\s+quest[õo]es)",
    re.IGNORECASE,
)


def _is_watermark_line(line: str, repeated_lines: set[str]) -> bool:
    cleaned = line.strip()
    if not cleaned:
        return True
    if cleaned.upper() == "RASCUNHO":
        return True
    if any(rx.search(cleaned) for rx in _WATERMARK_LINE_RES):
        return True
    return cleaned in repeated_lines


def _group_words_into_lines(
    words: list[tuple[float, float, float, float, str]],
    column: int,
    y_tol: float = 3.0,
) -> list[ParsedTextBlock]:
    """Groups word bounding boxes on the same horizontal baseline (ported from TCE-GO-2027)."""
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: (round(w[1] / y_tol) * y_tol, w[0]))
    grouped: list[list[tuple[float, float, float, float, str]]] = []
    cur_line = [sorted_w[0]]
    cur_top = sorted_w[0][1]
    for w in sorted_w[1:]:
        if abs(w[1] - cur_top) <= y_tol:
            cur_line.append(w)
        else:
            grouped.append(cur_line)
            cur_line = [w]
            cur_top = w[1]
    if cur_line:
        grouped.append(cur_line)

    col_min_x = min(w[0] for w in words)
    blocks: list[ParsedTextBlock] = []
    for grp in grouped:
        grp.sort(key=lambda item: item[0])
        text = " ".join(item[4] for item in grp).strip()
        # Merge adjacent underlined words ("<u>a</u> <u>b</u>" -> "<u>a b</u>")
        text = re.sub(r"</u>\s+<u>", " ", text)
        if not text:
            continue
        x0 = grp[0][0]
        # Preserve horizontal indentation (e.g. Python/SQL/C code blocks) relative to column margin
        indent_px = x0 - col_min_x
        if indent_px >= 10.0:
            indent_spaces = min(12, int(round(indent_px / 6.0)))
            text = f"{' ' * indent_spaces}{text}"
        y0 = min(item[1] for item in grp)
        y1 = max(item[3] for item in grp)
        blocks.append(ParsedTextBlock(text=text, column=column, y0=y0, y1=y1))
    return blocks


def _rects_near(a: Any, b: Any, margin: float = 6.0) -> bool:
    return not (
        a.x1 + margin < b.x0
        or b.x1 + margin < a.x0
        or a.y1 + margin < b.y0
        or b.y1 + margin < a.y0
    )


def _aspect_ok(w: float, h: float) -> bool:
    if w < 45.0 or h < 35.0:
        return False
    ratio = max(w / h, h / w)
    return ratio <= 10.0


_QUESTION_PROSE_NOISE_RE = re.compile(
    r"(?:QUEST[ÃA]O\s+\d+|\(A\)[\s\S]{5,}\(B\)|\n[A-E]\)\s+)",
    re.IGNORECASE,
)


def _cluster_drawing_rects(page: Any) -> list[Any]:
    """Clusters vector drawings into tight diagram boxes, discarding page chrome & text frames."""
    pw, ph = float(page.rect.width), float(page.rect.height)
    if pw <= 0 or ph <= 0:
        return []

    drawings = page.get_drawings()
    # Scanned / vectorized-glyph pages (e.g. 30,000+ micro-paths) are NOT clean diagrams
    if not drawings or len(drawings) > 3500:
        return []

    top_chrome = ph * 0.075
    bot_chrome = ph * 0.925

    raw_items: list[tuple[Any, int]] = []
    for d in drawings:
        r = d.get("rect")
        if r is None:
            continue
        # Discard invisible white/transparent text-background shading rects (Word text highlight)
        stroke = d.get("color")
        fill = d.get("fill")
        if stroke is None and (
            fill is None or (isinstance(fill, (tuple, list)) and all(c >= 0.95 for c in fill))
        ):
            continue
        rw, rh = float(r.width), float(r.height)
        if rw < 3.0 and rh < 3.0:
            continue
        # Discard header/footer chrome
        if float(r.y1) <= top_chrome or float(r.y0) >= bot_chrome:
            continue
        # Discard page/column separator rules & full-page border frames
        if rw > pw * 0.55 and rh < 4.5:
            continue
        if rh > ph * 0.45 and rw < 4.5:
            continue
        if rw > pw * 0.82 and rh > ph * 0.70:
            continue
        items_count = len(d.get("items", ())) or 1
        raw_items.append((pymupdf.Rect(r), items_count))  # type: ignore[no-untyped-call]

    if not raw_items:
        return []

    clusters: list[tuple[Any, int]] = []
    for rect, count in raw_items:
        merged = False
        for idx, (existing, ex_count) in enumerate(clusters):
            if _rects_near(existing, rect, margin=6.0):
                clusters[idx] = (existing | rect, ex_count + count)
                merged = True
                break
        if not merged:
            clusters.append((rect, count))

    changed = True
    while changed:
        changed = False
        next_clusters: list[tuple[Any, int]] = []
        for c, cnt in clusters:
            hit = False
            for idx, (ex, ex_cnt) in enumerate(next_clusters):
                if _rects_near(ex, c, margin=6.0):
                    next_clusters[idx] = (ex | c, ex_cnt + cnt)
                    hit = True
                    changed = True
                    break
            if not hit:
                next_clusters.append((c, cnt))
        clusters = next_clusters

    page_area = pw * ph
    valid: list[Any] = []
    for rect, primitive_count in clusters:
        w, h = float(rect.width), float(rect.height)
        if not _aspect_ok(w, h):
            continue
        # Never capture full-page or half-page layout frames
        if (w * h) / page_area > 0.45:
            continue
        if w > pw * 0.85 and h > ph * 0.55:
            continue
        clip_text = str(page.get_text("text", clip=rect) or "").strip()
        if "rascunho" in clip_text.lower():
            continue
        # Discard boxes enclosing full question text / alternatives (text callout, not a figure)
        if _QUESTION_PROSE_NOISE_RE.search(clip_text):
            continue
        if len(clip_text) > 350 and primitive_count < 25:
            continue
        # Require real graphic complexity (not a single border/underline)
        if primitive_count < 3 and len(clip_text) < 20:
            continue
        if primitive_count <= 2 and len(clip_text) > 120:
            continue
        valid.append(rect)
    return valid


class TwoColumnLayoutSorter:
    """Separates full-width headers from strict Left -> Right column order."""

    def sort_blocks(
        self,
        blocks: list[tuple[float, float, float, float, str]],
        page_width: float,
    ) -> list[ParsedTextBlock]:
        if not blocks:
            return []
        mid_x = page_width * 0.50
        narrow_left = [
            b
            for b in blocks
            if (b[2] - b[0]) <= page_width * 0.65 and ((b[0] + b[2]) / 2.0) < mid_x
        ]
        narrow_right = [
            b
            for b in blocks
            if (b[2] - b[0]) <= page_width * 0.65 and ((b[0] + b[2]) / 2.0) >= mid_x
        ]
        is_two_col = len(narrow_left) > 0 and len(narrow_right) > 0

        if not is_two_col:
            ordered = sorted(blocks, key=lambda b: (b[1], b[0]))
            return [ParsedTextBlock(text=b[4], column=0, y0=b[1], y1=b[3]) for b in ordered]

        full_width: list[tuple[float, float, float, float, str]] = []
        left_col: list[tuple[float, float, float, float, str]] = []
        right_col: list[tuple[float, float, float, float, str]] = []

        for b in blocks:
            x0, _y0, x2, _y1, _text = b
            width = x2 - x0
            x_center = (x0 + x2) / 2.0
            if width > page_width * 0.65:
                full_width.append(b)
            elif x_center < mid_x:
                left_col.append(b)
            else:
                right_col.append(b)

        full_width.sort(key=lambda b: (b[1], b[0]))
        left_col.sort(key=lambda b: (b[1], b[0]))
        right_col.sort(key=lambda b: (b[1], b[0]))

        return [
            *[ParsedTextBlock(text=b[4], column=0, y0=b[1], y1=b[3]) for b in full_width],
            *[ParsedTextBlock(text=b[4], column=1, y0=b[1], y1=b[3]) for b in left_col],
            *[ParsedTextBlock(text=b[4], column=2, y0=b[1], y1=b[3]) for b in right_col],
        ]


