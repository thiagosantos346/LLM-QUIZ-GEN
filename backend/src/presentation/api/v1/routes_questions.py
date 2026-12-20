# SPDX-License-Identifier: AGPL-3.0-only
"""Extracted questions query, dual-mode generation, review workflow and answer-key endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from src.domain import AnswerKeyEntry, ExtractedQuestion, GeneratedQuestionDraft
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import (
    AnswerKeyPatchRequest,
    AuditReportOut,
    DistractorDiagnosticOut,
    ExtractedQuestionOut,
)

router = APIRouter(prefix="/api/v1/questions", tags=["questions"])


class ClearQuestionBankOut(BaseModel):
    deleted_questions: int
    cleared_assets: int
    rag_reset: bool


class DualGenerateQuestionsIn(BaseModel):
    mode: Literal["EDITAL_TOPIC", "CUSTOM_PROMPT"]
    public_notice_id: str | None = None
    topic_id: str | None = None
    prompt: str | None = None
    banca: str = "FCC"
    count: int = Field(default=1, ge=1, le=10)
    bloom_level: str = "aplicar"
    methodologies: list[str] | None = None
    use_web_research: bool = True


class ReviewableQuestionOut(BaseModel):
    question: ExtractedQuestionOut
    evidence_quote: str | None = None
    distractor_diagnostics: list[DistractorDiagnosticOut] = Field(default_factory=list)
    audit_report: AuditReportOut | None = None

    @classmethod
    def from_parts(
        cls, q: ExtractedQuestion, draft: GeneratedQuestionDraft | None
    ) -> ReviewableQuestionOut:
        return cls(
            question=ExtractedQuestionOut.from_domain(q),
            evidence_quote=draft.evidence_quote if draft else None,
            distractor_diagnostics=(
                [
                    DistractorDiagnosticOut(
                        letter=d.letter,
                        trap_type=d.trap_type,
                        explanation=d.explanation,
                    )
                    for d in draft.distractor_diagnostics
                ]
                if draft
                else []
            ),
            audit_report=(
                AuditReportOut.from_domain(draft.audit_report)
                if draft and draft.audit_report
                else None
            ),
        )


class QuestionReviewPatchIn(BaseModel):
    action: Literal["APPROVE", "EDIT", "DISCARD"]
    statement: str | None = None
    alternatives: dict[str, str] | None = None
    answer: str | None = None
    discipline: str | None = None
    edital_topic_id: str | None = None


@router.delete("", response_model=ClearQuestionBankOut)
def clear_question_bank(
    confirm: bool = Query(default=False),
    container: ServiceContainer = Depends(get_container),
) -> ClearQuestionBankOut:
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Confirmação obrigatória: envie ?confirm=true para limpar o banco de questões.",
        )
    res = container.clear_question_bank.execute()
    return ClearQuestionBankOut(
        deleted_questions=res.deleted_questions,
        cleared_assets=res.cleared_assets,
        rag_reset=res.rag_reset,
    )


@router.get("", response_model=list[ExtractedQuestionOut])
def list_questions(
    response: Response,
    board: str | None = None,
    status: str | None = None,
    exam_uid: str | None = None,
    review_status: str | None = None,
    include_pending: bool = False,
    limit: int | None = Query(default=None, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    container: ServiceContainer = Depends(get_container),
) -> list[ExtractedQuestionOut]:
    items = container.questions.list_all(board=board, status=status, exam_uid=exam_uid)
    if review_status:
        items = [q for q in items if q.review_status == review_status]
    elif not include_pending:
        items = [q for q in items if q.review_status == "APPROVED"]
    response.headers["X-Total-Count"] = str(len(items))
    if offset > 0:
        items = items[offset:]
    if limit is not None:
        items = items[:limit]
    return [ExtractedQuestionOut.from_domain(q) for q in items]


@router.get("/pending-review", response_model=list[ReviewableQuestionOut])
def list_pending_review(
    container: ServiceContainer = Depends(get_container),
) -> list[ReviewableQuestionOut]:
    pending = [
        q for q in container.questions.list_all() if q.review_status == "PENDING_REVIEW"
    ]
    out: list[ReviewableQuestionOut] = []
    for q in pending:
        draft = container.knowledge_repo.find_draft(q.uid)
        out.append(ReviewableQuestionOut.from_parts(q, draft))
    return out


@router.post("/generate", response_model=list[ReviewableQuestionOut], status_code=201)
def generate_dual_mode(
    payload: DualGenerateQuestionsIn,
    container: ServiceContainer = Depends(get_container),
) -> list[ReviewableQuestionOut]:
    try:
        items = container.dual_generate.execute(
            mode=payload.mode,
            banca=payload.banca,
            count=payload.count,
            bloom_level=payload.bloom_level,
            public_notice_id=payload.public_notice_id,
            topic_id=payload.topic_id,
            prompt=payload.prompt,
            methodologies=payload.methodologies,
            use_web_research=payload.use_web_research,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao gerar questão com o modelo LLM: {exc}"
        ) from exc
    return [ReviewableQuestionOut.from_parts(it.question, it.draft) for it in items]


@router.get("/{uid}", response_model=ExtractedQuestionOut)
def get_question(
    uid: str,
    container: ServiceContainer = Depends(get_container),
) -> ExtractedQuestionOut:
    item = container.questions.find_by_uid(uid)
    if item is None:
        raise HTTPException(status_code=404, detail="Question not found.")
    return ExtractedQuestionOut.from_domain(item)


@router.patch("/{uid}/review", response_model=ExtractedQuestionOut)
def review_question(
    uid: str,
    payload: QuestionReviewPatchIn,
    container: ServiceContainer = Depends(get_container),
) -> ExtractedQuestionOut:
    try:
        updated = container.review_question.execute(
            uid,
            action=payload.action,
            statement=payload.statement,
            alternatives=payload.alternatives,
            answer=payload.answer,
            discipline=payload.discipline,
            edital_topic_id=payload.edital_topic_id,
        )
    except ValueError as exc:
        code = 404 if "não encontrada" in str(exc).lower() else 422
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    return ExtractedQuestionOut.from_domain(updated)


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
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao gerar questão com o modelo LLM: {exc}"
        ) from exc

    updated = container.questions.update_answer_key(uid, entry)
    assert updated is not None
    return ExtractedQuestionOut.from_domain(updated)
