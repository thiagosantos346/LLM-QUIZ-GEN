# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for knowledge source ingestion, controlled generation, audit and RAG retrieval."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest_bdd import given, parsers, scenarios, then, when

from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("controlled_generation.feature")


@given(
    "uma API FastAPI com banco de questões e fontes teóricas vazio",
    target_fixture="client",
)
def fresh_client(tmp_path: Path) -> TestClient:
    container = build_container(
        db_path=tmp_path / "bdd_gen.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    return TestClient(create_app(container))


@when(parsers.parse('ingiro a fonte teórica "{title}" com texto "{content}"'))
def ingest_source(client: TestClient, title: str, content: str) -> None:
    resp = client.post(
        "/api/v1/knowledge-sources",
        json={"title": title, "content": content, "source_type": "text"},
    )
    assert resp.status_code == 201


@when(
    parsers.parse('gero {qty:d} questão no estilo "{board}" sobre "{topic}"'),
    target_fixture="draft",
)
def generate_draft(client: TestClient, qty: int, board: str, topic: str) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/generations",
        json={"board": board, "topic": topic, "bloom_level": "aplicar", "quantity": qty},
    )
    assert resp.status_code == 201
    drafts = list(resp.json())
    assert len(drafts) == qty
    assert drafts[0]["audit_report"]["approved"] is True
    return dict(drafts[0])


@when("aprovo o rascunho auditado para o banco principal", target_fixture="promoted")
def approve_draft(client: TestClient, draft: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(f"/api/v1/generations/{draft['id']}/approve")
    assert resp.status_code == 200
    return dict(resp.json())


@then(
    parsers.parse(
        'a questão promovida deve ser recuperada pelo endpoint RAG para o tópico "{topic}"'
    )
)
def retrieve_via_rag(client: TestClient, promoted: dict[str, Any], topic: str) -> None:
    resp = client.post(
        "/api/v1/rag/match-syllabus",
        json={"topics": [{"topic_id": "t-lgpd", "title": topic}]},
    )
    assert resp.status_code == 200
    uids = [item["question_uid"] for item in resp.json()]
    assert promoted["uid"] in uids
