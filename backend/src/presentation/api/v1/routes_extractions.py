# SPDX-License-Identifier: AGPL-3.0-only
"""Extraction endpoints (PDF & Web URL)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from src.domain import BoardMetadata
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import (
    ExtractedQuestionOut,
    ExtractionResponse,
    UrlExtractionRequest,
)

router = APIRouter(prefix="/api/v1/extractions", tags=["extractions"])


class BatchMatchedPairOut(BaseModel):
    exam_filename: str
    answer_key_filename: str
    exam_uid: str
    question_count: int
    annulled_count: int
    match_score: float


class BatchUnmatchedExamOut(BaseModel):
    exam_filename: str
    exam_uid: str
    question_count: int


class BatchUnmatchedKeyOut(BaseModel):
    answer_key_filename: str
    entry_count: int


class BatchKnowledgeMaterialOut(BaseModel):
    filename: str
    source_id: str


class BatchIngestionReportOut(BaseModel):
    matched_pairs: list[BatchMatchedPairOut]
    unmatched_exams: list[BatchUnmatchedExamOut]
    unmatched_answer_keys: list[BatchUnmatchedKeyOut]
    knowledge_materials: list[BatchKnowledgeMaterialOut]


@router.post("/batch", response_model=BatchIngestionReportOut)
async def extract_batch(
    files: list[UploadFile] = File(...),
    enrich_images_with_llm: bool = Form(default=False),
    container: ServiceContainer = Depends(get_container),
) -> BatchIngestionReportOut:
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo PDF.")
    loaded: list[tuple[str, bytes]] = []
    for f in files:
        content = await f.read()
        if content:
            loaded.append((f.filename or "arquivo.pdf", content))
    if not loaded:
        raise HTTPException(status_code=400, detail="Arquivos vazios.")

    report = container.batch_ingest.execute(
        loaded, enrich_images_with_llm=enrich_images_with_llm
    )
    return BatchIngestionReportOut(
        matched_pairs=[
            BatchMatchedPairOut(
                exam_filename=p.exam_filename,
                answer_key_filename=p.answer_key_filename,
                exam_uid=p.exam_uid,
                question_count=p.question_count,
                annulled_count=p.annulled_count,
                match_score=p.match_score,
            )
            for p in report.matched_pairs
        ],
        unmatched_exams=[
            BatchUnmatchedExamOut(
                exam_filename=u.exam_filename,
                exam_uid=u.exam_uid,
                question_count=u.question_count,
            )
            for u in report.unmatched_exams
        ],
        unmatched_answer_keys=[
            BatchUnmatchedKeyOut(
                answer_key_filename=k.answer_key_filename,
                entry_count=k.entry_count,
            )
            for k in report.unmatched_answer_keys
        ],
        knowledge_materials=[
            BatchKnowledgeMaterialOut(filename=m.filename, source_id=m.source_id)
            for m in report.knowledge_materials
        ],
    )


@router.post("/pdf", response_model=ExtractionResponse)
async def extract_from_pdf(
    exam_pdf: UploadFile = File(...),
    answer_key_pdf: UploadFile | None = File(default=None),
    answer_key_text: str | None = Form(default=None),
    board: str = Form(default="Desconhecida"),
    year: int | None = Form(default=None),
    organ: str | None = Form(default=None),
    role: str | None = Form(default=None),
    two_column: bool = Form(default=True),
    enrich_images_with_llm: bool = Form(default=False),
    container: ServiceContainer = Depends(get_container),
) -> ExtractionResponse:
    exam_bytes = await exam_pdf.read()
    if not exam_bytes:
        raise HTTPException(status_code=400, detail="exam_pdf cannot be empty.")
    ak_bytes = await answer_key_pdf.read() if answer_key_pdf is not None else None

    questions = container.extract_pdf.execute(
        exam_pdf_bytes=exam_bytes,
        metadata=BoardMetadata(board=board, year=year, organ=organ, role=role),
        answer_key_pdf_bytes=ak_bytes,
        answer_key_text=answer_key_text,
        two_column=two_column,
        enrich_images_with_llm=enrich_images_with_llm,
    )
    exam_uid = questions[0].exam_uid if questions else "empty"
    return ExtractionResponse(
        exam_uid=exam_uid,
        question_count=len(questions),
        questions=[ExtractedQuestionOut.from_domain(q) for q in questions],
    )


@router.post("/url", response_model=ExtractionResponse)
async def extract_from_url(
    payload: UrlExtractionRequest,
    container: ServiceContainer = Depends(get_container),
) -> ExtractionResponse:
    questions = container.extract_url.execute(
        url=payload.url,
        metadata=BoardMetadata(
            board=payload.board,
            year=payload.year,
            organ=payload.organ,
            role=payload.role,
        ),
        answer_key_text=payload.answer_key_text,
    )
    exam_uid = questions[0].exam_uid if questions else "empty"
    return ExtractionResponse(
        exam_uid=exam_uid,
        question_count=len(questions),
        questions=[ExtractedQuestionOut.from_domain(q) for q in questions],
    )
