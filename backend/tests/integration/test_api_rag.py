# SPDX-License-Identifier: AGPL-3.0-only
"""Integration tests for /api/v1/rag/* endpoints and weak-spot pyramid recommendations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from src.domain import SyllabusTopicQuery
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _sample_pdf() -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 350),
        (
            "QUESTÃO 1\n"
            "Em DevSecOps e OWASP Top 10:2025, como o privacy by design da LGPD reduz riscos?\n"
            "A) Aumenta exposição\n"
            "B) Minimiza dados coletados e fortalece controle de acesso\n\n"
            "QUESTÃO 2\n"
            "Qual comando Git cria uma nova branch?\n"
            "A) git init\n"
            "B) git checkout -b feature\n"
        ),
        fontsize=10,
    )
    data = bytes(doc.tobytes())
    doc.close()
    return data


def test_rag_status_reindex_and_match_filters(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "rag_api.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    initial = client.get("/api/v1/rag/status").json()
    assert initial["total_questions"] == 0

    client.post(
        "/api/v1/extractions/pdf",
        files={"exam_pdf": ("sec.pdf", _sample_pdf(), "application/pdf")},
        data={"board": "CEBRASPE", "year": "2025", "answer_key_text": "1 B\n2 B"},
    )

    status = client.get("/api/v1/rag/status").json()
    assert status["total_questions"] == 2
    assert status["indexed_vectors"] == 2
    assert status["pending_count"] == 0

    reindexed = client.post("/api/v1/rag/reindex").json()
    assert reindexed["indexed_vectors"] == 2

    # Filter apenas_piramide=True
    pyramid_only = client.post(
        "/api/v1/rag/match-syllabus",
        json={
            "apenas_piramide": True,
            "board": "CEBRASPE",
            "topics": [
                {"topic_id": "t-owasp", "title": "OWASP Top 10:2025 e DevSecOps"},
                {"topic_id": "t-lgpd", "title": "LGPD privacy by design"},
            ],
        },
    ).json()
    assert len(pyramid_only) == 1
    assert pyramid_only[0]["is_pyramid_question"] is True

    # Weak-spot recommendation
    recs = container.rag_recommend.execute(
        [SyllabusTopicQuery("t-git", "Controle de versão com Git")]
    )
    assert recs[0].question_uid.endswith("-q2")
