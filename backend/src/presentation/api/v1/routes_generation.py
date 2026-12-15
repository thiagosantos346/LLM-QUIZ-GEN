# SPDX-License-Identifier: AGPL-3.0-only
"""Knowledge sources & controlled question generation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import (
    ExtractedQuestionOut,
    GeneratedDraftOut,
    GenerationRequestIn,
    KnowledgeSourceIn,
    KnowledgeSourceOut,
)

router = APIRouter(tags=["generation"])


@router.post("/api/v1/knowledge-sources", response_model=KnowledgeSourceOut, status_code=201)
def create_knowledge_source(
    payload: KnowledgeSourceIn,
    container: ServiceContainer = Depends(get_container),
) -> KnowledgeSourceOut:
    try:
        src = container.ingest_knowledge.execute(
            title=payload.title,
            content=payload.content,
            source_type=payload.source_type,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao comunicar com o modelo LLM: {exc}"
        ) from exc
    return KnowledgeSourceOut.from_domain(src)


@router.get("/api/v1/knowledge-sources", response_model=list[KnowledgeSourceOut])
def list_knowledge_sources(
    container: ServiceContainer = Depends(get_container),
) -> list[KnowledgeSourceOut]:
    return [KnowledgeSourceOut.from_domain(s) for s in container.ingest_knowledge.list_all()]


@router.post("/api/v1/generations", response_model=list[GeneratedDraftOut], status_code=201)
def generate_questions(
    payload: GenerationRequestIn,
    container: ServiceContainer = Depends(get_container),
) -> list[GeneratedDraftOut]:
    try:
        drafts = container.generate_questions.execute(
            board=payload.board,
            topic=payload.topic,
            bloom_level=payload.bloom_level,
            quantity=payload.quantity,
            source_id=payload.source_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao comunicar com o modelo LLM: {exc}"
        ) from exc
    return [GeneratedDraftOut.from_domain(d) for d in drafts]


@router.post(
    "/api/v1/generations/{draft_id}/regenerate-distractors",
    response_model=GeneratedDraftOut,
)
def regenerate_distractors(
    draft_id: str,
    container: ServiceContainer = Depends(get_container),
) -> GeneratedDraftOut:
    try:
        draft = container.regenerate_distractors.execute(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return GeneratedDraftOut.from_domain(draft)


@router.post(
    "/api/v1/generations/{draft_id}/approve",
    response_model=ExtractedQuestionOut,
)
def approve_draft(
    draft_id: str,
    container: ServiceContainer = Depends(get_container),
) -> ExtractedQuestionOut:
    try:
        question = container.promote_draft.execute(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao comunicar com o modelo LLM: {exc}"
        ) from exc
    return ExtractedQuestionOut.from_domain(question)
