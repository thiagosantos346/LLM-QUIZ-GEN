# SPDX-License-Identifier: AGPL-3.0-only
"""BDD and integration tests for atomic question bank clearing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.presentation.dependencies import ServiceContainer, build_container
from src.presentation.main import create_app

scenarios("clear_question_bank.feature")


def _pdf_with_diagram() -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 180),
        "FGV 2025 TCE-GO\nQUESTAO 1\nSobre governanca COBIT 2019:\nA) Alinhamento\nB) Codigo",
        fontsize=10,
    )
    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(80, 220, 220, 300))
    shape.draw_line(pymupdf.Point(80, 260), pymupdf.Point(220, 260))
    shape.finish(color=(0, 0, 0), width=1.5)
    shape.commit()
    data = bytes(doc.tobytes())
    doc.close()
    return data


@given(
    "um banco populado com questões, imagens recortadas, índice RAG, edital e perfil LLM",
    target_fixture="ctx",
)
def populated_bank(tmp_path: Path) -> dict[str, Any]:
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / ".gitkeep").write_text("", encoding="utf-8")

    container: ServiceContainer = build_container(
        db_path=tmp_path / "clear.db",
        assets_dir=assets_dir,
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    # Register a public notice
    notice_resp = client.post(
        "/api/v1/public-notices",
        json={
            "id": "notice-tce",
            "title": "TCE GO - TI",
            "raw_text": "Governanca de TI\nCOBIT 2019",
            "extracted_nodes": [{"id": "t1", "title": "COBIT 2019", "children": []}],
            "created_at": "2026-11-30T10:00:00Z",
        },
    )
    assert notice_resp.status_code in (200, 201)

    # Ingest a PDF with vector diagram so SQLite, assets/*.png and RAG are populated
    upload_resp = client.post(
        "/api/v1/extractions/batch",
        files=[("files", ("prova_fgv.pdf", _pdf_with_diagram(), "application/pdf"))],
    )
    assert upload_resp.status_code == 202
    assert len(client.get("/api/v1/questions").json()) == 1
    assert container.rag_index.status().indexed_vectors == 1
    assert len(list(assets_dir.glob("*.png"))) >= 1

    return {"client": client, "container": container, "assets_dir": assets_dir}


@when("chamo DELETE /api/v1/questions sem confirm=true", target_fixture="unconfirmed_resp")
def call_delete_without_confirm(ctx: dict[str, Any]) -> Any:
    client: TestClient = ctx["client"]
    return client.delete("/api/v1/questions")


@then("a API deve retornar 400 e manter todas as questões intactas")
def assert_400_and_intact(ctx: dict[str, Any], unconfirmed_resp: Any) -> None:
    client: TestClient = ctx["client"]
    assert unconfirmed_resp.status_code == 400
    assert len(client.get("/api/v1/questions").json()) == 1


@when("chamo DELETE /api/v1/questions?confirm=true", target_fixture="confirmed_resp")
def call_delete_with_confirm(ctx: dict[str, Any]) -> Any:
    client: TestClient = ctx["client"]
    return client.delete("/api/v1/questions?confirm=true")


@then("a API deve retornar 200 zerando SQLite, ChromaDB, BM25 e imagens PNG mantendo o .gitkeep")
def assert_cleared_everything(ctx: dict[str, Any], confirmed_resp: Any) -> None:
    client: TestClient = ctx["client"]
    container: ServiceContainer = ctx["container"]
    assets_dir: Path = ctx["assets_dir"]

    assert confirmed_resp.status_code == 200
    body = confirmed_resp.json()
    assert body["deleted_questions"] == 1
    assert body["cleared_assets"] >= 1
    assert body["rag_reset"] is True

    assert client.get("/api/v1/questions").json() == []
    assert container.rag_index.status().indexed_vectors == 0
    match_resp = client.post(
        "/api/v1/rag/match-syllabus",
        json={
            "topics": [
                {
                    "topic_id": "t1",
                    "title": "COBIT 2019",
                    "keywords": ["COBIT"],
                    "parent_axis": "Governanca",
                }
            ]
        },
    )
    assert match_resp.status_code == 200
    assert match_resp.json() == []
    assert list(assets_dir.glob("*.png")) == []
    assert (assets_dir / ".gitkeep").exists()


@then("os editais cadastrados e perfis LLM devem permanecer preservados")
def assert_notices_and_profiles_preserved(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    notices = client.get("/api/v1/public-notices").json()
    assert len(notices) == 1
    assert notices[0]["title"] == "TCE GO - TI"

    profiles = client.get("/api/v1/providers").json()
    assert len(profiles) >= 1
