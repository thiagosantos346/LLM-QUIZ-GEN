# SPDX-License-Identifier: AGPL-3.0-only
"""Public notices and exam attempts persistence endpoints (SQLite)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from src.application.services.llm_syllabus_structurer import LlmSyllabusStructurerService
from src.application.services.llm_topic_classifier import LlmQuestionTopicClassifier
from src.infrastructure.persistence.sqlite_repositories import SqliteQuestionRepository
from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(tags=["workspace"])


class ClassifyNoticePayload(BaseModel):
    board: str | None = None
    batch_limit: int = Field(default=500, ge=1, le=2000)
    force: bool = False


class MatchSyllabusTextPayload(BaseModel):
    raw_syllabus_text: str


class PublicNoticePayload(BaseModel):
    id: str
    title: str
    raw_text: str
    extracted_nodes: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str


class ExamAttemptPayload(BaseModel):
    id: str
    edital_id: str | None = None
    edital_title: str | None = None
    board: str | None = None
    finished_at: str
    duration_seconds: int
    question_results: list[dict[str, Any]] = Field(default_factory=list)
    breakdown_by_topic: list[dict[str, Any]] = Field(default_factory=list)
    distractor_errors: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/api/v1/public-notices")
def list_public_notices(
    container: ServiceContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.notices_repo.list_all()


@router.post("/api/v1/public-notices", status_code=201)
def save_public_notice(
    payload: PublicNoticePayload,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.notices_repo.save(payload.model_dump())


@router.delete("/api/v1/public-notices/{notice_id}", status_code=204)
def delete_public_notice(
    notice_id: str,
    container: ServiceContainer = Depends(get_container),
) -> None:
    container.notices_repo.delete(notice_id)


@router.post("/api/v1/public-notices/{notice_id}/restructure", response_model=None)
def restructure_public_notice(
    notice_id: str,
    stream: bool = False,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any] | StreamingResponse:
    existing = container.notices_repo.get_by_id(notice_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Edital '{notice_id}' não encontrado.")

    structurer = LlmSyllabusStructurerService(role_router=container.role_router)
    notice_title = str(existing.get("title", ""))
    raw_text = str(existing.get("raw_text", "") or "")

    if stream:
        def _ndjson_stream() -> Iterator[str]:
            for event in structurer.iter_structure_syllabus(
                notice_id=notice_id,
                notice_title=notice_title,
                raw_text=raw_text,
            ):
                if event.get("event") == "result":
                    nodes = list(event.get("nodes") or [])
                    method_used = str(event.get("method_used") or "deterministic")
                    updated = container.notices_repo.save({**existing, "extracted_nodes": nodes})
                    container.notices_repo.clear_classifications(notice_id)
                    done_payload = {
                        "event": "done",
                        "current": event.get("current", len(nodes)),
                        "total": event.get("total", len(nodes)),
                        "percent": 100,
                        "stage": "Estruturação concluída",
                        "notice": updated,
                        "method_used": method_used,
                        "block_count": len(nodes),
                        "subtopic_count": sum(len(n.get("children") or []) for n in nodes),
                    }
                    yield json.dumps(done_payload, ensure_ascii=False) + "\n"
                else:
                    yield json.dumps(event, ensure_ascii=False) + "\n"

        return StreamingResponse(_ndjson_stream(), media_type="application/x-ndjson")

    nodes, method_used = structurer.structure_syllabus(
        notice_id=notice_id,
        notice_title=notice_title,
        raw_text=raw_text,
    )
    updated = container.notices_repo.save(
        {
            **existing,
            "extracted_nodes": nodes,
        }
    )
    # Clear stale classifications so questions re-map cleanly onto the restructured subtopics
    container.notices_repo.clear_classifications(notice_id)
    return {
        "notice": updated,
        "method_used": method_used,
        "block_count": len(nodes),
        "subtopic_count": sum(len(n.get("children") or []) for n in nodes),
    }


@router.get("/api/v1/public-notices/{notice_id}/classifications")
def get_notice_classifications(
    notice_id: str,
    board: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    classifier = LlmQuestionTopicClassifier(
        notices_repo=container.notices_repo,
        question_repo=SqliteQuestionRepository(container.db_path),
        role_router=container.role_router,
    )
    try:
        return classifier.get_summary(notice_id, board=board)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/api/v1/public-notices/{notice_id}/classify")
def classify_notice_questions(
    notice_id: str,
    payload: ClassifyNoticePayload,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    classifier = LlmQuestionTopicClassifier(
        notices_repo=container.notices_repo,
        question_repo=SqliteQuestionRepository(container.db_path),
        role_router=container.role_router,
    )
    try:
        return classifier.classify_notice(
            notice_id,
            board=payload.board,
            batch_limit=payload.batch_limit,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro ao classificar com LLM: {exc}") from exc


@router.post("/api/v1/public-notices/{notice_id}/match-text")
def match_notice_syllabus_text(
    notice_id: str,
    payload: MatchSyllabusTextPayload,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    notice = container.notices_repo.get_by_id(notice_id)
    if notice is None:
        raise HTTPException(status_code=404, detail=f"Edital '{notice_id}' não encontrado.")
    classifier = LlmQuestionTopicClassifier(
        notices_repo=container.notices_repo,
        question_repo=SqliteQuestionRepository(container.db_path),
        role_router=container.role_router,
    )
    try:
        return classifier.match_syllabus_text(
            raw_syllabus_text=payload.raw_syllabus_text,
            nodes=notice.get("extracted_nodes") or [],
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro ao mapear texto com LLM: {exc}") from exc


@router.get("/api/v1/attempts")
def list_attempts(
    edital_id: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.attempts_repo.list_all(edital_id=edital_id)


@router.post("/api/v1/attempts", status_code=201)
def save_attempt(
    payload: ExamAttemptPayload,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return container.attempts_repo.save(payload.model_dump())
