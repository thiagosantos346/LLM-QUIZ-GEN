# SPDX-License-Identifier: AGPL-3.0-only
"""Phase 3 tests: Fernet at-rest encryption for API keys and /api/v1/questions pagination."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from src.domain import AlternativeMap, BoardMetadata, ExtractedQuestion, LatexText, LlmProfile
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
)
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_provider_api_key_is_encrypted_at_rest_and_transparently_decrypted(tmp_path: Path) -> None:
    db_path = tmp_path / "enc.db"
    repo = SqliteProviderRepository(db_path, seed_defaults=False)

    secret = "sk-live-super-secret-key-987654"
    repo.save(
        LlmProfile(
            id="prof-sec",
            name="OpenRouter Secret",
            kind="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key=secret,
            model_id="openai/gpt-4o-mini",
            is_active=True,
        )
    )

    # Raw SQLite row MUST NOT contain plaintext secret
    conn = sqlite3.connect(db_path)
    try:
        raw_stored = conn.execute(
            "SELECT api_key FROM llm_profiles WHERE id = 'prof-sec'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert raw_stored.startswith("enc:v1:")
    assert secret not in raw_stored

    # Repository transparently decrypts back to original secret
    active = repo.get_active()
    assert active is not None
    assert active.api_key == secret

    # Legacy plaintext row remains readable (backwards-compatible migration)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE llm_profiles SET api_key = ? WHERE id = 'prof-sec'",
            ("legacy-plain-key",),
        )
        conn.commit()
    finally:
        conn.close()
    active_legacy = repo.get_active()
    assert active_legacy is not None
    assert active_legacy.api_key == "legacy-plain-key"


def test_questions_endpoint_supports_limit_offset_and_total_count_header(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "pag.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    alts = AlternativeMap.from_mapping({"A": "Opt A", "B": "Opt B"})
    SqliteQuestionRepository(tmp_path / "pag.db").save_many(
        [
            ExtractedQuestion(
                uid=f"q-pag-{i}",
                exam_uid="ex-pag",
                original_number=i,
                metadata=BoardMetadata(board="FGV", year=2025, organ="TCE-GO", role="TI"),
                associated_text=None,
                statement=LatexText(
                    f"Questão de teste número {i} com enunciado suficientemente longo para hash."
                ),
                alternatives=alts,
                answer="A",
                status="valida",
            )
            for i in range(1, 6)
        ]
    )

    client = TestClient(create_app(container))

    # Full list without limit remains backwards-compatible and sets X-Total-Count
    all_resp = client.get("/api/v1/questions")
    assert all_resp.status_code == 200
    assert all_resp.headers["X-Total-Count"] == "5"
    assert len(all_resp.json()) == 5

    # Paginated slice returns exact window while preserving X-Total-Count
    page_resp = client.get("/api/v1/questions?limit=2&offset=1")
    assert page_resp.status_code == 200
    assert page_resp.headers["X-Total-Count"] == "5"
    page_items = page_resp.json()
    assert len(page_items) == 2
    assert page_items[0]["uid"] == all_resp.json()[1]["uid"]
    assert page_items[1]["uid"] == all_resp.json()[2]["uid"]
