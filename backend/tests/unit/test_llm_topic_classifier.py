# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for LLM-based semantic question-to-notice classification."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.application.services.llm_topic_classifier import LlmQuestionTopicClassifier
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import (
    AlternativeMap,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
    LlmProfile,
)
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
    SqliteRoleRoutingRepository,
)


class _FakeClientFactory:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def create(self, profile: LlmProfile) -> Any:
        _ = profile
        content = json.dumps(self._payload)

        def _create(**_kwargs: Any) -> Any:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=_create))
        )


def test_llm_question_topic_classifier_persists_matches_and_none(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    notices = SqlitePublicNoticeRepository(db_path)
    questions = SqliteQuestionRepository(db_path)
    profiles = SqliteProviderRepository(db_path)
    routing = SqliteRoleRoutingRepository(db_path)
    router = RoleBasedLlmRouter(profiles=profiles, routing=routing)

    profiles.save(
        LlmProfile(
            id="prof-1",
            name="Local Test",
            kind="ollama",
            base_url="http://localhost:11434/v1",
            api_key="ollama",
            model_id="qwen2.5:7b",
            is_active=True,
        )
    )

    notices.save(
        {
            "id": "edital-geral",
            "title": "TCE GO - GERAL",
            "raw_text": "Legislação Institucional\nLei Orgânica do TCE-GO.",
            "extracted_nodes": [
                {
                    "id": "edital-geral-legis",
                    "title": "Legislação Institucional",
                    "children": [{"id": "edital-geral-legis-1", "title": "Lei Orgânica do TCE-GO"}],
                }
            ],
            "created_at": "2026-01-01T00:00:00Z",
        }
    )

    alts = AlternativeMap.from_mapping({"A": "1", "B": "2", "C": "3", "D": "4", "E": "5"})
    questions.save_many(
        [
            ExtractedQuestion(
                uid="q-ti",
                exam_uid="ex-1",
                original_number=45,
                metadata=BoardMetadata(board="FCC", year=2024, role="TI"),
                associated_text=None,
                statement=LatexText("Protocolo SAN Fibre Channel e arquitetura de redes."),
                alternatives=alts,
            ),
            ExtractedQuestion(
                uid="q-legis",
                exam_uid="ex-1",
                original_number=10,
                metadata=BoardMetadata(board="FCC", year=2024, role="Geral"),
                associated_text=None,
                statement=LatexText(
                    "Segundo a Lei Orgânica do TCE-GO, compete ao Tribunal Pleno..."
                ),
                alternatives=alts,
            ),
        ]
    )

    fake_factory = _FakeClientFactory(
        {
            "results": [
                {"uid": "q-ti", "topic_id": "NONE"},
                {"uid": "q-legis", "topic_id": "edital-geral-legis"},
            ]
        }
    )
    classifier = LlmQuestionTopicClassifier(
        notices_repo=notices,
        question_repo=questions,
        role_router=router,
        client_factory=fake_factory,  # type: ignore[arg-type]
        prefer_ollama_embeddings=False,
    )

    res = classifier.classify_notice("edital-geral", board="FCC", batch_limit=20)
    assert res["classified_count"] == 2
    assert res["matched_count"] == 1
    assert res["unmatched_count"] == 1
    assert res["pending_count"] == 0
    assert res["classifications"] == {
        "q-ti": None,
        "q-legis": "edital-geral-legis",
    }

    # Re-reading from SQLite preserves persisted classifications including explicit None
    summary = classifier.get_summary("edital-geral", board="FCC")
    assert summary["classifications"]["q-ti"] is None
    assert summary["classifications"]["q-legis"] == "edital-geral-legis"
