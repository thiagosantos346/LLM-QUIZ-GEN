# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for 2-stage hierarchical LLM topic classification + jurisdiction guard."""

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
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
    SqliteRoleRoutingRepository,
)


class _SequentialFakeClientFactory:
    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self._payloads = list(payloads)
        self._idx = 0

    def create(self, profile: LlmProfile) -> Any:
        _ = profile

        def _create(**_kwargs: Any) -> Any:
            payload = self._payloads[min(self._idx, len(self._payloads) - 1)]
            self._idx += 1
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
            )

        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=_create))
        )


def test_llm_question_topic_classifier_two_stage_subtopics_and_jurisdiction_guard(
    tmp_path: Path,
) -> None:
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
            kind="openai_compatible",
            base_url="http://localhost:11434/v1",
            api_key="ollama",
            model_id="gemma4:e2b",
            is_active=True,
        )
    )

    notices.save(
        {
            "id": "edital-tcego",
            "title": "TCE GO - TI",
            "raw_text": (
                "Engenharia de Software\nScrum; Requisitos.\n"
                "Legislação Institucional\nLei Orgânica do TCE-GO."
            ),
            "extracted_nodes": [
                {
                    "id": "edital-tcego-eng",
                    "title": "Engenharia de Software",
                    "children": [
                        {"id": "edital-tcego-eng-1", "title": "Abordagens ágeis: Scrum e Kanban"},
                        {"id": "edital-tcego-eng-2", "title": "Engenharia de requisitos"},
                    ],
                },
                {
                    "id": "edital-tcego-legis",
                    "title": "Legislação Institucional",
                    "children": [
                        {"id": "edital-tcego-legis-1", "title": "Lei Orgânica do TCE-GO"},
                    ],
                },
            ],
            "created_at": "2026-01-01T00:00:00Z",
        }
    )

    alts = AlternativeMap.from_mapping({"A": "1", "B": "2", "C": "3", "D": "4", "E": "5"})
    questions.save_many(
        [
            ExtractedQuestion(
                uid="q-scrum",
                exam_uid="ex-1",
                original_number=1,
                metadata=BoardMetadata(board="FGV", year=2024, organ="TJ-SC", role="TI"),
                associated_text=None,
                statement=LatexText(
                    "No framework Scrum, o Product Owner é responsável pelo backlog."
                ),
                alternatives=alts,
            ),
            ExtractedQuestion(
                uid="q-tcego-legis",
                exam_uid="ex-1",
                original_number=2,
                metadata=BoardMetadata(board="FGV", year=2024, organ="TCE-GO", role="Geral"),
                associated_text=None,
                statement=LatexText(
                    "Segundo a Lei Orgânica do TCE-GO, compete ao Tribunal Pleno..."
                ),
                alternatives=alts,
            ),
            ExtractedQuestion(
                uid="q-trt3-leak",
                exam_uid="ex-1",
                original_number=3,
                metadata=BoardMetadata(board="FGV", year=2024, organ="TRT-3", role="Geral"),
                associated_text=None,
                statement=LatexText(
                    "Para os fins do Código de Ética do TRT3, NÃO se consideram presentes:"
                ),
                alternatives=alts,
            ),
        ]
    )

    # Stage 1 maps all 3 (even hallucinating q-trt3-leak into Legislação Institucional);
    # Stage 2 refines q-scrum into subtopic 1 (edital-tcego-eng-1);
    # Deterministic guard MUST reject q-trt3-leak!
    fake_factory = _SequentialFakeClientFactory(
        [
            {
                "results": [
                    {"uid": "q-scrum", "axis": 1},
                    {"uid": "q-tcego-legis", "axis": 2},
                    {"uid": "q-trt3-leak", "axis": 2},
                ]
            },
            {
                "results": [
                    {"uid": "q-scrum", "axis": 1},
                ]
            },
        ]
    )
    classifier = LlmQuestionTopicClassifier(
        notices_repo=notices,
        question_repo=questions,
        role_router=router,
        llm_gateway=LlmJsonGateway(client_factory=fake_factory),  # type: ignore[arg-type]
    )

    res = classifier.classify_notice("edital-tcego", board="FGV", batch_limit=20)
    assert res["classified_count"] == 3
    assert res["matched_count"] == 2
    assert res["unmatched_count"] == 1
    assert res["pending_count"] == 0
    assert res["classifications"] == {
        "q-scrum": "edital-tcego-eng-1",
        "q-tcego-legis": "edital-tcego-legis-1",
        "q-trt3-leak": None,
    }

    summary = classifier.get_summary("edital-tcego", board="FGV")
    assert summary["classifications"]["q-scrum"] == "edital-tcego-eng-1"
    assert summary["classifications"]["q-tcego-legis"] == "edital-tcego-legis-1"
    assert summary["classifications"]["q-trt3-leak"] is None


def test_llm_classifier_two_step_discipline_prompt_and_alternatives_sample(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "test_v4.db"
    notices = SqlitePublicNoticeRepository(db_path)
    questions = SqliteQuestionRepository(db_path)
    profiles = SqliteProviderRepository(db_path)
    routing = SqliteRoleRoutingRepository(db_path)
    router = RoleBasedLlmRouter(profiles=profiles, routing=routing)

    profiles.save(
        LlmProfile(
            id="prof-1",
            name="Local Test",
            kind="openai_compatible",
            base_url="http://localhost:11434/v1",
            api_key="ollama",
            model_id="gemma4:e2b",
            is_active=True,
        )
    )

    notices.save(
        {
            "id": "edital-adm",
            "title": "TCE GO - ADM",
            "raw_text": "Noções de Direito Administrativo\nAtos administrativos; Poderes.",
            "extracted_nodes": [
                {
                    "id": "edital-adm-da",
                    "title": "Noções de Direito Administrativo",
                    "children": [
                        {"id": "edital-adm-da-1", "title": "Atos administrativos"},
                        {"id": "edital-adm-da-2", "title": "Poderes administrativos"},
                    ],
                },
            ],
            "created_at": "2026-01-01T00:00:00Z",
        }
    )

    alts_port = AlternativeMap.from_mapping(
        {
            "A": "Haviam muitas pessoas na sala.",
            "B": "Fazem dois anos que estuda.",
            "C": "Devem existir soluções adequadas.",
        }
    )
    alts_da = AlternativeMap.from_mapping(
        {
            "A": "É revogável por conveniência e oportunidade.",
            "B": "Não se submete ao controle judicial de legalidade.",
        }
    )
    questions.save_many(
        [
            ExtractedQuestion(
                uid="q-port",
                exam_uid="ex-1",
                original_number=6,
                metadata=BoardMetadata(board="FCC", year=2018, organ="TRT-14", role="Analista"),
                associated_text=None,
                statement=LatexText(
                    "As exigências quanto à concordância verbal estão plenamente atendidas "
                    "na frase:"
                ),
                alternatives=alts_port,
            ),
            ExtractedQuestion(
                uid="q-da",
                exam_uid="ex-1",
                original_number=25,
                metadata=BoardMetadata(board="FCC", year=2018, organ="TRT-24", role="Analista"),
                associated_text=None,
                statement=LatexText("O ato administrativo discricionário"),
                alternatives=alts_da,
            ),
        ]
    )

    captured_calls: list[dict[str, Any]] = []

    class _CapturingClientFactory:
        def __init__(self, payloads: list[dict[str, Any]]) -> None:
            self._payloads = list(payloads)
            self._idx = 0

        def create(self, profile: LlmProfile) -> Any:
            _ = profile

            def _create(**kwargs: Any) -> Any:
                captured_calls.append(kwargs)
                payload = self._payloads[min(self._idx, len(self._payloads) - 1)]
                self._idx += 1
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
                )

            return SimpleNamespace(
                chat=SimpleNamespace(completions=SimpleNamespace(create=_create))
            )

    factory = _CapturingClientFactory(
        [
            {
                "results": [
                    {"uid": "q-port", "disciplina": "Língua Portuguesa", "axis": 0},
                    {"uid": "q-da", "disciplina": "Direito Administrativo", "axis": 1},
                ]
            },
            {
                "results": [
                    {"uid": "q-da", "axis": 1},
                ]
            },
        ]
    )
    classifier = LlmQuestionTopicClassifier(
        notices_repo=notices,
        question_repo=questions,
        role_router=router,
        llm_gateway=LlmJsonGateway(client_factory=factory),  # type: ignore[arg-type]
    )

    res = classifier.classify_notice("edital-adm", board="FCC", batch_limit=20)
    assert res["classifications"] == {
        "q-port": None,
        "q-da": "edital-adm-da-1",
    }
    # Verify Stage 1 prompt enforces 2-step discipline check and includes alternatives_sample
    assert len(captured_calls) == 2
    stage1_msgs = captured_calls[0]["messages"]
    assert "disciplina" in stage1_msgs[0]["content"]
    assert "alternatives_sample" in stage1_msgs[1]["content"]
    assert "Haviam muitas pessoas" in stage1_msgs[1]["content"]
