# SPDX-License-Identifier: AGPL-3.0-only
"""Extraction endpoints: single PDF, URL, async batch with job progress, and manual pairing."""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import BaseModel

from src.application.services.batch_job_manager import BatchJobState
from src.application.use_cases.batch_ingestion_use_case import BatchIngestionReport
from src.domain import BoardMetadata
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.presentation.api.v1.upload_guards import (
    read_validated_pdf_batch,
    read_validated_pdf_upload,
)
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
    file_id: str = ""


class BatchKnowledgeMaterialOut(BaseModel):
    filename: str
    source_id: str


class BatchFailedFileOut(BaseModel):
    filename: str
    reason: str


class BatchIngestionReportOut(BaseModel):
    matched_pairs: list[BatchMatchedPairOut]
    unmatched_exams: list[BatchUnmatchedExamOut]
    unmatched_answer_keys: list[BatchUnmatchedKeyOut]
    knowledge_materials: list[BatchKnowledgeMaterialOut]
    failed_files: list[BatchFailedFileOut]

    @classmethod
    def from_domain(cls, report: BatchIngestionReport) -> BatchIngestionReportOut:
        return cls(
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
                    file_id=k.file_id,
                )
                for k in report.unmatched_answer_keys
            ],
            knowledge_materials=[
                BatchKnowledgeMaterialOut(filename=m.filename, source_id=m.source_id)
                for m in report.knowledge_materials
            ],
            failed_files=[
                BatchFailedFileOut(filename=f.filename, reason=f.reason)
                for f in report.failed_files
            ],
        )


class BatchJobAcceptedOut(BaseModel):
    job_id: str
    total_files: int


class BatchJobStatusOut(BaseModel):
    job_id: str
    status: str
    total_files: int
    processed_files: int
    current_file: str
    current_step: str
    progress_percent: int
    report: BatchIngestionReportOut | None = None
    error: str | None = None

    @classmethod
    def from_state(cls, state: BatchJobState) -> BatchJobStatusOut:
        return cls(
            job_id=state.job_id,
            status=state.status,
            total_files=state.total_files,
            processed_files=state.processed_files,
            current_file=state.current_file,
            current_step=state.current_step,
            progress_percent=state.progress_percent,
            report=BatchIngestionReportOut.from_domain(state.report) if state.report else None,
            error=state.error,
        )


class OrphanKeyOut(BaseModel):
    file_id: str
    filename: str
    entry_count: int


class ManualPairRequest(BaseModel):
    exam_uid: str
    answer_key_file_id: str | None = None
    answer_key_text: str | None = None


class ManualPairResponse(BaseModel):
    exam_uid: str
    updated_count: int


@router.post("/batch", response_model=BatchJobAcceptedOut, status_code=202)
async def extract_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    enrich_images_with_llm: bool = Form(default=False),
    container: ServiceContainer = Depends(get_container),
) -> BatchJobAcceptedOut:
    if not files:
        raise HTTPException(status_code=400, detail="Envie ao menos um arquivo PDF.")
    loaded = await read_validated_pdf_batch(
        files,
        default_filename="arquivo.pdf",
        require_pdf_magic=False,
    )

    job = container.job_manager.create_job(total_files=len(loaded))
    background_tasks.add_task(
        container.job_manager.run_job,
        job.job_id,
        container.batch_ingest,
        loaded,
        enrich_images_with_llm=enrich_images_with_llm,
    )
    return BatchJobAcceptedOut(job_id=job.job_id, total_files=len(loaded))


@router.get("/jobs/{job_id}", response_model=BatchJobStatusOut)
async def get_batch_job(
    job_id: str,
    container: ServiceContainer = Depends(get_container),
) -> BatchJobStatusOut:
    state = container.job_manager.get_job(job_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Job não encontrado.")
    return BatchJobStatusOut.from_state(state)


@router.get("/orphan-keys", response_model=list[OrphanKeyOut])
def list_orphan_keys(
    container: ServiceContainer = Depends(get_container),
) -> list[OrphanKeyOut]:
    return [
        OrphanKeyOut(file_id=k.file_id, filename=k.filename, entry_count=len(k.entries))
        for k in container.job_manager.list_orphan_keys()
    ]


@router.post("/pair", response_model=ManualPairResponse)
def pair_exam_manually(
    payload: ManualPairRequest,
    container: ServiceContainer = Depends(get_container),
) -> ManualPairResponse:
    entries = None
    if payload.answer_key_file_id:
        orphan = container.job_manager.get_orphan_key(payload.answer_key_file_id)
        if orphan is None:
            raise HTTPException(status_code=404, detail="Gabarito órfão não encontrado.")
        entries = orphan.entries
        container.job_manager.remove_orphan_key(payload.answer_key_file_id)
    elif payload.answer_key_text and payload.answer_key_text.strip():
        entries = PdfAnswerKeyParser().parse(payload.answer_key_text)
    else:
        raise HTTPException(
            status_code=422,
            detail="Informe answer_key_file_id ou answer_key_text.",
        )

    updated = container.batch_ingest.pair_manual(payload.exam_uid, entries)
    if updated == 0:
        raise HTTPException(
            status_code=404,
            detail="Nenhuma questão correspondente encontrada para o exam_uid informado.",
        )
    return ManualPairResponse(exam_uid=payload.exam_uid, updated_count=updated)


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
    _, exam_bytes = await read_validated_pdf_upload(
        exam_pdf,
        default_filename="prova.pdf",
        require_pdf_magic=True,
    )
    ak_bytes: bytes | None = None
    if answer_key_pdf is not None:
        _, ak_bytes = await read_validated_pdf_upload(
            answer_key_pdf,
            default_filename="gabarito.pdf",
            require_pdf_magic=True,
        )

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
    try:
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
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    exam_uid = questions[0].exam_uid if questions else "empty"
    return ExtractionResponse(
        exam_uid=exam_uid,
        question_count=len(questions),
        questions=[ExtractedQuestionOut.from_domain(q) for q in questions],
    )
