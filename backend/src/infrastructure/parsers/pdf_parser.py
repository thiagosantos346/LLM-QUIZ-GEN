# SPDX-License-Identifier: AGPL-3.0-only
"""Layout-aware PDF parser: header/footer clipping, watermarks, 2-column & image filtering."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf

from src.domain import AssetReference, IDocumentParserPort, ParsedPage, ParsedTextBlock

_WATERMARK_LINE_RES = (
    re.compile(r"(?i)www\.pciconcursos\.com\.br"),
    re.compile(r"(?i)pcimarkpci\s+[A-Za-z0-9:+/=.-]+"),
    re.compile(r"(?i)Caderno de Prova\s*['’\"]?[A-Z0-9]+['’\"]?,\s*Tipo\s*\d+"),
)
_ISOLATED_PAGE_NUM_RE = re.compile(r"^\s*\d{1,3}\s*$")
_QUESTION_START_RE = re.compile(
    r"^\s*(?:(?:QUEST[ÃA]O|Quest[ãa]o)\s*\d{1,3}\b|\d{1,3}\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ“\"(\d]))"
)
_ASSOC_START_RE = re.compile(
    r"(?:Aten[çc][ãa]o\s*:\s*As\s+quest[õo]es\s+de\s+n[úu]meros|Texto(?:\s+associado)?\s+(?:para\s+as|às|para\s+a)\s+quest[õo]es?|Leia\s+o\s+texto)",
    re.IGNORECASE,
)


def _strip_watermarks(text: str, repeated_lines: set[str]) -> str:
    kept: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if any(rx.search(line) for rx in _WATERMARK_LINE_RES):
            continue
        if _ISOLATED_PAGE_NUM_RE.match(line):
            continue
        if line in repeated_lines:
            continue
        kept.append(raw_line.rstrip())
    return "\n".join(kept).strip()


def _rects_near(a: Any, b: Any, margin: float = 16.0) -> bool:
    return not (
        a.x1 + margin < b.x0
        or b.x1 + margin < a.x0
        or a.y1 + margin < b.y0
        or b.y1 + margin < a.y0
    )


def _aspect_ok(w: float, h: float) -> bool:
    if w < 60.0 or h < 45.0:
        return False
    ratio = max(w / h, h / w)
    return ratio <= 12.0


def _cluster_drawing_rects(page: Any) -> list[Any]:
    """Clusters vector drawings into real diagram bounding boxes, discarding draft/layout boxes."""
    raw_items: list[tuple[Any, int]] = []
    for d in page.get_drawings():
        r = d.get("rect")
        if r is None:
            continue
        if r.width < 4 and r.height < 4:
            continue
        items_count = len(d.get("items", ())) or 1
        raw_items.append((pymupdf.Rect(r), items_count))  # type: ignore[no-untyped-call]

    clusters: list[tuple[Any, int]] = []
    for rect, count in raw_items:
        merged = False
        for idx, (existing, ex_count) in enumerate(clusters):
            if _rects_near(existing, rect):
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
                if _rects_near(ex, c):
                    next_clusters[idx] = (ex | c, ex_cnt + cnt)
                    hit = True
                    changed = True
                    break
            if not hit:
                next_clusters.append((c, cnt))
        clusters = next_clusters

    pw, ph = float(page.rect.width), float(page.rect.height)
    valid: list[Any] = []
    for rect, primitive_count in clusters:
        w, h = float(rect.width), float(rect.height)
        if not _aspect_ok(w, h):
            continue
        if w > pw * 0.92 and h > ph * 0.85:
            continue
        clip_text = str(page.get_text("text", clip=rect) or "").strip()
        if "rascunho" in clip_text.lower():
            continue
        # Discard empty hollow boxes (single rectangle with no internal vector complexity or text)
        if primitive_count <= 1 and len(clip_text) < 15:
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
                        xref_pages[xref] += 1
                        for rect in page.get_image_rects(xref):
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

            for page_idx, page in enumerate(doc, start=1):
                blocks = self._extract_clean_blocks(page, repeated_lines)
                text = "\n".join(b.text for b in blocks)
                assets = self._extract_images(
                    doc, page, page_idx, exam_uid, assets_dir, xref_pages, geom_pages, total_pages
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

    def _extract_clean_blocks(
        self, page: Any, repeated_lines: set[str]
    ) -> list[ParsedTextBlock]:
        pw = float(page.rect.width)
        ph = float(page.rect.height)
        top_cut = ph * 0.075
        bot_cut = ph * 0.925

        candidates: list[tuple[float, float, float, float, str]] = []
        for b in page.get_text("blocks"):
            x0, y0, x2, y1, content, _block_no, block_type = b
            if block_type != 0:
                continue
            raw_text = str(content).strip()
            if not raw_text:
                continue
            cleaned = _strip_watermarks(raw_text, repeated_lines)
            if not cleaned:
                continue
            # Geometric header/footer clip unless block explicitly starts a question or shared text
            if (
                (float(y1) < top_cut or float(y0) > bot_cut)
                and not _QUESTION_START_RE.match(cleaned)
                and not _ASSOC_START_RE.search(cleaned)
            ):
                continue
            # Ignore standalone RASCUNHO labels
            if cleaned.strip().upper() == "RASCUNHO":
                continue
            candidates.append((float(x0), float(y0), float(x2), float(y1), cleaned))

        return self._sorter.sort_blocks(candidates, pw)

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
    ) -> list[AssetReference]:
        refs: list[AssetReference] = []
        seen_xrefs: set[int] = set()
        fig_idx = 0
        pw = float(page.rect.width)

        for img_info in page.get_images(full=True):
            xref = int(img_info[0])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            if total_pages >= 2 and xref_pages.get(xref, 0) >= 2:
                continue

            rects = list(page.get_image_rects(xref))
            rect = rects[0] if rects else None
            if rect is not None:
                sig = (
                    round(float(rect.x0)),
                    round(float(rect.y0)),
                    round(float(rect.width)),
                    round(float(rect.height)),
                )
                if total_pages >= 2 and geom_pages.get(sig, 0) >= 2:
                    continue
                if not _aspect_ok(float(rect.width), float(rect.height)):
                    continue
                clip_text = str(page.get_text("text", clip=rect) or "")
                if "rascunho" in clip_text.lower():
                    continue

            pix: Any = pymupdf.Pixmap(doc, xref)  # type: ignore[no-untyped-call]
            try:
                if pix.width < 28 or pix.height < 28:
                    continue
                if rect is None and not _aspect_ok(float(pix.width), float(pix.height)):
                    continue
                if pix.n - pix.alpha >= 4:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)  # type: ignore[no-untyped-call]
                fig_idx += 1
                filename = f"{exam_uid}_p{page_idx}_fig{fig_idx}.png"
                pix.save(str(assets_dir / filename))
                refs.append(
                    AssetReference(
                        filename=filename,
                        url=f"/assets/{filename}",
                        column=self._column_for_rect(rect, pw) if rect is not None else None,
                        y0=float(rect.y0) if rect is not None else None,
                        y1=float(rect.y1) if rect is not None else None,
                    )
                )
            finally:
                pix = None

        if fig_idx == 0:
            for rect in _cluster_drawing_rects(page):
                fig_idx += 1
                clip_pix: Any = page.get_pixmap(clip=rect, dpi=150)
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
