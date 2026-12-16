# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI routes for the decoupled 4-phase PDF Vault, Auto-Match & Selective Extraction."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from src.domain import ExamAnswerPair, ExamCategorySection, StoredPdfDocument
from src.presentation.api.v1.upload_guards import (
    read_validated_pdf_batch,
    read_validated_pdf_upload,
)
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import ExtractedQuestionOut

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


class StoredPdfDocumentOut(BaseModel):
    id: str
    filename: str
    sha256: str
    page_count: int
    detected_kind: str
    extracted_header_summary: str
    pair_id: str | None
    status: str
    created_at: str

    @classmethod
    def from_domain(cls, doc: StoredPdfDocument) -> StoredPdfDocumentOut:
        return cls(
            id=doc.id,
            filename=doc.filename,
            sha256=doc.sha256,
            page_count=doc.page_count,
            detected_kind=doc.detected_kind,
            extracted_header_summary=doc.extracted_header_summary,
            pair_id=doc.pair_id,
            status=doc.status,
            created_at=doc.created_at,
        )


class ExamCategorySectionOut(BaseModel):
    name: str
    start_question: int
    end_question: int
    question_count: int

    @classmethod
    def from_domain(cls, sec: ExamCategorySection) -> ExamCategorySectionOut:
        return cls(
            name=sec.name,
            start_question=sec.start_question,
            end_question=sec.end_question,
            question_count=sec.question_count,
        )


class ExamAnswerPairOut(BaseModel):
    id: str
    exam_doc_id: str
    answer_key_doc_id: str | None
    confidence_score: float
    match_reason: str
    is_confirmed: bool
    created_at: str
    exam_document: StoredPdfDocumentOut | None = None
    answer_key_document: StoredPdfDocumentOut | None = None
    inspected_categories: list[ExamCategorySectionOut] | None = None
    categories_inspected_at: str | None = None

    @classmethod
    def from_domain(
        cls,
        pair: ExamAnswerPair,
        exam_doc: StoredPdfDocument | None = None,
        key_doc: StoredPdfDocument | None = None,
    ) -> ExamAnswerPairOut:
        return cls(
            id=pair.id,
            exam_doc_id=pair.exam_doc_id,
            answer_key_doc_id=pair.answer_key_doc_id,
            confidence_score=pair.confidence_score,
            match_reason=pair.match_reason,
            is_confirmed=pair.is_confirmed,
            created_at=pair.created_at,
            exam_document=StoredPdfDocumentOut.from_domain(exam_doc) if exam_doc else None,
            answer_key_document=StoredPdfDocumentOut.from_domain(key_doc) if key_doc else None,
            inspected_categories=(
                [ExamCategorySectionOut.from_domain(c) for c in pair.inspected_categories]
                if pair.inspected_categories is not None
                else None
            ),
            categories_inspected_at=pair.categories_inspected_at,
        )


class DocumentVaultListOut(BaseModel):
    pairs: list[ExamAnswerPairOut]
    orphan_exams: list[StoredPdfDocumentOut]
    orphan_answer_keys: list[StoredPdfDocumentOut]
    unknown_documents: list[StoredPdfDocumentOut]
    all_documents: list[StoredPdfDocumentOut]


class AutoMatchOut(BaseModel):
    created_pairs: list[ExamAnswerPairOut]
    remaining_orphan_exams: int
    remaining_orphan_keys: int


class CreatePairIn(BaseModel):
    exam_doc_id: str
    answer_key_doc_id: str | None = None


class BatchInspectCategoriesOut(BaseModel):
    inspected_count: int
    results: dict[str, list[ExamCategorySectionOut]]


class ExtractPairIn(BaseModel):
    selected_categories: list[str] = Field(default_factory=list)
    public_notice_id: str | None = None


class PairExtractionOut(BaseModel):
    pair_id: str
    exam_uid: str
    extracted_count: int
    labeled_count: int
    selected_categories: list[str]
    questions: list[ExtractedQuestionOut]


@router.post("/upload", response_model=list[StoredPdfDocumentOut], status_code=201)
async def upload_documents(
    files: list[UploadFile] = File(...),
    container: ServiceContainer = Depends(get_container),
) -> list[StoredPdfDocumentOut]:
    loaded = await read_validated_pdf_batch(files, default_filename="documento.pdf")
    try:
        docs = await run_in_threadpool(container.upload_documents.execute, loaded)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [StoredPdfDocumentOut.from_domain(d) for d in docs]


@router.get("", response_model=DocumentVaultListOut)
def list_documents(
    container: ServiceContainer = Depends(get_container),
) -> DocumentVaultListOut:
    snap = container.list_documents.execute()
    return DocumentVaultListOut(
        pairs=[ExamAnswerPairOut.from_domain(p, ex, ak) for p, ex, ak in snap.pairs],
        orphan_exams=[StoredPdfDocumentOut.from_domain(d) for d in snap.orphan_exams],
        orphan_answer_keys=[StoredPdfDocumentOut.from_domain(d) for d in snap.orphan_answer_keys],
        unknown_documents=[StoredPdfDocumentOut.from_domain(d) for d in snap.unknown_documents],
        all_documents=[StoredPdfDocumentOut.from_domain(d) for d in snap.all_documents],
    )


@router.post("/{doc_id}/replace", response_model=StoredPdfDocumentOut)
async def replace_document(
    doc_id: str,
    file: UploadFile = File(...),
    container: ServiceContainer = Depends(get_container),
) -> StoredPdfDocumentOut:
    filename, content = await read_validated_pdf_upload(file, default_filename="documento.pdf")
    try:
        updated = container.replace_document.execute(
            doc_id=doc_id,
            filename=filename,
            raw_bytes=content,
        )
    except ValueError as exc:
        status_code = 404 if "não encontrado" in str(exc).lower() else 400
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return StoredPdfDocumentOut.from_domain(updated)


@router.delete("/{doc_id}")
def delete_document(
    doc_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, bool]:
    deleted = container.delete_document.execute(doc_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Documento não encontrado.")
    return {"deleted": True}


@router.post("/auto-match", response_model=AutoMatchOut)
def auto_match_documents(
    container: ServiceContainer = Depends(get_container),
) -> AutoMatchOut:
    report = container.auto_match_documents.execute()
    return AutoMatchOut(
        created_pairs=[ExamAnswerPairOut.from_domain(p) for p in report.created_pairs],
        remaining_orphan_exams=report.remaining_orphan_exams,
        remaining_orphan_keys=report.remaining_orphan_keys,
    )


@router.post("/pairs", response_model=ExamAnswerPairOut, status_code=201)
def create_pair(
    payload: CreatePairIn,
    container: ServiceContainer = Depends(get_container),
) -> ExamAnswerPairOut:
    try:
        pair = container.manage_pairs.create_pair(
            exam_doc_id=payload.exam_doc_id,
            answer_key_doc_id=payload.answer_key_doc_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return ExamAnswerPairOut.from_domain(pair)


@router.delete("/pairs/{pair_id}")
def delete_pair(
    pair_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, bool]:
    deleted = container.manage_pairs.delete_pair(pair_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Par de documentos não encontrado.")
    return {"deleted": True}


@router.get("/pairs/{pair_id}/categories", response_model=list[ExamCategorySectionOut])
async def inspect_pair_categories(
    pair_id: str,
    force: bool = False,
    container: ServiceContainer = Depends(get_container),
) -> list[ExamCategorySectionOut]:
    try:
        sections = await run_in_threadpool(
            lambda: container.inspect_pair_categories.execute(pair_id, force=force)
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [ExamCategorySectionOut.from_domain(s) for s in sections]


@router.post("/pairs/inspect-pending", response_model=BatchInspectCategoriesOut)
async def inspect_all_pending_categories(
    force: bool = False,
    container: ServiceContainer = Depends(get_container),
) -> BatchInspectCategoriesOut:
    results = await run_in_threadpool(
        lambda: container.inspect_pair_categories.execute_all_pending(force=force)
    )
    return BatchInspectCategoriesOut(
        inspected_count=len(results),
        results={
            pid: [ExamCategorySectionOut.from_domain(s) for s in secs]
            for pid, secs in results.items()
        },
    )


@router.post("/pairs/{pair_id}/extract", response_model=PairExtractionOut)
async def extract_pair(
    pair_id: str,
    payload: ExtractPairIn | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PairExtractionOut:
    body = payload or ExtractPairIn()
    try:
        res = await run_in_threadpool(
            lambda: container.extract_pair_questions.execute(
                pair_id,
                selected_categories=body.selected_categories or None,
                public_notice_id=body.public_notice_id,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PairExtractionOut(
        pair_id=res.pair_id,
        exam_uid=res.exam_uid,
        extracted_count=res.extracted_count,
        labeled_count=res.labeled_count,
        selected_categories=res.selected_categories,
        questions=[ExtractedQuestionOut.from_domain(q) for q in res.questions],
    )
