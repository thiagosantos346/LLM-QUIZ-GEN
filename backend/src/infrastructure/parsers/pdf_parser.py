# SPDX-License-Identifier: AGPL-3.0-only
"""PDF parser adapters (PyMuPDF deterministic two-column + image cropper, and optional Docling)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf

from src.domain import AssetReference, IDocumentParserPort, ParsedPage


class PyMuPdfFallbackParser(IDocumentParserPort):
    """Deterministic PDF parser supporting two-column linearization and image extraction."""

    def parse_pdf(self, pdf_bytes: bytes, exam_uid: str, assets_dir: Path) -> list[ParsedPage]:
        assets_dir.mkdir(parents=True, exist_ok=True)
        doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
        pages: list[ParsedPage] = []
        try:
            for page_idx, page in enumerate(doc, start=1):
                text = self._extract_two_column_aware_text(page)
                assets = self._extract_images(doc, page, page_idx, exam_uid, assets_dir)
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

        # Full-width header/shared blocks (crossing midpoint significantly) stay before columns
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
    ) -> list[AssetReference]:
        refs: list[AssetReference] = []
        seen_xrefs: set[int] = set()
        for idx, img_info in enumerate(page.get_images(full=True), start=1):
            xref = int(img_info[0])
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            pix: Any = pymupdf.Pixmap(doc, xref)  # type: ignore[no-untyped-call]
            try:
                if pix.n - pix.alpha >= 4:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)  # type: ignore[no-untyped-call]
                filename = f"{exam_uid}_p{page_idx}_fig{idx}.png"
                out_path = assets_dir / filename
                pix.save(str(out_path))
                refs.append(AssetReference(filename=filename, url=f"/assets/{filename}"))
            finally:
                pix = None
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
        # Fallback ensures deterministic image cropping and column layout in MVP
        return self._fallback.parse_pdf(pdf_bytes, exam_uid, assets_dir)
