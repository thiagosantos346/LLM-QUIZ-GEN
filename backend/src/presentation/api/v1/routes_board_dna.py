# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI routes for Board DNA ('Escritor Gêmeo'), methodologies, and Question X-Ray."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(prefix="/api/v1/board-dna", tags=["board-dna"])


class BoardProfileRequestIn(BaseModel):
    board: str
    topic: str | None = None
    discipline: str | None = None
    use_llm: bool = False


class QuestionXrayRequestIn(BaseModel):
    question_uid: str | None = None
    raw_text: str | None = None
    board_hint: str | None = None


@router.get("/methodologies")
def list_methodologies(
    container: ServiceContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.board_stylometry.list_methodologies()


@router.get("/boards")
def list_boards(
    container: ServiceContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    return container.board_stylometry.list_boards_overview()


@router.post("/profile")
async def get_board_profile(
    payload: BoardProfileRequestIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    return await run_in_threadpool(
        lambda: container.board_stylometry.analyze_board_style(
            board=payload.board,
            topic=payload.topic,
            discipline=payload.discipline,
            use_llm=payload.use_llm,
        )
    )


@router.post("/analyze-question")
async def analyze_question(
    payload: QuestionXrayRequestIn,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            lambda: container.board_stylometry.analyze_question_xray(
                question_uid=payload.question_uid,
                raw_text=payload.raw_text,
                board_hint=payload.board_hint,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
