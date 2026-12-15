# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI routes for AI-driven exam discovery via PCI Concursos MCP."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src.domain import DiscoveredExam
from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(prefix="/api/v1/discovery", tags=["discovery"])


class DiscoverExamsIn(BaseModel):
    mode: Literal["fill_gaps", "enrich", "custom"] = "fill_gaps"
    selected_topic_ids: list[str] = Field(default_factory=list)
    preferred_boards: list[str] = Field(default_factory=list)
    custom_query: str | None = None
    min_questions_per_topic: int = Field(default=5, ge=1, le=50)
    max_results: int = Field(default=25, ge=1, le=50)


class ImportDiscoveredExamIn(BaseModel):
    external_id: str
    slug: str
    title: str
    organization: str = ""
    year: int | None = None
    board: str = ""
    page_url: str


@router.get("/notices/{notice_id}/gaps")
def get_notice_gaps(
    notice_id: str,
    min_questions_per_topic: int = 5,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    try:
        return container.exam_discovery.analyze_notice_gaps(
            notice_id,
            min_questions_per_topic=max(1, min(50, min_questions_per_topic)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/notices/{notice_id}/search", response_model=None)
def search_exams_for_notice(
    notice_id: str,
    payload: DiscoverExamsIn,
    stream: bool = False,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any] | StreamingResponse:
    # Verify notice exists before opening NDJSON stream
    if container.notices_repo.get_by_id(notice_id) is None:
        raise HTTPException(status_code=404, detail=f"Edital '{notice_id}' não encontrado.")

    if stream:
        def _ndjson_stream() -> Iterator[str]:
            try:
                for evt in container.exam_discovery.iter_discover_exams(
                    notice_id=notice_id,
                    mode=payload.mode,
                    selected_topic_ids=payload.selected_topic_ids or None,
                    preferred_boards=payload.preferred_boards or None,
                    custom_query=payload.custom_query,
                    min_questions_per_topic=payload.min_questions_per_topic,
                    max_results=payload.max_results,
                ):
                    yield json.dumps(evt, ensure_ascii=False) + "\n"
            except Exception as exc:
                yield json.dumps({"event": "error", "detail": str(exc)}, ensure_ascii=False) + "\n"

        return StreamingResponse(_ndjson_stream(), media_type="application/x-ndjson")

    try:
        return container.exam_discovery.discover_exams(
            notice_id=notice_id,
            mode=payload.mode,
            selected_topic_ids=payload.selected_topic_ids or None,
            preferred_boards=payload.preferred_boards or None,
            custom_query=payload.custom_query,
            min_questions_per_topic=payload.min_questions_per_topic,
            max_results=payload.max_results,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/import")
async def import_discovered_exam(
    payload: ImportDiscoveredExamIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    exam = DiscoveredExam(
        external_id=payload.external_id,
        slug=payload.slug,
        title=payload.title,
        organization=payload.organization,
        year=payload.year,
        board=payload.board,
        page_url=payload.page_url,
    )
    return await run_in_threadpool(container.exam_discovery.import_exam_to_vault, exam)
