# SPDX-License-Identifier: AGPL-3.0-only
"""Integration tests for Phase 4: Dual-mode generation & PENDING_REVIEW human curation workflow."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_dual_generation_edital_topic_and_custom_prompt_with_review_lifecycle(
    tmp_path: Path,
) -> None:
    container = build_container(
        db_path=tmp_path / "dual_gen.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    # Seed a public notice
    n_resp = client.post(
        "/api/v1/public-notices",
        json={
            "id": "edital-tce-go",
            "title": "TCE-GO TI 2027",
            "raw_text": "1. Arquitetura Limpa e Princípios SOLID em sistemas críticos.",
            "extracted_nodes": [
                {
                    "id": "topic-solid",
                    "title": "Arquitetura Limpa e SOLID",
                    "children": [],
                }
            ],
            "created_at": "2026-12-01T10:00:00Z",
        },
    )
    assert n_resp.status_code == 201

    # 1. Mode EDITAL_TOPIC -> starts as PENDING_REVIEW
    gen_edital = client.post(
        "/api/v1/questions/generate",
        json={
            "mode": "EDITAL_TOPIC",
            "public_notice_id": "edital-tce-go",
            "topic_id": "topic-solid",
            "banca": "FCC",
            "count": 1,
        },
    )
    assert gen_edital.status_code == 201
    edital_items = gen_edital.json()
    assert len(edital_items) == 1
    q_edital = edital_items[0]["question"]
    assert q_edital["review_status"] == "PENDING_REVIEW"
    assert q_edital["edital_topic_id"] == "topic-solid"
    assert edital_items[0]["audit_report"] is not None
    assert len(edital_items[0]["distractor_diagnostics"]) >= 1

    # 2. Mode CUSTOM_PROMPT -> starts as PENDING_REVIEW
    gen_custom = client.post(
        "/api/v1/questions/generate",
        json={
            "mode": "CUSTOM_PROMPT",
            "prompt": "Crie uma questão prática sobre transações ACID e isolamento Serializable.",
            "banca": "FGV",
            "count": 1,
        },
    )
    assert gen_custom.status_code == 201
    custom_items = gen_custom.json()
    assert len(custom_items) == 1
    q_custom = custom_items[0]["question"]
    assert q_custom["review_status"] == "PENDING_REVIEW"
    assert q_custom["board"] == "FGV"

    # Neither PENDING_REVIEW question leaks into the approved bank yet
    assert client.get("/api/v1/questions").json() == []
    pending_list = client.get("/api/v1/questions/pending-review").json()
    assert len(pending_list) == 2

    # 3. Inline EDIT + APPROVE on first question
    edit_resp = client.patch(
        f"/api/v1/questions/{q_edital['uid']}/review",
        json={
            "action": "EDIT",
            "statement": "Enunciado revisado sobre Inversão de Dependência (SOLID).",
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["review_status"] == "PENDING_REVIEW"
    assert "revisado" in edit_resp.json()["statement"]

    approve_resp = client.patch(
        f"/api/v1/questions/{q_edital['uid']}/review",
        json={"action": "APPROVE"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["review_status"] == "APPROVED"

    # 4. DISCARD second question
    discard_resp = client.patch(
        f"/api/v1/questions/{q_custom['uid']}/review",
        json={"action": "DISCARD"},
    )
    assert discard_resp.status_code == 200
    assert discard_resp.json()["review_status"] == "DISCARDED"

    # Final state: 1 approved in bank, 0 pending
    approved_bank = client.get("/api/v1/questions").json()
    assert len(approved_bank) == 1
    assert approved_bank[0]["uid"] == q_edital["uid"]
    assert client.get("/api/v1/questions/pending-review").json() == []
