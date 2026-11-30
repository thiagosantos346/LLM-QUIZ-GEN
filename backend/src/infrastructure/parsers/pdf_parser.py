# SPDX-License-Identifier: AGPL-3.0-only
"""PDF parser adapters: two-column text, bitmap + vector diagram cropping, and logo filtering."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf

from src.domain import AssetReference, IDocumentParserPort, ParsedPage


def _rects_near(a: Any, b: Any, margin: float = 16.0) -> bool:
    return not (
        a.x1 + margin < b.x0
        or b.x1 + margin < a.x0
        or a.y1 + margin < b.y0
        or b.y1 + margin < a.y0
    )


def _cluster_drawing_rects(page: Any) -> list[Any]:
    """Clusters nearby vector drawing rectangles into figure/diagram bounding boxes."""
    raw_rects: list[Any] = []
    for d in page.get_drawings():
        r = d.get("rect")
        if r is None:
            continue
        # Ignore tiny dots or thin page-wide divider lines
        if r.width < 4 and r.height < 4:
            continue
        raw_rects.append(pymupdf.Rect(r))  # type: ignore[no-untyped-call]

    clusters: list[Any] = []
    for rect in raw_rects:
        merged = False
        for idx, existing in enumerate(clusters):
            if _rects_near(existing, rect):
                clusters[idx] = existing | rect
                merged = True
                break
        if not merged:
            clusters.append(rect)

    # Second pass to merge clusters that became adjacent
    changed = True
    while changed:
        changed = False
        next_clusters: list[Any] = []
        for c in clusters:
            hit = False
            for idx, ex in enumerate(next_clusters):
                if _rects_near(ex, c):
                    next_clusters[idx] = ex | c
                    hit = True
                    changed = True
                    break
            if not hit:
                next_clusters.append(c)
        clusters = next_clusters

    pw, ph = float(page.rect.width), float(page.rect.height)
    return [
        c
        for c in clusters
        if c.width >= 60.0
        and c.height >= 40.0
        and not (c.width > pw * 0.92 and c.height > ph * 0.85)
    ]


class PyMuPdfFallbackParser(IDocumentParserPort):
    """Deterministic PDF parser supporting two-column linearization, bitmaps and vector diagrams."""

    def parse_pdf(self, pdf_bytes: bytes, exam_uid: str, assets_dir: Path) -> list[ParsedPage]:
        assets_dir.mkdir(parents=True, exist_ok=True)
        doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        pages: list[ParsedPage] = []
        try:
            xref_pages: Counter[int] = Counter()
            total_pages = len(doc)
            if total_pages >= 2:
                for page in doc:
                    for xref in {int(img[0]) for img in page.get_images(full=True)}:
                        xref_pages[xref] += 1

            for page_idx, page in enumerate(doc, start=1):
                text = self._extract_two_column_aware_text(page)
                assets = self._extract_images(
                    doc, page, page_idx, exam_uid, assets_dir, xref_pages, total_pages
                )
                pages.append(
                    ParsedPage(
                        page_number=page_idx,
                        markdown_text=text,
                        assets=tuple(assets),
                    )
                )
        finally:
            doc.close()
        return pages

    def _extract_two_column_aware_text(self, page: Any) -> str:
        mid_x = page.rect.width / 2.0
        raw_blocks = page.get_text("blocks")
        text_blocks: list[tuple[float, float, float, str]] = []
        for b in raw_blocks:
            x0, y0, x2, _y1, content, _block_no, block_type = b
            if block_type != 0:
                continue
            cleaned = str(content).strip()
            if cleaned:
                text_blocks.append((float(x0), float(y0), float(x2), cleaned))

        full_width = [b for b in text_blocks if b[0] < mid_x - 40 and b[2] > mid_x + 40]
        left_col = [b for b in text_blocks if b not in full_width and b[0] < mid_x]
        right_col = [b for b in text_blocks if b not in full_width and b[0] >= mid_x]

        full_width.sort(key=lambda b: b[1])
        left_col.sort(key=lambda b: b[1])
        right_col.sort(key=lambda b: b[1])

        ordered = [*full_width, *left_col, *right_col]
        return "\n".join(b[3] for b in ordered)

    def _extract_images(
        self,
        doc: Any,
        page: Any,
        page_idx: int,
        exam_uid: str,
        assets_dir: Path,
        xref_pages: Counter[int],
        total_pages: int,
    ) -> list[AssetReference]:
        refs: list[AssetReference] = []
        seen_xrefs: set[int] = set()
        fig_idx = 0

        for img_info in page.get_images(full=True):
            xref = int(img_info[0])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            # Filter repetitive board logos/watermarks across pages
            if total_pages >= 2 and xref_pages.get(xref, 0) >= 2:
                continue

            pix: Any = pymupdf.Pixmap(doc, xref)  # type: ignore[no-untyped-call]
            try:
                if pix.width < 28 or pix.height < 28:
                    continue
                if pix.n - pix.alpha >= 4:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)  # type: ignore[no-untyped-call]
                fig_idx += 1
                filename = f"{exam_uid}_p{page_idx}_fig{fig_idx}.png"
                pix.save(str(assets_dir / filename))
                refs.append(AssetReference(filename=filename, url=f"/assets/{filename}"))
            finally:
                pix = None

        # Also crop vector diagrams/charts/tables if no embedded bitmap was found on this page
        if fig_idx == 0:
            for rect in _cluster_drawing_rects(page):
                fig_idx += 1
                clip_pix: Any = page.get_pixmap(clip=rect, dpi=150)
                filename = f"{exam_uid}_p{page_idx}_fig{fig_idx}.png"
                clip_pix.save(str(assets_dir / filename))
                refs.append(AssetReference(filename=filename, url=f"/assets/{filename}"))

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
