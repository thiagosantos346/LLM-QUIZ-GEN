# SPDX-License-Identifier: AGPL-3.0-only
"""Stress test validating 100 concurrent single-file PDF uploads into the Vault."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _make_minimal_pdf(label: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), f"FCC TCE-GO 2024 - {label}\n1. Questao exemplo", fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def test_backend_handles_100_concurrent_individual_pdf_uploads_without_lock_or_reset(
    tmp_path: Path,
) -> None:
    container = build_container(
        db_path=tmp_path / "stress_vault.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    app = create_app(container)

    # Pre-generate 2 template PDFs (exam & answer key) to keep test fast while uploading 100 files
    exam_bytes = _make_minimal_pdf("Caderno de Prova")
    key_bytes = _make_minimal_pdf("Gabarito Definitivo 01 - A")

    def upload_one(idx: int) -> tuple[int, str]:
        is_key = idx % 2 == 1
        fname = f"gabarito_{idx:03d}.pdf" if is_key else f"prova_{idx:03d}.pdf"
        payload = key_bytes if is_key else exam_bytes
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/documents/upload",
                files=[("files", (fname, payload, "application/pdf"))],
            )
            return resp.status_code, fname

    total_files = 100
    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(upload_one, range(total_files)))

    assert len(outcomes) == total_files
    assert all(code == 201 for code, _ in outcomes)

    with TestClient(app) as client:
        listing = client.get("/api/v1/documents").json()
        assert len(listing["all_documents"]) == total_files
        # Phase 1 guarantee: NO questions extracted prematurely
        assert client.get("/api/v1/questions").json() == []

    stored_files = list((tmp_path / "docs").glob("*.pdf"))
    assert len(stored_files) == total_files
