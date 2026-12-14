# SPDX-License-Identifier: AGPL-3.0-only
"""Resilient batch ingestion use case with per-file error isolation and progress reporting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from src.application.services.batch_ingestion_services import (
    ExamAnswerKeyMatcherService,
    ExamSignature,
    PdfRoleClassifierService,
    extract_all_text,
    extract_first_pages_text,
)
from src.application.use_cases.extraction_use_cases import ExtractExamFromPdfUseCase
from src.application.use_cases.generation_use_cases import IngestKnowledgeSourceUseCase
from src.domain import AnswerKeyEntry, BoardMetadata, IQuestionRepository
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser


@dataclass(frozen=True)
class BatchMatchedPair:
    exam_filename: str
    answer_key_filename: str
    exam_uid: str
    question_count: int
    annulled_count: int
    match_score: float


@dataclass(frozen=True)
class BatchUnmatchedExam:
    exam_filename: str
    exam_uid: str
    question_count: int


@dataclass(frozen=True)
class BatchUnmatchedKey:
    answer_key_filename: str
    entry_count: int
    file_id: str = ""


@dataclass(frozen=True)
class BatchKnowledgeMaterial:
    filename: str
    source_id: str


@dataclass(frozen=True)
class BatchFailedFile:
    filename: str
    reason: str


@dataclass(frozen=True)
class BatchIngestionReport:
    matched_pairs: tuple[BatchMatchedPair, ...]
    unmatched_exams: tuple[BatchUnmatchedExam, ...]
    unmatched_answer_keys: tuple[BatchUnmatchedKey, ...]
    knowledge_materials: tuple[BatchKnowledgeMaterial, ...]
    failed_files: tuple[BatchFailedFile, ...] = ()


ProgressCallback = Callable[[int, int, str, str], None]


class BatchExamIngestionUseCase:
    """Ingests N PDFs with per-file isolation, 3-layer pairing and real-time progress."""

    def __init__(
        self,
        *,
        extract_pdf: ExtractExamFromPdfUseCase,
        answer_key_parser: PdfAnswerKeyParser,
        questions: IQuestionRepository,
        ingest_knowledge: IngestKnowledgeSourceUseCase | None = None,
        classifier: PdfRoleClassifierService | None = None,
        matcher: ExamAnswerKeyMatcherService | None = None,
        on_completed: Callable[[], object] | None = None,
        on_orphan_key: Callable[[str, str, dict[int, AnswerKeyEntry]], None] | None = None,
    ) -> None:
        self._extract_pdf = extract_pdf
        self._ak_parser = answer_key_parser
        self._questions = questions
        self._ingest_knowledge = ingest_knowledge
        self._classifier = classifier or PdfRoleClassifierService()
        self._matcher = matcher or ExamAnswerKeyMatcherService()
        self._on_completed = on_completed
        self._on_orphan_key = on_orphan_key

    def execute(
        self,
        files: list[tuple[str, bytes]],
        *,
        enrich_images_with_llm: bool = False,
        on_progress: ProgressCallback | None = None,
    ) -> BatchIngestionReport:
        exams: list[tuple[str, bytes, ExamSignature]] = []
        keys: list[tuple[str, bytes, ExamSignature, dict[int, AnswerKeyEntry]]] = []
        materials: list[BatchKnowledgeMaterial] = []
        failed_files: list[BatchFailedFile] = []

        total = len(files)
        processed = 0

        for filename, raw_bytes in files:
            if on_progress:
                on_progress(processed, total, filename, "Classificando PDF")
            try:
                sample = extract_first_pages_text(raw_bytes, max_pages=2)
                role = self._classifier.classify(filename, sample)
                if role == "EXAM_BOOKLET":
                    full_text = extract_all_text(raw_bytes)
                    sig = self._classifier.extract_signature(filename, full_text or sample)
                    exams.append((filename, raw_bytes, sig))
                elif role == "ANSWER_KEY":
                    entries = self._ak_parser.parse_pdf_bytes(raw_bytes)
                    sig = self._classifier.extract_signature(
                        filename,
                        sample,
                        question_numbers=frozenset(entries.keys()),
                    )
                    keys.append((filename, raw_bytes, sig, entries))
                else:
                    if self._ingest_knowledge is not None:
                        full_text = extract_all_text(raw_bytes)
                        src = self._ingest_knowledge.execute(
                            title=filename,
                            content=full_text or sample or filename,
                            source_type="pdf",
                        )
                        materials.append(
                            BatchKnowledgeMaterial(filename=filename, source_id=src.id)
                        )
                    processed += 1
                    if on_progress:
                        on_progress(processed, total, filename, "Material indexado")
            except Exception as exc:
                failed_files.append(BatchFailedFile(filename=filename, reason=str(exc)))
                processed += 1
                if on_progress:
                    on_progress(processed, total, filename, "Erro ao ler arquivo")

        key_by_name = {name: (raw, sig, entries) for name, raw, sig, entries in keys}
        matches = self._matcher.match_batch(
            [e[2] for e in exams],
            [k[2] for k in keys],
        )
        used_key_names = {pair[0].filename for pair in matches.values()}

        matched_pairs: list[BatchMatchedPair] = []
        unmatched_exams: list[BatchUnmatchedExam] = []

        for exam_name, exam_bytes, exam_sig in exams:
            if on_progress:
                on_progress(processed, total, exam_name, "Extraindo questões e imagens")
            meta = BoardMetadata(
                board=exam_sig.board,
                year=exam_sig.year,
                organ=exam_sig.organ,
            )
            try:
                matched = matches.get(exam_name)
                if matched is not None:
                    key_sig, score = matched
                    key_bytes, _, _ = key_by_name[key_sig.filename]
                    extracted = self._extract_pdf.execute(
                        exam_pdf_bytes=exam_bytes,
                        metadata=meta,
                        answer_key_pdf_bytes=key_bytes,
                        enrich_images_with_llm=enrich_images_with_llm,
                        exam_filename=exam_name,
                    )
                    exam_uid = extracted[0].exam_uid if extracted else "empty"
                    annulled = sum(1 for q in extracted if q.status == "anulada")
                    matched_pairs.append(
                        BatchMatchedPair(
                            exam_filename=exam_name,
                            answer_key_filename=key_sig.filename,
                            exam_uid=exam_uid,
                            question_count=len(extracted),
                            annulled_count=annulled,
                            match_score=round(score, 2),
                        )
                    )
                else:
                    extracted = self._extract_pdf.execute(
                        exam_pdf_bytes=exam_bytes,
                        metadata=meta,
                        enrich_images_with_llm=enrich_images_with_llm,
                    )
                    exam_uid = extracted[0].exam_uid if extracted else "empty"
                    unmatched_exams.append(
                        BatchUnmatchedExam(
                            exam_filename=exam_name,
                            exam_uid=exam_uid,
                            question_count=len(extracted),
                        )
                    )
            except Exception as exc:
                failed_files.append(BatchFailedFile(filename=exam_name, reason=str(exc)))
            finally:
                processed += 1
                if on_progress:
                    on_progress(processed, total, exam_name, "Concluído")

        # Match leftover answer keys against pending exams already in SQLite
        unmatched_keys: list[BatchUnmatchedKey] = []
        pending_db = self._questions.list_all(status="pendente_gabarito")
        pending_by_exam: dict[str, list[tuple[str, int, ExamSignature]]] = {}
        for q in pending_db:
            q_nums = frozenset(
                item.original_number for item in pending_db if item.exam_uid == q.exam_uid
            )
            sig = ExamSignature(
                filename=q.exam_uid,
                board=q.metadata.board,
                year=q.metadata.year,
                organ=q.metadata.organ,
                exam_type=None,
                tokens=frozenset(),
                is_definitive=False,
                is_preliminar=False,
                question_numbers=q_nums,
            )
            pending_by_exam.setdefault(q.exam_uid, []).append((q.uid, q.original_number, sig))

        for key_name, _raw, key_sig, entries in keys:
            if key_name in used_key_names:
                continue
            if on_progress:
                on_progress(processed, total, key_name, "Pareando gabarito")
            best_exam_uid: str | None = None
            best_score = 0.0
            for exam_uid, q_list in pending_by_exam.items():
                score = self._matcher.score_affinity(q_list[0][2], key_sig)
                if score >= 3.0 and score > best_score:
                    best_score = score
                    best_exam_uid = exam_uid

            if best_exam_uid is not None:
                updated_count = 0
                annulled_count = 0
                for q_uid, orig_num, _ in pending_by_exam.pop(best_exam_uid):
                    entry = entries.get(orig_num)
                    if entry is not None:
                        self._questions.update_answer_key(q_uid, entry)
                        updated_count += 1
                        if entry.status == "anulada":
                            annulled_count += 1
                matched_pairs.append(
                    BatchMatchedPair(
                        exam_filename=f"[SQLite] {best_exam_uid}",
                        answer_key_filename=key_name,
                        exam_uid=best_exam_uid,
                        question_count=updated_count,
                        annulled_count=annulled_count,
                        match_score=round(best_score, 2),
                    )
                )
            else:
                file_id = f"key-{abs(hash(key_name)) % 10**8}"
                if self._on_orphan_key is not None:
                    self._on_orphan_key(file_id, key_name, entries)
                unmatched_keys.append(
                    BatchUnmatchedKey(
                        answer_key_filename=key_name,
                        entry_count=len(entries),
                        file_id=file_id,
                    )
                )
            processed += 1
            if on_progress:
                on_progress(processed, total, key_name, "Concluído")

        if on_progress:
            on_progress(total, total, "", "Finalizando indexação RAG")

        if self._on_completed is not None:
            self._on_completed()

        return BatchIngestionReport(
            matched_pairs=tuple(matched_pairs),
            unmatched_exams=tuple(unmatched_exams),
            unmatched_answer_keys=tuple(unmatched_keys),
            knowledge_materials=tuple(materials),
            failed_files=tuple(failed_files),
        )

    def pair_manual(self, exam_uid: str, entries: dict[int, AnswerKeyEntry]) -> int:
        """Applies answer-key entries to all questions of an existing exam_uid."""
        questions = self._questions.list_all(exam_uid=exam_uid)
        updated = 0
        for q in questions:
            entry = entries.get(q.original_number)
            if entry is not None:
                self._questions.update_answer_key(q.uid, entry)
                updated += 1
        if updated > 0 and self._on_completed is not None:
            self._on_completed()
        return updated
