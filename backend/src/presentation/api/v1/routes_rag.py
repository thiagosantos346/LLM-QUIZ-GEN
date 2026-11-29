# SPDX-License-Identifier: AGPL-3.0-only
"""Hybrid RAG & Knowledge Pyramid API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.domain import SyllabusTopicQuery
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import (
    IndexSyncStatusOut,
    MatchSyllabusRequest,
    PyramidMatchOut,
)

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.post("/reindex", response_model=IndexSyncStatusOut)
def reindex_rag(
    container: ServiceContainer = Depends(get_container),
) -> IndexSyncStatusOut:
    return IndexSyncStatusOut.from_domain(container.rag_index.execute())


@router.get("/status", response_model=IndexSyncStatusOut)
def rag_status(
    container: ServiceContainer = Depends(get_container),
) -> IndexSyncStatusOut:
    return IndexSyncStatusOut.from_domain(container.rag_index.status())


@router.post("/match-syllabus", response_model=list[PyramidMatchOut])
def match_syllabus(
    payload: MatchSyllabusRequest,
    container: ServiceContainer = Depends(get_container),
) -> list[PyramidMatchOut]:
    queries = [
        SyllabusTopicQuery(
            topic_id=t.topic_id,
            title=t.title,
            keywords=tuple(t.keywords),
            parent_axis=t.parent_axis,
        )
        for t in payload.topics
    ]
    results = container.rag_match.execute(
        queries,
        board=payload.board,
        year=payload.year,
        pyramid_only=payload.apenas_piramide,
        top_k_per_topic=payload.top_k_per_topic,
    )
    return [PyramidMatchOut.from_domain(r) for r in results]
