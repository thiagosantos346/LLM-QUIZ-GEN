# SPDX-License-Identifier: AGPL-3.0-only
"""Extracted questions query and answer-key update endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from src.domain import AnswerKeyEntry
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import AnswerKeyPatchRequest, ExtractedQuestionOut

router = APIRouter(prefix="/api/v1/questions", tags=["questions"])


@router.get("", response_model=list[ExtractedQuestionOut])
def list_questions(
    board: str | None = None,
    status: str | None = None,
    exam_uid: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> list[ExtractedQuestionOut]:
    items = container.questions.list_all(board=board, status=status, exam_uid=exam_uid)
    return [ExtractedQuestionOut.from_domain(q) for q in items]


@router.get("/{uid}", response_model=ExtractedQuestionOut)
def get_question(
    uid: str,
    container: ServiceContainer = Depends(get_container),
) -> ExtractedQuestionOut:
    item = container.questions.find_by_uid(uid)
    if item is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    return ExtractedQuestionOut.from_domain(item)


@router.patch("/{uid}/answer-key", response_model=ExtractedQuestionOut)
def patch_answer_key(
    uid: str,
    payload: AnswerKeyPatchRequest,
    container: ServiceContainer = Depends(get_container),
) -> ExtractedQuestionOut:
    existing = container.questions.find_by_uid(uid)
    if existing is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    try:
        entry = AnswerKeyEntry(
            question_number=existing.original_number,
            answer=payload.answer.strip().upper() if payload.answer else None,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    updated = container.questions.update_answer_key(uid, entry)
    assert updated is not None
    return ExtractedQuestionOut.from_domain(updated)
