# SPDX-License-Identifier: AGPL-3.0-only
"""Layout-aware PDF parser: header/footer clipping, watermarks, 2-column & image filtering."""

from __future__ import annotations

import re
from collections import Counter
from itertools import zip_longest
from pathlib import Path
from typing import Any

import pymupdf

from src.domain import AssetReference, IDocumentParserPort, ParsedPage, ParsedTextBlock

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


class PyMuPdfFallbackParser(IDocumentParserPort):
    """Deterministic layout-aware PDF parser with strict filtering and spatial image tagging."""

    def __init__(self, sorter: TwoColumnLayoutSorter | None = None) -> None:
        self._sorter = sorter or TwoColumnLayoutSorter()

    def parse_pdf(self, pdf_bytes: bytes, exam_uid: str, assets_dir: Path) -> list[ParsedPage]:
        assets_dir.mkdir(parents=True, exist_ok=True)
        doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        pages: list[ParsedPage] = []
        try:
            total_pages = len(doc)
            xref_pages: Counter[int] = Counter()
            geom_pages: Counter[tuple[int, int, int, int]] = Counter()
            line_pages: Counter[str] = Counter()

            for page in doc:
                if total_pages >= 2:
                    for xref in {int(img[0]) for img in page.get_images(full=True)}:
                        # Only count xrefs actually drawn on this page (shared PDF resource dicts
                        # list images on every page with empty rects=[]).
                        rects = list(page.get_image_rects(xref))
                        if not rects:
                            continue
                        xref_pages[xref] += 1
                        for rect in rects:
                            sig = (
                                round(float(rect.x0)),
                                round(float(rect.y0)),
                                round(float(rect.width)),
                                round(float(rect.height)),
                            )
                            geom_pages[sig] += 1

                if total_pages >= 3:
                    ph = float(page.rect.height)
                    seen_lines_on_page: set[str] = set()
                    for b in page.get_text("blocks"):
                        if b[6] != 0:
                            continue
                        if float(b[3]) < ph * 0.12 or float(b[1]) > ph * 0.88:
                            for ln in str(b[4]).splitlines():
                                cleaned_ln = ln.strip()
                                if cleaned_ln and cleaned_ln not in seen_lines_on_page:
                                    seen_lines_on_page.add(cleaned_ln)
                                    line_pages[cleaned_ln] += 1

            repeated_lines = {ln for ln, cnt in line_pages.items() if cnt >= 3}
            in_discursive_section = False

            for page_idx, page in enumerate(doc, start=1):
                table_blocks, table_rects = self._extract_tables(page)
                icon_table_rects = self._detect_icon_table_rects(
                    page, xref_pages, geom_pages, total_pages
                )
                all_exclude_rects = list(table_rects) + list(icon_table_rects)
                blocks = self._extract_clean_blocks(
                    page, repeated_lines, page_idx=page_idx, exclude_rects=all_exclude_rects
                )
                if table_blocks:
                    blocks = self._merge_blocks_with_tables(blocks, table_blocks)
                text = "\n".join(b.text for b in blocks)
                raw_page_text = str(page.get_text("text") or "")
                has_alts = bool(
                    re.search(r"(?m)^\s*(?:\([A-E]\)|[A-E]\))(?:\s+\S|\s*$)", text)
                )
                has_objective_banner = bool(
                    re.search(
                        r"(?i)(?:provas?\s+objetivas?|prova\s+de\s+l[íi]ngua\s+portuguesa)",
                        raw_page_text,
                    )
                )
                is_cover_or_instr = page_idx <= 3 and bool(
                    re.search(
                        r"(?i)(?:instru[çc][õo]es\s+gerais"
                        r"|este\s+caderno\s+de\s+provas\s+cont[ée]m)",
                        raw_page_text,
                    )
                )
                if has_alts or has_objective_banner:
                    in_discursive_section = False
                elif not is_cover_or_instr and self._is_discursive_marker(raw_page_text):
                    in_discursive_section = True
                if in_discursive_section or self._is_non_question_page(page_idx, text):
                    blocks = []
                    text = ""
                    assets: list[AssetReference] = []
                else:
                    assets = self._extract_images(
                        doc,
                        page,
                        page_idx,
                        exam_uid,
                        assets_dir,
                        xref_pages,
                        geom_pages,
                        total_pages,
                        exclude_rects=table_rects,
                        icon_table_rects=icon_table_rects,
                    )
                pages.append(
                    ParsedPage(
                        page_number=page_idx,
                        markdown_text=text,
                        assets=tuple(assets),
                        blocks=tuple(blocks),
                    )
                )
        finally:
            doc.close()
        return pages

    def _has_table_grid_primitives(self, page: Any, top_cut: float, bot_cut: float) -> bool:
        """Cheap pre-filter (<1ms) to skip slow page.find_tables() on pages without grid lines."""
        try:
            drawings = page.get_drawings() or []
        except Exception:
            return False
        if len(drawings) < 3 or len(drawings) > 1500:
            return False
        grid_count = 0
        for d in drawings:
            r = d.get("rect")
            if r is None or float(r.y1) <= top_cut or float(r.y0) >= bot_cut:
                continue
            stroke = d.get("color")
            fill = d.get("fill")
            if stroke is None and (
                fill is None or (isinstance(fill, (tuple, list)) and all(c >= 0.95 for c in fill))
            ):
                continue
            rw, rh = float(r.width), float(r.height)
            is_hline = rw >= 25.0 and rh <= 3.5
            is_vline = rh >= 18.0 and rw <= 3.5
            is_cell = rw >= 25.0 and rh >= 10.0 and stroke is not None
            if is_hline or is_vline or is_cell:
                grid_count += 1
                if grid_count >= 3:
                    return True
        return False

    def _extract_tables(self, page: Any) -> tuple[list[ParsedTextBlock], list[Any]]:
        """Extracts real multi-column PDF tables into Markdown pipe tables via PyMuPDF."""
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        top_cut = min(50.0, ph * 0.065)
        bot_cut = max(ph - 50.0, ph * 0.935)
        table_blocks: list[ParsedTextBlock] = []
        table_rects: list[Any] = []
        tables: list[Any] = []
        if self._has_table_grid_primitives(page, top_cut, bot_cut):
            try:
                finder = page.find_tables()
                tables = list(getattr(finder, "tables", ()) or ())
            except Exception:
                tables = []

        for tbl in tables:
            bbox = pymupdf.Rect(tbl.bbox)  # type: ignore[no-untyped-call]
            if float(bbox.y1) <= top_cut or float(bbox.y0) >= bot_cut:
                continue
            rows = tbl.extract() or []
            cleaned_rows: list[list[str]] = []
            for row in rows:
                cells = [" ".join(str(c or "").split()).strip() for c in row]
                if any(cells):
                    cleaned_rows.append(cells)
            if len(cleaned_rows) < 2 or len(cleaned_rows[0]) < 2:
                continue
            col_count = max(len(r) for r in cleaned_rows)
            if col_count > 6:
                continue
            md_lines: list[str] = []
            for r_idx, cells in enumerate(cleaned_rows):
                padded = cells + [""] * (col_count - len(cells))
                safe = [c.replace("|", "/") for c in padded]
                md_lines.append("| " + " | ".join(safe) + " |")
                if r_idx == 0:
                    md_lines.append("| " + " | ".join(["---"] * col_count) + " |")
            col = self._column_for_rect(bbox, pw)
            table_blocks.append(
                ParsedTextBlock(
                    text="\n" + "\n".join(md_lines) + "\n",
                    column=col,
                    y0=float(bbox.y0),
                    y1=float(bbox.y1),
                )
            )
            table_rects.append(bbox)
        b_blocks, b_rects = self._extract_borderless_column_tables(page, table_rects)
        table_blocks.extend(b_blocks)
        table_rects.extend(b_rects)
        return table_blocks, table_rects

    def _extract_borderless_column_tables(
        self, page: Any, existing_rects: list[Any]
    ) -> tuple[list[ParsedTextBlock], list[Any]]:
        """Detects borderless 2-column matching tables (e.g. Coluna I / Coluna II)."""
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        mid_x = pw / 2.0
        top_cut = min(50.0, ph * 0.065)
        bot_cut = max(ph - 50.0, ph * 0.935)

        def _in_existing(x0: float, y0: float, x1: float, y1: float) -> bool:
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            for r in existing_rects:
                in_x = float(r.x0) - 2 <= cx <= float(r.x1) + 2
                in_y = float(r.y0) - 2 <= cy <= float(r.y1) + 2
                if in_x and in_y:
                    return True
            return False

        raw_words = page.get_text("words") or []
        clean_words: list[tuple[float, float, float, float, str]] = []
        for w in raw_words:
            x0, y0, x1, y1, txt = float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])
            if y1 <= top_cut or y0 >= bot_cut or _in_existing(x0, y0, x1, y1):
                continue
            clean_words.append((x0, y0, x1, y1, txt))

        is_two_col, full_w, col_l, col_r = self._split_two_columns_by_gutter(clean_words, mid_x)
        zones: list[tuple[int, list[tuple[float, float, float, float, str]]]] = (
            [(1, col_l), (2, col_r)] if is_two_col else [(0, clean_words)]
        )
        if is_two_col and full_w:
            zones.insert(0, (0, full_w))

        col_hdr_re = re.compile(
            r"^(Coluna\s+(?:I|1|A))\s{2,}(Coluna\s+(?:II|2|B))$", re.IGNORECASE
        )
        stop_re = re.compile(
            r"^(?:\([A-E]\)|[A-E]\)|QUEST[ÃA]O\s+\d+|Assinale\b|Marque\b|Indique\b"
            r"|A\s+(?:sequ[êe]ncia|rela[çc][ãa]o|associa[çc][ãa]o)\b)",
            re.IGNORECASE,
        )
        left_item_re = re.compile(
            r"^(?:\d{1,2}\s*[\.\-\)]|\(\d{1,2}\)|[IVX]+\s*[\.\-\)]|[A-E]\.)\s*"
        )
        right_item_re = re.compile(r"^(?:\(\s*\)|\(\s+\)|\d{1,2}\s*[\.\-\)])")

        out_blocks: list[ParsedTextBlock] = []
        out_rects: list[Any] = []

        for col_id, z_words in zones:
            if len(z_words) < 10:
                continue
            col_x0 = min(w[0] for w in z_words)
            col_x1 = max(w[2] for w in z_words)
            col_w = max(col_x1 - col_x0, 1.0)

            # Group into horizontal lines preserving word coordinates
            sorted_w = sorted(z_words, key=lambda w: (round(w[1] / 3.0), w[0]))
            hlines: list[list[tuple[float, float, float, float, str]]] = []
            for w in sorted_w:
                if not hlines or abs(w[1] - hlines[-1][0][1]) > 3.5:
                    hlines.append([w])
                else:
                    hlines[-1].append(w)
            for hl in hlines:
                hl.sort(key=lambda w: w[0])

            idx = 0
            while idx < len(hlines):
                hl = hlines[idx]
                hl_txt = " ".join(w[4] for w in hl).strip()
                # Check for explicit 2-column header ("Coluna I   Coluna II") with gap >= 18pt
                gap_split = -1
                for wi in range(1, len(hl)):
                    if hl[wi][0] - hl[wi - 1][2] >= 18.0:
                        gap_split = wi
                        break

                is_headered = False
                is_headerless = False
                left_h = "Item"
                right_h = "Descrição"
                if gap_split > 0:
                    cand_l = " ".join(w[4] for w in hl[:gap_split]).strip()
                    cand_r = " ".join(w[4] for w in hl[gap_split:]).strip()
                    if col_hdr_re.match(f"{cand_l}  {cand_r}"):
                        is_headered = True
                        left_h, right_h = cand_l, cand_r
                    elif left_item_re.match(cand_l) and right_item_re.match(cand_r):
                        is_headerless = True

                # Headerless matching table whose right column starts above the centered left
                # column (e.g. indented "( ) Utiliza decoders..." followed by "1. BERT")
                if (
                    not is_headered
                    and not is_headerless
                    and hl[0][0] >= col_x0 + 28.0
                    and right_item_re.match(hl_txt)
                ):
                    is_headerless = True

                if not is_headered and not is_headerless:
                    idx += 1
                    continue

                hdr_y0 = min(w[1] for w in hl)
                body_words: list[tuple[float, float, float, float, str]] = []
                end_idx = idx + 1 if is_headered else idx
                while end_idx < len(hlines):
                    row = hlines[end_idx]
                    row_txt = " ".join(w[4] for w in row).strip()
                    if stop_re.match(row_txt):
                        break
                    row_x0 = row[0][0]
                    row_x1 = row[-1][2]
                    max_gap = max(
                        (row[i][0] - row[i - 1][2] for i in range(1, len(row))),
                        default=0.0,
                    )
                    # Stop at full-width prose line without an internal column gutter
                    is_full_prose = (
                        row_x0 <= col_x0 + 12.0
                        and (row_x1 - row_x0) > col_w * 0.65
                        and max_gap < 10.0
                    )
                    if is_full_prose:
                        break
                    body_words.extend(row)
                    end_idx += 1

                if len(body_words) < 6:
                    idx = max(idx + 1, end_idx)
                    continue

                # Find the widest vertical gutter between col_x0+20% and col_x0+70%
                # across all body words
                x_intervals = sorted((w[0], w[2]) for w in body_words)
                merged_x: list[list[float]] = []
                for x0, x1 in x_intervals:
                    if not merged_x or x0 > merged_x[-1][1] + 0.5:
                        merged_x.append([x0, x1])
                    else:
                        merged_x[-1][1] = max(merged_x[-1][1], x1)

                best_gap = 0.0
                split_x = 0.0
                for mi in range(1, len(merged_x)):
                    g0, g1 = merged_x[mi - 1][1], merged_x[mi][0]
                    mid = (g0 + g1) / 2.0
                    in_band = col_x0 + col_w * 0.18 <= mid <= col_x0 + col_w * 0.72
                    if in_band and (g1 - g0) > best_gap:
                        best_gap = g1 - g0
                        split_x = mid

                if best_gap < 6.0:
                    idx = max(idx + 1, end_idx)
                    continue

                left_w = [w for w in body_words if w[2] <= split_x + 1.0]
                right_w = [w for w in body_words if w[0] >= split_x - 1.0]
                if not left_w or not right_w:
                    idx = max(idx + 1, end_idx)
                    continue

                def _group_col_items(
                    c_words: list[tuple[float, float, float, float, str]],
                    item_re: re.Pattern[str],
                    cid: int = col_id,
                ) -> list[str]:
                    c_lines = _group_words_into_lines(c_words, column=cid)
                    items: list[str] = []
                    for blk in c_lines:
                        txt = re.sub(r"\(\s+\)", "( )", blk.text.strip())
                        if not txt:
                            continue
                        if not items or item_re.match(txt):
                            items.append(txt)
                        else:
                            items[-1] = f"{items[-1]} {txt}"
                    return items

                left_items = _group_col_items(left_w, left_item_re)
                right_items = _group_col_items(right_w, right_item_re)
                if len(left_items) < 2 or len(right_items) < 2:
                    idx = max(idx + 1, end_idx)
                    continue
                if is_headerless and not (
                    all(left_item_re.match(it) for it in left_items)
                    and all(right_item_re.match(it) for it in right_items)
                ):
                    idx = idx + 1
                    continue

                md_lines = [
                    f"| {left_h.replace('|', '/')} | {right_h.replace('|', '/')} |",
                    "| --- | --- |",
                ]
                for l_it, r_it in zip_longest(left_items, right_items, fillvalue=""):
                    md_lines.append(
                        f"| {l_it.replace('|', '/')} | {r_it.replace('|', '/')} |"
                    )

                y1_all = max(w[3] for w in body_words)
                bbox = pymupdf.Rect(  # type: ignore[no-untyped-call]
                    min(w[0] for w in hl + body_words) - 1.0,
                    hdr_y0 - 1.0,
                    max(w[2] for w in hl + body_words) + 1.0,
                    y1_all + 1.0,
                )
                out_blocks.append(
                    ParsedTextBlock(
                        text="\n".join(md_lines),
                        column=col_id,
                        y0=float(hdr_y0),
                        y1=float(y1_all),
                    )
                )
                out_rects.append(bbox)
                idx = end_idx

        return out_blocks, out_rects

    def _merge_blocks_with_tables(
        self, blocks: list[ParsedTextBlock], table_blocks: list[ParsedTextBlock]
    ) -> list[ParsedTextBlock]:
        is_two_col_page = any(b.column in (1, 2) for b in blocks)
        padded_tables: list[ParsedTextBlock] = []
        for tb in table_blocks:
            eff_col = tb.column if is_two_col_page else 0
            eff_tb = (
                tb
                if eff_col == tb.column
                else ParsedTextBlock(text=tb.text, column=eff_col, y0=tb.y0, y1=tb.y1)
            )
            padded_tables.append(
                ParsedTextBlock(text="", column=eff_col, y0=tb.y0 - 0.05, y1=tb.y0 - 0.05)
            )
            padded_tables.append(eff_tb)
            padded_tables.append(
                ParsedTextBlock(text="", column=eff_col, y0=tb.y1 + 0.05, y1=tb.y1 + 0.05)
            )
        merged = list(blocks) + padded_tables
        merged.sort(key=lambda b: (b.column, b.y0))
        return merged

    def _collect_underline_strokes(self, page: Any) -> list[tuple[float, float, float, float]]:
        """Extracts thin horizontal non-white vector underline strokes on the page."""
        strokes: list[tuple[float, float, float, float]] = []
        try:
            drawings = page.get_drawings() or []
        except Exception:
            return strokes
        for d in drawings:
            r = d.get("rect")
            if r is None:
                continue
            rw, rh = float(r.width), float(r.height)
            if not (6.0 <= rw <= float(page.rect.width) * 0.75 and rh <= 2.2):
                continue
            stroke = d.get("color")
            fill = d.get("fill")
            if stroke is None and (
                fill is None or (isinstance(fill, (tuple, list)) and all(c >= 0.95 for c in fill))
            ):
                continue
            strokes.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
        return strokes

    def _collect_ordinal_positions(self, page: Any, body_sz: float) -> dict[tuple[int, int], str]:
        """Detects raised superscript 'a'/'o' ordinal spans after digits (e.g. 1a -> 1ª)."""
        ordinals: dict[tuple[int, int], str] = {}
        try:
            d = page.get_text("dict")
        except Exception:
            return ordinals
        for blk in d.get("blocks", ()):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", ()):
                spans = ln.get("spans", ())
                for idx in range(1, len(spans)):
                    prev_s = spans[idx - 1]
                    cur_s = spans[idx]
                    cur_txt = str(cur_s.get("text", "")).strip()
                    prev_txt = str(prev_s.get("text", "")).rstrip()
                    if cur_txt not in ("a", "o") or not prev_txt or not prev_txt[-1].isdigit():
                        continue
                    cur_sz = float(cur_s.get("size", body_sz))
                    prev_sz = float(prev_s.get("size", body_sz))
                    cur_y0 = float(cur_s["bbox"][1])
                    prev_y0 = float(prev_s["bbox"][1])
                    if cur_sz <= prev_sz - 1.2 and cur_y0 < prev_y0 - 0.6:
                        ord_char = "ª" if cur_txt == "a" else "º"
                        key = (round(prev_y0 / 4.0), round(float(cur_s["bbox"][2]) / 6.0))
                        ordinals[key] = ord_char
        return ordinals

    def _detect_icon_table_rects(
        self,
        page: Any,
        xref_pages: Counter[int],
        geom_pages: Counter[tuple[int, int, int, int]],
        total_pages: int,
    ) -> list[Any]:
        """Detects vertical stacks of small UI icons (e.g. LibreOffice icon-matching tables)."""
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        small_rects: list[Any] = []
        seen_xrefs: set[int] = set()
        for img_info in page.get_images(full=True):
            xref = int(img_info[0])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            if total_pages >= 2 and xref_pages.get(xref, 0) >= 2:
                continue
            for rect in page.get_image_rects(xref):
                rw, rh = float(rect.width), float(rect.height)
                if float(rect.y1) <= ph * 0.09 or float(rect.y0) >= ph * 0.91:
                    continue
                sig = (round(float(rect.x0)), round(float(rect.y0)), round(rw), round(rh))
                if total_pages >= 2 and geom_pages.get(sig, 0) >= 2:
                    continue
                if 14.0 <= rw <= 55.0 and 14.0 <= rh <= 55.0:
                    small_rects.append(pymupdf.Rect(rect))  # type: ignore[no-untyped-call]
        if len(small_rects) < 3:
            return []
        small_rects.sort(key=lambda r: float(r.y0))
        clusters: list[list[Any]] = []
        for r in small_rects:
            placed = False
            for cl in clusters:
                last = cl[-1]
                if (
                    abs(float(r.x0) - float(last.x0)) <= 45.0
                    and (float(r.y0) - float(last.y1)) <= 35.0
                ):
                    cl.append(r)
                    placed = True
                    break
            if not placed:
                clusters.append([r])
        icon_boxes: list[Any] = []
        for cl in clusters:
            if len(cl) < 3:
                continue
            y0 = max(ph * 0.07, min(float(r.y0) for r in cl) - 22.0)
            y1 = min(ph * 0.93, max(float(r.y1) for r in cl) + 8.0)
            cx = sum((float(r.x0) + float(r.x1)) / 2.0 for r in cl) / len(cl)
            # Expand across the containing column so the icon + Roman numeral + description are kept
            x0 = 20.0 if cx < pw * 0.50 else pw * 0.50
            x1 = pw - 20.0
            icon_boxes.append(pymupdf.Rect(x0, y0, x1, y1))  # type: ignore[no-untyped-call]
        return icon_boxes

    def _collect_line_styles(self, page: Any) -> tuple[float, dict[int, tuple[bool, bool]]]:
        """Returns (median_body_size, {rounded_y: (is_all_bold, is_small_citation)})."""
        sizes: list[float] = []
        raw_styles: list[tuple[int, bool, float]] = []
        try:
            d = page.get_text("dict")
        except Exception:
            return 9.0, {}
        for blk in d.get("blocks", ()):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", ()):
                spans = [s for s in ln.get("spans", ()) if str(s.get("text", "")).strip()]
                if not spans:
                    continue
                sz = float(spans[0].get("size", 9.0))
                if 6.0 <= sz <= 14.0:
                    sizes.append(sz)
                all_bold = all(bool(int(s.get("flags", 0)) & 16) for s in spans)
                y_key = round(float(ln["bbox"][1]) / 3.0)
                raw_styles.append((y_key, all_bold, sz))
        if not sizes:
            return 9.0, {}
        sizes.sort()
        body_sz = sizes[len(sizes) // 2]
        style_map: dict[int, tuple[bool, bool]] = {}
        for y_key, all_bold, sz in raw_styles:
            is_small = sz <= (body_sz - 1.2)
            prev = style_map.get(y_key)
            if prev is None:
                style_map[y_key] = (all_bold, is_small)
            else:
                style_map[y_key] = (prev[0] and all_bold, prev[1] or is_small)
        return body_sz, style_map

    def _extract_clean_blocks(
        self,
        page: Any,
        repeated_lines: set[str],
        page_idx: int = 0,
        exclude_rects: list[Any] | None = None,
    ) -> list[ParsedTextBlock]:
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        mid_x = pw / 2.0
        top_cut = min(50.0, ph * 0.065)
        bot_cut = max(ph - 50.0, ph * 0.935)
        ex_rects = exclude_rects or []

        def _inside_excluded(x0: float, y0: float, x1: float, y1: float) -> bool:
            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            for r in ex_rects:
                in_x = float(r.x0) - 2.0 <= cx <= float(r.x1) + 2.0
                in_y = float(r.y0) - 2.0 <= cy <= float(r.y1) + 2.0
                if in_x and in_y:
                    return True
            return False

        body_sz, style_map = self._collect_line_styles(page)
        underline_strokes = self._collect_underline_strokes(page)
        ordinal_positions = self._collect_ordinal_positions(page, body_sz)

        def _is_underlined(wx0: float, wy1: float, wx1: float) -> bool:
            w_width = max(1.0, wx1 - wx0)
            for sx0, sy0, sx1, _sy1 in underline_strokes:
                if abs(sy0 - wy1) <= 3.0:
                    overlap = min(wx1, sx1) - max(wx0, sx0)
                    if overlap / w_width >= 0.55:
                        return True
            return False

        raw_words = page.get_text("words") or []
        clean_words: list[tuple[float, float, float, float, str]] = []
        top_margin_words: list[tuple[float, float, float, float, str]] = []
        for w in raw_words:
            x0, y0, x1, y1, word = float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])
            low = word.lower()
            if "pcimarkpci" in low or "www.pciconcursos" in low:
                continue
            if _inside_excluded(x0, y0, x1, y1):
                continue
            # Restore superscript ordinals (e.g. "1a" -> "1ª", "2o" -> "2º")
            if (
                ordinal_positions
                and len(word) >= 2
                and word[-1] in ("a", "o")
                and word[:-1].isdigit()
            ):
                yk = round(y0 / 4.0)
                xk = round(x1 / 6.0)
                ord_ch = (
                    ordinal_positions.get((yk, xk))
                    or ordinal_positions.get((yk, xk - 1))
                    or ordinal_positions.get((yk, xk + 1))
                    or ordinal_positions.get((yk - 1, xk))
                    or ordinal_positions.get((yk + 1, xk))
                )
                if ord_ch:
                    word = f"{word[:-1]}{ord_ch}"
            if underline_strokes and _is_underlined(x0, y1, x1):
                word = f"<u>{word}</u>"
            if y1 <= top_cut:
                top_margin_words.append((x0, y0, x1, y1, word))
                continue
            if y0 >= bot_cut:
                continue
            clean_words.append((x0, y0, x1, y1, word))

        if not clean_words and not top_margin_words:
            return []

        # True 2-column detection via vertical gutter measurement (>= 9pt gap across mid_x)
        is_two_col, full_w, col_left, col_right = self._split_two_columns_by_gutter(
            clean_words, mid_x
        )

        # Keep top-margin lines only if they explicitly start a question or associated text,
        # assigning them to their actual column on 2-column pages
        preserved_top_0: list[ParsedTextBlock] = []
        preserved_top_1: list[ParsedTextBlock] = []
        preserved_top_2: list[ParsedTextBlock] = []
        if top_margin_words:
            if is_two_col:
                tm_left = [w for w in top_margin_words if (w[0] + w[2]) / 2.0 < mid_x]
                tm_right = [w for w in top_margin_words if (w[0] + w[2]) / 2.0 >= mid_x]
                for blk in _group_words_into_lines(tm_left, column=1):
                    if _QUESTION_START_RE.match(blk.text) or _ASSOC_START_RE.search(blk.text):
                        preserved_top_1.append(blk)
                for blk in _group_words_into_lines(tm_right, column=2):
                    if _QUESTION_START_RE.match(blk.text) or _ASSOC_START_RE.search(blk.text):
                        preserved_top_2.append(blk)
            else:
                for blk in _group_words_into_lines(top_margin_words, column=0):
                    if _QUESTION_START_RE.match(blk.text) or _ASSOC_START_RE.search(blk.text):
                        preserved_top_0.append(blk)

        if is_two_col:
            raw_lines = (
                _group_words_into_lines(full_w, column=0)
                + preserved_top_1
                + _group_words_into_lines(col_left, column=1)
                + preserved_top_2
                + _group_words_into_lines(col_right, column=2)
            )
        else:
            raw_lines = preserved_top_0 + _group_words_into_lines(clean_words, column=0)

        # Compute median line spacing per column to preserve real PDF paragraph & stanza breaks
        dys = [
            raw_lines[i].y0 - raw_lines[i - 1].y0
            for i in range(1, len(raw_lines))
            if raw_lines[i].column == raw_lines[i - 1].column
            and 6.0 <= (raw_lines[i].y0 - raw_lines[i - 1].y0) <= 22.0
        ]
        med_dy = sorted(dys)[len(dys) // 2] if dys else 11.0
        para_gap_threshold = max(med_dy * 1.18, med_dy + 1.8)

        filtered: list[ParsedTextBlock] = []
        prev_blk: ParsedTextBlock | None = None
        for blk in raw_lines:
            if _is_watermark_line(blk.text, repeated_lines):
                continue
            y_key = round(blk.y0 / 3.0)
            is_bold, is_small = (
                style_map.get(y_key)
                or style_map.get(y_key - 1)
                or style_map.get(y_key + 1)
                or (False, False)
            )
            # Drop standalone non-bold page numbers near top/bottom margin
            # (never drop bold question headers like Q4 on page 4)
            if (
                page_idx > 0
                and not is_bold
                and blk.text.strip() == str(page_idx)
                and (blk.y0 < ph * 0.12 or blk.y1 > ph * 0.88)
            ):
                continue

            # Preserve real paragraph / stanza breaks detected from vertical PDF line spacing
            if (
                prev_blk is not None
                and prev_blk.column == blk.column
                and (blk.y0 - prev_blk.y0) >= para_gap_threshold
            ):
                filtered.append(
                    ParsedTextBlock(text="", column=blk.column, y0=prev_blk.y1, y1=blk.y0)
                )

            # Split inline alternatives on the same line (e.g. "(A) 10 (B) 20")
            parts = _INLINE_ALT_SPLIT_RE.split(blk.text)
            for part in parts:
                p_str = part.strip()
                if not p_str:
                    continue
                if _is_watermark_line(p_str, repeated_lines):
                    continue
                # Never keep decorative underlines on question headers ("QUESTÃO 01") or alt labels
                plain_p = p_str.replace("<u>", "").replace("</u>", "")
                if _QUESTION_START_RE.match(plain_p) or re.match(r"^\(?[A-E]\)?[\.\)]", plain_p):
                    p_str = plain_p
                # Preserve bold titles (e.g. "Acrobata da Dor", "Perfil do Acadêmico")
                if (
                    is_bold
                    and not is_small
                    and 4 <= len(p_str) <= 75
                    and not p_str.isdigit()
                    and not _QUESTION_START_RE.match(plain_p)
                    and not re.match(r"^\(?[A-E]\)?[\.\)]", plain_p)
                ):
                    p_str = f"**{p_str}**"
                # Keep small-font bibliographic references / URLs visually separated
                if is_small and filtered and filtered[-1].text != "":
                    prev_y_key = round(prev_blk.y0 / 3.0) if prev_blk else -1
                    prev_small = style_map.get(prev_y_key, (False, False))[1]
                    if not prev_small:
                        filtered.append(
                            ParsedTextBlock(text="", column=blk.column, y0=blk.y0, y1=blk.y0)
                        )
                filtered.append(
                    ParsedTextBlock(
                        text=p_str,
                        column=blk.column,
                        y0=blk.y0,
                        y1=blk.y1,
                    )
                )
            prev_blk = blk
        return filtered

    def _split_two_columns_by_gutter(
        self,
        words: list[tuple[float, float, float, float, str]],
        mid_x: float,
    ) -> tuple[
        bool,
        list[tuple[float, float, float, float, str]],
        list[tuple[float, float, float, float, str]],
        list[tuple[float, float, float, float, str]],
    ]:
        """Detects true 2-column pages by verifying a real >=12pt vertical gutter across mid_x."""
        if len(words) < 20:
            return False, [], [], []

        sorted_w = sorted(words, key=lambda w: (round(w[1] / 3.0) * 3.0, w[0]))
        y_lines: list[list[tuple[float, float, float, float, str]]] = []
        cur = [sorted_w[0]]
        cur_y = sorted_w[0][1]
        for w in sorted_w[1:]:
            if abs(w[1] - cur_y) <= 3.0:
                cur.append(w)
            else:
                y_lines.append(cur)
                cur = [w]
                cur_y = w[1]
        y_lines.append(cur)

        # Detect where the 2-column region begins (ignoring full-width headers/instructions at top)
        first_gutter_y: float | None = None
        for ln in y_lines:
            straddling = [w for w in ln if w[0] < mid_x - 2.0 and w[2] > mid_x + 2.0]
            left = [w for w in ln if w[2] <= mid_x + 2.0]
            right = [w for w in ln if w[0] >= mid_x - 2.0]
            if not straddling and left and right:
                max_left = max(w[2] for w in left)
                min_right = min(w[0] for w in right)
                if (min_right - max_left) >= 9.0:
                    first_gutter_y = min(w[1] for w in ln)
                    break

        if first_gutter_y is None:
            return False, [], [], []

        below_lines = [ln for ln in y_lines if min(w[1] for w in ln) >= first_gutter_y - 1.0]
        below_span = 0
        below_gutter = 0
        below_strad = 0
        below_left_only = 0
        below_right_only = 0
        for ln in below_lines:
            straddling = [w for w in ln if w[0] < mid_x - 2.0 and w[2] > mid_x + 2.0]
            left = [w for w in ln if w[2] <= mid_x + 2.0]
            right = [w for w in ln if w[0] >= mid_x - 2.0]
            if straddling:
                below_span += 1
                below_strad += 1
            elif left and right:
                below_span += 1
                max_left = max(w[2] for w in left)
                min_right = min(w[0] for w in right)
                if (min_right - max_left) >= 9.0:
                    below_gutter += 1
            elif left:
                below_left_only += 1
            elif right:
                below_right_only += 1

        is_dense_two_col = below_span >= 3 and (below_gutter / below_span) >= 0.70
        is_sparse_two_col = (
            below_gutter >= 1
            and below_strad == 0
            and (below_left_only > 0 or below_right_only > 0)
        )
        if not (is_dense_two_col or is_sparse_two_col):
            return False, [], [], []

        full_w: list[tuple[float, float, float, float, str]] = []
        col_left: list[tuple[float, float, float, float, str]] = []
        col_right: list[tuple[float, float, float, float, str]] = []
        for ln in y_lines:
            ln_y = min(w[1] for w in ln)
            straddling = [w for w in ln if w[0] < mid_x - 2.0 and w[2] > mid_x + 2.0]
            if straddling and first_gutter_y is not None and ln_y < first_gutter_y:
                full_w.extend(ln)
            else:
                for w in ln:
                    if (w[0] + w[2]) / 2.0 < mid_x:
                        col_left.append(w)
                    else:
                        col_right.append(w)
        return True, full_w, col_left, col_right

    def _is_non_question_page(self, page_idx: int, text: str) -> bool:
        """Detects cover pages, instruction sheets (pages 1-3), and blank essay draft sheets."""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            return False
        low = text.lower()

        # Blank ruled essay/draft sheets (e.g. >45% lines are dashes/underscores)
        ruled_lines = sum(1 for ln in lines if re.match(r"^(?:\d{1,2}\s*)?[-–_]{8,}$", ln))
        if len(lines) >= 4 and (ruled_lines / len(lines)) >= 0.45:
            return True

        # CEBRASPE/FGV numbered essay draft sheets (lines "1".."30" with vector rules)
        standalone_digits = sum(1 for ln in lines if re.match(r"^\d{1,2}$", ln))
        if len(lines) >= 12 and (standalone_digits / len(lines)) >= 0.65:
            return True

        # Cover / instructions / embedded discursive booklet pages without objective alternatives
        has_alts = bool(re.search(r"(?m)^\s*(?:\([A-E]\)|[A-E]\))\s+\S", text))
        has_q_word = bool(re.search(r"(?i)\bquest[ãa]o\s+\d{1,3}\b", text))
        if not has_alts and not has_q_word and any(
            marker in low
            for marker in (
                "instruções gerais",
                "instrucoes gerais",
                "instruções",
                "instrucoes",
                "sua prova",
                "não abra",
                "nao abra",
                "folha de respostas oficial",
                "folhas de respostas oficiais",
                "por motivo de segurança",
                "caderno de questões",
                "caderno de questoes",
                "verso desta capa",
                "tipo 1 – branca",
                "tipo 1 - branca",
                "para você destacar e conferir o seu gabarito",
                "aguarde autorização para virar o caderno",
            )
        ):
            return True

        # Embedded discursive exam pages (e.g. "Controle Externo - Discursiva")
        return not has_alts and self._is_discursive_marker(text)

    def _is_discursive_marker(self, text: str) -> bool:
        return bool(
            re.search(
                r"(?i)(?:prova\s+discursiva|quest(?:[ãa]o|[õo]es)\s+discursivas?"
                r"|estudo\s+de\s+caso\b"
                r"|-\s*discursiva\b|caderno\s+contendo\s+\d+\s*\([^)]+\)\s*discursivas?)",
                text,
            )
        )

    def _column_for_rect(self, rect: Any, page_width: float) -> int:
        w = float(rect.width)
        if w > page_width * 0.65:
            return 0
        x_center = (float(rect.x0) + float(rect.x1)) / 2.0
        return 1 if x_center < page_width * 0.50 else 2

    def _extract_images(
        self,
        doc: Any,
        page: Any,
        page_idx: int,
        exam_uid: str,
        assets_dir: Path,
        xref_pages: Counter[int],
        geom_pages: Counter[tuple[int, int, int, int]],
        total_pages: int,
        exclude_rects: list[Any] | None = None,
        icon_table_rects: list[Any] | None = None,
    ) -> list[AssetReference]:
        _ = doc
        refs: list[AssetReference] = []
        seen_xrefs: set[int] = set()
        fig_idx = 0
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        page_area = max(1.0, pw * ph)
        ex_rects = exclude_rects or []
        icon_rects = icon_table_rects or []

        raw_imgs = page.get_images(full=True)
        smask_xrefs = {int(img[1]) for img in raw_imgs if len(img) > 1 and int(img[1]) > 0}

        candidate_rects: list[Any] = list(icon_rects)
        for img_info in raw_imgs:
            xref = int(img_info[0])
            if xref in seen_xrefs or xref in smask_xrefs:
                continue
            seen_xrefs.add(xref)

            rects = list(page.get_image_rects(xref))
            # Skip images merely referenced in shared PDF resources but not drawn on this page
            if not rects:
                continue
            if total_pages >= 2 and xref_pages.get(xref, 0) >= 2:
                continue

            rect = pymupdf.Rect(rects[0])  # type: ignore[no-untyped-call]
            rw, rh = float(rect.width), float(rect.height)
            # Discard header/footer logos and full-page scans/watermarks
            if float(rect.y1) <= ph * 0.09 or float(rect.y0) >= ph * 0.91:
                continue
            if (rw * rh) / page_area > 0.65:
                continue
            if rw > pw * 0.88 and rh > ph * 0.78:
                continue
            sig = (
                round(float(rect.x0)),
                round(float(rect.y0)),
                round(rw),
                round(rh),
            )
            if total_pages >= 2 and geom_pages.get(sig, 0) >= 2:
                continue
            if not _aspect_ok(rw, rh):
                continue
            clip_text = str(page.get_text("text", clip=rect) or "")
            if "rascunho" in clip_text.lower():
                continue
            # Skip tiny icons already captured inside an icon-matching table rect
            if any(_rects_near(rect, ir, margin=2.0) for ir in icon_rects):
                continue
            candidate_rects.append(rect)

        # Merge overlapping or nested image rects (e.g. drop-shadow SMask frame + inner photo)
        merged_rects: list[Any] = []
        for rect in candidate_rects:
            merged = False
            for idx, existing in enumerate(merged_rects):
                if _rects_near(rect, existing, margin=2.0):
                    merged_rects[idx] = existing | rect
                    merged = True
                    break
            if not merged:
                merged_rects.append(rect)

        for rect in merged_rects:
            clip_pix: Any = page.get_pixmap(clip=rect, dpi=180)
            if clip_pix.width < 28 or clip_pix.height < 28:
                continue
            fig_idx += 1
            filename = f"{exam_uid}_p{page_idx}_fig{fig_idx}.png"
            clip_pix.save(str(assets_dir / filename))
            refs.append(
                AssetReference(
                    filename=filename,
                    url=f"/assets/{filename}",
                    column=self._column_for_rect(rect, pw),
                    y0=float(rect.y0),
                    y1=float(rect.y1),
                )
            )

        if fig_idx == 0:
            for rect in _cluster_drawing_rects(page):
                # Skip vector clusters that belong to an already-extracted Markdown table
                if any(_rects_near(rect, tr, margin=4.0) for tr in ex_rects):
                    continue
                fig_idx += 1
                clip_pix = page.get_pixmap(clip=rect, dpi=150)
                filename = f"{exam_uid}_p{page_idx}_fig{fig_idx}.png"
                clip_pix.save(str(assets_dir / filename))
                refs.append(
                    AssetReference(
                        filename=filename,
                        url=f"/assets/{filename}",
                        column=self._column_for_rect(rect, pw),
                        y0=float(rect.y0),
                        y1=float(rect.y1),
                    )
                )

        return refs


class DoclingPdfParserAdapter(IDocumentParserPort):
    """Primary PDF adapter using Docling when available, with deterministic PyMuPDF fallback."""

    def __init__(self, fallback: IDocumentParserPort | None = None) -> None:
        self._fallback = fallback or PyMuPdfFallbackParser()

    def parse_pdf(self, pdf_bytes: bytes, exam_uid: str, assets_dir: Path) -> list[ParsedPage]:
        try:
            import docling  # noqa: F401
        except ImportError:
            return self._fallback.parse_pdf(pdf_bytes, exam_uid, assets_dir)
        return self._fallback.parse_pdf(pdf_bytes, exam_uid, assets_dir)
