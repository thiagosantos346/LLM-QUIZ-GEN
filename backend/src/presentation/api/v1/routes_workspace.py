# SPDX-License-Identifier: AGPL-3.0-only
"""Public notices and exam attempts persistence endpoints (SQLite)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(tags=["workspace"])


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
