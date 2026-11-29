# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for PdfRoleClassifierService, ExamAnswerKeyMatcherService and workspace SQLite."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.application.services.batch_ingestion_services import (
    ExamAnswerKeyMatcherService,
    PdfRoleClassifierService,
)
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_role_classifier_distinguishes_exam_key_and_material() -> None:
    clf = PdfRoleClassifierService()
    exam_text = "QUESTÃO 01\nAssinale a correta:\n(A) Opção A\n(B) Opção B\n(C) Opção C"
    key_text = "Gabarito Oficial Definitivo\n01 A\n02 B\n03 ANULADA\n04 C"
    law_text = "Lei Complementar nº 205, de 19 de maio de 2025. Dispõe sobre o controle interno."

    assert clf.classify("prova-fcc.pdf", exam_text) == "EXAM_BOOKLET"
    assert clf.classify("gab-fcc.pdf", key_text) == "ANSWER_KEY"
    assert clf.classify("lei-205.pdf", law_text) == "KNOWLEDGE_MATERIAL"


def test_matcher_prioritizes_definitive_over_preliminar() -> None:
    clf = PdfRoleClassifierService()
    matcher = ExamAnswerKeyMatcherService()
    exam = clf.extract_signature("prova_fgv_2025_tce_go_tipo1.pdf", "FGV 2025 TCE-GO Tipo 1")
    prelim = clf.extract_signature(
        "gabarito_preliminar_fgv_2025_tce_go_tipo1.pdf", "Gabarito Preliminar"
    )
    defin = clf.extract_signature(
        "gabarito_definitivo_fgv_2025_tce_go_tipo1.pdf", "Gabarito Definitivo Pós-Recurso"
    )
    other = clf.extract_signature("gabarito_fcc_2024_tipo2.pdf", "FCC 2024 Tipo 2")

    matched = matcher.match_batch([exam], [prelim, defin, other])
    assert matched[exam.filename][0].filename == defin.filename


def test_workspace_public_notices_and_attempts_sqlite_endpoints(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "ws.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    assert client.get("/api/v1/public-notices").json() == []
    assert client.get("/api/v1/attempts").json() == []

    notice = client.post(
        "/api/v1/public-notices",
        json={
            "id": "ed-1",
            "title": "TCE GO - TI",
            "raw_text": "Banco de Dados\nSQL; ACID.",
            "extracted_nodes": [{"id": "n1", "title": "Banco de Dados", "children": []}],
            "created_at": "2026-11-29T10:00:00Z",
        },
    )
    assert notice.status_code == 201
    assert len(client.get("/api/v1/public-notices").json()) == 1

    attempt = client.post(
        "/api/v1/attempts",
        json={
            "id": "att-1",
            "edital_id": "ed-1",
            "edital_title": "TCE GO - TI",
            "board": "FGV",
            "finished_at": "2026-11-29T11:00:00Z",
            "duration_seconds": 120,
            "question_results": [],
            "breakdown_by_topic": [],
            "distractor_errors": [],
        },
    )
    assert attempt.status_code == 201
    assert len(client.get("/api/v1/attempts", params={"edital_id": "ed-1"}).json()) == 1
