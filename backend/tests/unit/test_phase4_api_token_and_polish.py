# SPDX-License-Identifier: AGPL-3.0-only
"""Phase 4 tests: optional LLM_QUIZ_API_TOKEN middleware and modular PDF layout helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.infrastructure.parsers.pdf_layout_helpers import TwoColumnLayoutSorter, _is_watermark_line
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_optional_api_token_guard_protects_api_v1_when_env_set(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = build_container(
        db_path=tmp_path / "tok.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    # Unset -> open in local dev mode
    monkeypatch.delenv("LLM_QUIZ_API_TOKEN", raising=False)
    assert client.get("/api/v1/questions").status_code == 200

    # Set -> requires Bearer or X-API-Key on /api/v1/*, keeps /health open
    monkeypatch.setenv("LLM_QUIZ_API_TOKEN", "top-secret-token-123")
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/questions").status_code == 401
    assert (
        client.get("/api/v1/questions", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/questions",
            headers={"Authorization": "Bearer top-secret-token-123"},
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/questions",
            headers={"X-API-Key": "top-secret-token-123"},
        ).status_code
        == 200
    )


def test_pdf_layout_helpers_extracted_cleanly() -> None:
    assert _is_watermark_line("www.pciconcursos.com.br", set()) is True
    assert _is_watermark_line("Questão 01 - Direito Administrativo", set()) is False
    sorter = TwoColumnLayoutSorter()
    assert sorter is not None
