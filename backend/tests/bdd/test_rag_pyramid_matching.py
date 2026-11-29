# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for end-to-end PDF extraction -> auto RAG indexing -> syllabus matching."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("rag_pyramid_matching.feature")


def _build_ti_pdf() -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 420),
        (
            "QUESTÃO 1\n"
            "Em sistemas agentivos, como o Model Context Protocol (MCP) integra-se a "
            "bancos vetoriais e Retrieval-Augmented Generation (RAG)?\n"
            "A) Substitui o DNS\n"
            "B) Padroniza o acesso a ferramentas e recuperação de contexto RAG\n\n"
            "QUESTÃO 2\n"
            "No PostgreSQL, qual propriedade ACID garante persistência pós-commit?\n"
            "A) Atomicidade\n"
            "B) Durabilidade\n"
        ),
        fontsize=10,
    )
    data = bytes(doc.tobytes())
    doc.close()
    return data


@given("uma API FastAPI limpa com SQLite e índice RAG vazios", target_fixture="client")
def clean_api_client(tmp_path: Path) -> TestClient:
    container = build_container(
        db_path=tmp_path / "bdd_rag.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    return TestClient(create_app(container))


@when(
    'envio um PDF com uma questão sobre "Model Context Protocol (MCP) e RAG" '
    'e outra sobre "PostgreSQL e ACID"'
)
def upload_ti_pdf(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/extractions/pdf",
        files={"exam_pdf": ("ti.pdf", _build_ti_pdf(), "application/pdf")},
        data={"board": "FGV", "year": "2025", "answer_key_text": "1 B\n2 B"},
    )
    assert resp.status_code == 200
    assert resp.json()["question_count"] == 2


@when(
    'consulto o endpoint de mapeamento curricular para os tópicos do edital "TCE GO - TI"',
    target_fixture="match_response",
)
def query_tce_go_ti(client: TestClient) -> list[dict[str, Any]]:
    resp = client.post(
        "/api/v1/rag/match-syllabus",
        json={
            "topics": [
                {
                    "topic_id": "tce-mcp",
                    "title": "Protocolos entre agentes como Model Context Protocol (MCP)",
                    "parent_axis": "Sistemas Agentivos",
                },
                {
                    "topic_id": "tce-rag",
                    "title": "Recuperação aumentada por geração (RAG) e bancos vetoriais",
                    "parent_axis": "Sistemas Agentivos",
                },
                {
                    "topic_id": "tce-pg",
                    "title": "PostgreSQL e propriedades ACID",
                    "parent_axis": "Banco de Dados",
                },
            ]
        },
    )
    assert resp.status_code == 200
    return list(resp.json())


@then(
    "a questão de MCP e RAG deve aparecer com is_pyramid_question verdadeiro "
    "e 2 tópicos cobertos"
)
def verify_pyramid_match(match_response: list[dict[str, Any]]) -> None:
    assert len(match_response) >= 2
    top = match_response[0]
    assert top["question_uid"].endswith("-q1")
    assert top["is_pyramid_question"] is True
    assert len(top["matched_topics"]) == 2
