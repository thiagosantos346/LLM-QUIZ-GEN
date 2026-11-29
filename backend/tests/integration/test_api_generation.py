# SPDX-License-Identifier: AGPL-3.0-only
"""Integration tests for /api/v1/knowledge-sources and /api/v1/generations endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_knowledge_sources_generation_regenerate_and_approve_flow(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "gen_api.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    # Requires at least one knowledge source
    empty_gen = client.post(
        "/api/v1/generations",
        json={"board": "FGV", "topic": "COBIT 2019", "quantity": 1},
    )
    assert empty_gen.status_code == 422

    src_resp = client.post(
        "/api/v1/knowledge-sources",
        json={
            "title": "COBIT 2019 & Lei 14.133",
            "content": (
                "O COBIT 2019 orienta a governança de TI alinhada aos objetivos institucionais."
            ),
        },
    )
    assert src_resp.status_code == 201
    assert len(client.get("/api/v1/knowledge-sources").json()) == 1

    gen_resp = client.post(
        "/api/v1/generations",
        json={
            "board": "CEBRASPE",
            "topic": "COBIT 2019",
            "bloom_level": "analisar",
            "quantity": 1,
        },
    )
    assert gen_resp.status_code == 201
    draft = gen_resp.json()[0]
    assert len(draft["alternatives"]) == 2
    assert draft["audit_report"]["blind_solver_passed"] is True

    regen_resp = client.post(f"/api/v1/generations/{draft['id']}/regenerate-distractors")
    assert regen_resp.status_code == 200
    assert regen_resp.json()["audit_report"]["approved"] is True

    approve_resp = client.post(f"/api/v1/generations/{draft['id']}/approve")
    assert approve_resp.status_code == 200
    promoted_uid = approve_resp.json()["uid"]
    assert client.get(f"/api/v1/questions/{promoted_uid}").status_code == 200
