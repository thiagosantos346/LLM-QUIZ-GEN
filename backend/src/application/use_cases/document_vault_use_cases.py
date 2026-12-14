# SPDX-License-Identifier: AGPL-3.0-only
"""Use cases for Phases 1, 2 & 3: PDF Vault, LLM Auto-Match, Category Inspection & RAG Labeling."""

from __future__ import annotations

import contextlib
import hashlib
import re
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pymupdf

from src.application.services.batch_ingestion_services import (
    ExamAnswerKeyMatcherService,
    ExamSignature,
    PdfRoleClassifierService,
)
from src.application.strategies.question_segmenter import GenericExamParserStrategy
from src.application.use_cases.rag_use_cases import (
    IndexQuestionsForRagUseCase,
    MapSyllabusToQuestionsUseCase,
)
from src.domain import (
    BoardMetadata,
    DocumentKind,
    DocumentStatus,
    ExamAnswerPair,
    ExamCategorySection,
    ExtractedQuestion,
    IDocumentPairingLlmPort,
    IDocumentParserPort,
    IDocumentVaultRepository,
    IQuestionRepository,
    StoredPdfDocument,
    SyllabusTopicQuery,
)
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

_SECTION_HEADING_RE = re.compile(
    r"^(?:CONHECIMENTOS\s+(?:GERAIS|B[ÁA]SICOS|ESPEC[ÍI]FICOS)(?:\s*[-–:]\s*.*)?|"
    r"L[ÍI]NGUA\s+PORTUGUESA|RACIOC[ÍI]NIO\s+L[ÓO]GICO(?:\s+E\s+MATEM[ÁA]TICO)?|"
    r"MATEM[ÁA]TICA(?:\s+FINANCEIRA)?|DIREITO\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ\s]{3,40}|"
    r"CONTROLE\s+EXTERNO|AUDITORIA(?:\s+GOVERNAMENTAL)?|"
    r"ADMINISTRA[ÇC][ÃA]O\s+(?:P[ÚU]BLICA|FINANCEIRA|GERAL)|"
    r"CONTABILIDADE(?:\s+P[ÚU]BLICA|\s+GERAL)?|"
    r"TECNOLOGIA\s+DA\s+INFORMA[ÇC][ÃA]O|ENGENHARIA\s+DE\s+SOFTWARE|"
    r"BANCO\s+DE\s+DADOS|SEGURAN[ÇC]A\s+DA\s+INFORMA[ÇC][ÃA]O|"
    r"REDES\s+DE\s+COMPUTADORES|GOVERNAN[ÇC]A\s+DE\s+TI|"
    r"LEGISLA[ÇC][ÃA]O(?:\s+ESPEC[ÍI]FICA|\s+INSTITUCIONAL)?|INFORM[ÁA]TICA)$",
    re.IGNORECASE,
)

_Q_NUM_RE = re.compile(
    r"^\s*(?:(?:QUEST[ÃA]O|Quest[ãa]o)\s*0*(\d{1,3})\b|"
    r"0*(\d{1,3})\s*[\.\-–]\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ]|"
    r"0*(\d{1,3})\s*$)"
)


def _extract_fast_pages_text(raw_bytes: bytes) -> list[str]:
    """Fast text-only extraction for category inspection (skips image/drawing rendering)."""
    doc: Any = pymupdf.open(stream=raw_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        pages_text: list[str] = []
        for page in doc:
            raw = str(page.get_text("text") or "")
            cleaned = "\n".join(
                ln
                for ln in raw.splitlines()
                if "pcimarkpci" not in ln.lower() and "www.pciconcursos" not in ln.lower()
            )
            pages_text.append(cleaned)
        return pages_text
    finally:
        doc.close()


def _safe_filename(filename: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name).strip("_")
    return clean or "documento.pdf"


def _inspect_pdf_metadata(pdf_bytes: bytes) -> tuple[int, str]:
    """Reads only page count and cleaned header text from pages 1-2 (~1500 chars)."""
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        page_count = len(doc)
        parts: list[str] = []
        for idx in range(min(2, page_count)):
            raw = str(doc[idx].get_text("text") or "")
            cleaned_lines = [
                ln.strip()
                for ln in raw.splitlines()
                if ln.strip()
                and "pcimarkpci" not in ln.lower()
                and "www.pciconcursos" not in ln.lower()
            ]
            if cleaned_lines:
                parts.append("\n".join(cleaned_lines))
        summary = "\n".join(parts).strip()[:1500]
        return page_count, summary
    finally:
        doc.close()


def _map_role_to_kind(role: str) -> DocumentKind:
    if role == "EXAM_BOOKLET":
        return "EXAM"
    if role == "ANSWER_KEY":
        return "ANSWER_KEY"
    return "UNKNOWN"


def _flatten_notice_topics(
    nodes: list[dict[str, Any]], parent_title: str = ""
) -> list[SyllabusTopicQuery]:
    topics: list[SyllabusTopicQuery] = []
    for node in nodes:
        tid = str(node.get("id", "")).strip()
        title = str(node.get("title", "")).strip()
        children = node.get("children") or []
        if tid and title:
            topics.append(
                SyllabusTopicQuery(
                    topic_id=tid,
                    title=title,
                    parent_axis=parent_title or title,
                )
            )
        if isinstance(children, list) and children:
            topics.extend(_flatten_notice_topics(children, parent_title=parent_title or title))
    return topics


@dataclass(frozen=True)
class DocumentVaultSnapshot:
    pairs: list[tuple[ExamAnswerPair, StoredPdfDocument, StoredPdfDocument | None]]
    orphan_exams: list[StoredPdfDocument]
    orphan_answer_keys: list[StoredPdfDocument]
    unknown_documents: list[StoredPdfDocument]
    all_documents: list[StoredPdfDocument]


@dataclass(frozen=True)
class AutoMatchReport:
    created_pairs: list[ExamAnswerPair]
    remaining_orphan_exams: int
    remaining_orphan_keys: int


@dataclass(frozen=True)
class PairExtractionResult:
    pair_id: str
    exam_uid: str
    extracted_count: int
    labeled_count: int
    selected_categories: list[str]
    questions: list[ExtractedQuestion]


class UploadDocumentsUseCase:
    """Phase 1: Pure upload & cataloging of PDFs without extracting questions."""

    def __init__(
        self,
        repo: IDocumentVaultRepository,
        storage_dir: Path,
        classifier: PdfRoleClassifierService | None = None,
    ) -> None:
        self._repo = repo
        self._storage_dir = storage_dir
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._classifier = classifier or PdfRoleClassifierService()

    def execute(self, files: list[tuple[str, bytes]]) -> list[StoredPdfDocument]:
        if not files:
            raise ValueError("Envie ao menos um arquivo PDF.")
        cataloged: list[StoredPdfDocument] = []
        now = datetime.now(UTC).isoformat()
        for filename, raw_bytes in files:
            if not raw_bytes:
                raise ValueError(f"Arquivo vazio: {filename}")
            doc_id = f"doc-{uuid.uuid4().hex[:10]}"
            safe_name = _safe_filename(filename)
            dest = self._storage_dir / f"{doc_id}_{safe_name}"
            dest.write_bytes(raw_bytes)
            sha256 = hashlib.sha256(raw_bytes).hexdigest()
            page_count, header_summary = _inspect_pdf_metadata(raw_bytes)
            role = self._classifier.classify(filename, header_summary)
            doc = StoredPdfDocument(
                id=doc_id,
                filename=filename,
                storage_path=str(dest),
                sha256=sha256,
                page_count=page_count,
                detected_kind=_map_role_to_kind(role),
                extracted_header_summary=header_summary,
                pair_id=None,
                status="UPLOADED",
                created_at=now,
            )
            self._repo.save_document(doc)
            cataloged.append(doc)
        return cataloged


class ListDocumentsUseCase:
    """Phase 1: Lists all cataloged PDFs separated into pairs, orphan exams and orphan keys."""

    def __init__(self, repo: IDocumentVaultRepository) -> None:
        self._repo = repo

    def execute(self) -> DocumentVaultSnapshot:
        docs = self._repo.list_documents()
        doc_by_id = {d.id: d for d in docs}
        pairs_raw = self._repo.list_pairs()

        pairs_resolved: list[
            tuple[ExamAnswerPair, StoredPdfDocument, StoredPdfDocument | None]
        ] = []
        for pair in pairs_raw:
            ex = doc_by_id.get(pair.exam_doc_id)
            if ex is None:
                continue
            ak = doc_by_id.get(pair.answer_key_doc_id) if pair.answer_key_doc_id else None
            pairs_resolved.append((pair, ex, ak))

        orphan_exams = [d for d in docs if d.pair_id is None and d.detected_kind == "EXAM"]
        orphan_keys = [d for d in docs if d.pair_id is None and d.detected_kind == "ANSWER_KEY"]
        unknown_docs = [d for d in docs if d.pair_id is None and d.detected_kind == "UNKNOWN"]
        return DocumentVaultSnapshot(
            pairs=pairs_resolved,
            orphan_exams=orphan_exams,
            orphan_answer_keys=orphan_keys,
            unknown_documents=unknown_docs,
            all_documents=docs,
        )


class ReplaceDocumentUseCase:
    """Phase 1: Replaces the binary file of an existing document preserving its pair link."""

    def __init__(
        self,
        repo: IDocumentVaultRepository,
        storage_dir: Path,
        classifier: PdfRoleClassifierService | None = None,
    ) -> None:
        self._repo = repo
        self._storage_dir = storage_dir
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._classifier = classifier or PdfRoleClassifierService()

    def execute(self, doc_id: str, filename: str, raw_bytes: bytes) -> StoredPdfDocument:
        existing = self._repo.find_document(doc_id)
        if existing is None:
            raise ValueError("Documento não encontrado.")
        if not raw_bytes:
            raise ValueError("Arquivo substituto não pode ser vazio.")

        old_path = Path(existing.storage_path)
        if old_path.exists():
            old_path.unlink(missing_ok=True)

        safe_name = _safe_filename(filename)
        new_path = self._storage_dir / f"{doc_id}_{safe_name}"
        new_path.write_bytes(raw_bytes)
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        page_count, header_summary = _inspect_pdf_metadata(raw_bytes)
        role = self._classifier.classify(filename, header_summary)
        new_status: DocumentStatus = "PAIRED" if existing.pair_id else "UPLOADED"

        updated = replace(
            existing,
            filename=filename,
            storage_path=str(new_path),
            sha256=sha256,
            page_count=page_count,
            detected_kind=_map_role_to_kind(role),
            extracted_header_summary=header_summary,
            status=new_status,
        )
        self._repo.save_document(updated)
        if existing.pair_id:
            pair = self._repo.find_pair(existing.pair_id)
            if pair is not None and pair.categories_inspected_at is not None:
                self._repo.save_pair(
                    replace(pair, inspected_categories=None, categories_inspected_at=None)
                )
        return updated


class DeleteDocumentUseCase:
    """Phase 1: Deletes a single PDF document, dissolving its pair if present."""

    def __init__(self, repo: IDocumentVaultRepository) -> None:
        self._repo = repo

    def execute(self, doc_id: str) -> bool:
        existing = self._repo.find_document(doc_id)
        if existing is None:
            return False
        if existing.pair_id:
            pair = self._repo.find_pair(existing.pair_id)
            if pair is not None:
                other_id = (
                    pair.answer_key_doc_id if pair.exam_doc_id == doc_id else pair.exam_doc_id
                )
                if other_id:
                    other = self._repo.find_document(other_id)
                    if other is not None:
                        self._repo.save_document(replace(other, pair_id=None, status="UPLOADED"))
                self._repo.delete_pair(pair.id)
        Path(existing.storage_path).unlink(missing_ok=True)
        return self._repo.delete_document(doc_id)


class AutoMatchDocumentsUseCase:
    """Phase 2: Matches orphan exams & answer keys combining deterministic heuristics + LLM."""

    def __init__(
        self,
        repo: IDocumentVaultRepository,
        llm_matcher: IDocumentPairingLlmPort | None = None,
        classifier: PdfRoleClassifierService | None = None,
        heuristic_matcher: ExamAnswerKeyMatcherService | None = None,
    ) -> None:
        self._repo = repo
        self._llm = llm_matcher
        self._classifier = classifier or PdfRoleClassifierService()
        self._heuristic = heuristic_matcher or ExamAnswerKeyMatcherService()

    def execute(self, *, rematch_unconfirmed: bool = True) -> AutoMatchReport:
        if rematch_unconfirmed:
            docs_by_id = {d.id: d for d in self._repo.list_documents()}
            for existing_pair in self._repo.list_pairs():
                if existing_pair.is_confirmed:
                    continue
                ex_doc = docs_by_id.get(existing_pair.exam_doc_id)
                ak_doc = (
                    docs_by_id.get(existing_pair.answer_key_doc_id)
                    if existing_pair.answer_key_doc_id
                    else None
                )
                if (ex_doc and ex_doc.status == "EXTRACTED") or (
                    ak_doc and ak_doc.status == "EXTRACTED"
                ):
                    continue
                for doc in (ex_doc, ak_doc):
                    if doc is not None:
                        self._repo.save_document(replace(doc, pair_id=None, status="UPLOADED"))
                self._repo.delete_pair(existing_pair.id)

        # Re-classify unmatched documents with the latest classifier rules
        refreshed_docs: list[StoredPdfDocument] = []
        for doc in self._repo.list_documents():
            if doc.pair_id is None:
                new_kind = _map_role_to_kind(
                    self._classifier.classify(doc.filename, doc.extracted_header_summary)
                )
                if new_kind != doc.detected_kind:
                    doc = replace(doc, detected_kind=new_kind)
                    self._repo.save_document(doc)
            refreshed_docs.append(doc)

        orphan_exams = [
            d for d in refreshed_docs if d.pair_id is None and d.detected_kind == "EXAM"
        ]
        orphan_keys = [
            d for d in refreshed_docs if d.pair_id is None and d.detected_kind == "ANSWER_KEY"
        ]

        if not orphan_exams or not orphan_keys:
            return AutoMatchReport(
                created_pairs=[],
                remaining_orphan_exams=len(orphan_exams),
                remaining_orphan_keys=len(orphan_keys),
            )

        # 1. Heuristic affinity table (keep unclamped raw score for accurate ranking!)
        exam_sigs: dict[str, ExamSignature] = {
            e.id: self._classifier.extract_signature(e.filename, e.extracted_header_summary)
            for e in orphan_exams
        }
        key_sigs: dict[str, ExamSignature] = {
            k.id: self._classifier.extract_signature(k.filename, k.extracted_header_summary)
            for k in orphan_keys
        }

        # (exam_id, key_id) -> (raw_rank_score, display_confidence, reason)
        candidates: dict[tuple[str, str], tuple[float, float, str]] = {}
        exact_matched_exams: set[str] = set()
        exact_matched_keys: set[str] = set()

        for ex in orphan_exams:
            for key in orphan_keys:
                h_score = self._heuristic.score_affinity(exam_sigs[ex.id], key_sigs[key.id])
                if h_score >= 40.0:
                    norm_conf = 0.99 if h_score >= 50.0 else 0.96
                    label = (
                        "Slug de concurso idêntico"
                        if h_score >= 50.0
                        else "Nome-base idêntico"
                    )
                    candidates[(ex.id, key.id)] = (
                        h_score,
                        norm_conf,
                        f"{label} (afinidade {h_score:.1f})",
                    )
                    exact_matched_exams.add(ex.id)
                    exact_matched_keys.add(key.id)
                elif h_score >= 4.0:
                    norm_conf = min(0.94, round(0.45 + (h_score / 30.0), 2))
                    candidates[(ex.id, key.id)] = (
                        h_score,
                        norm_conf,
                        f"Heurística determinística (afinidade {h_score:.1f})",
                    )

        # 2. LLM-assisted header matching ONLY for ambiguous/unslugged orphans
        if self._llm is not None:
            llm_exams = [e for e in orphan_exams if e.id not in exact_matched_exams]
            llm_keys = [k for k in orphan_keys if k.id not in exact_matched_keys]
            if llm_exams and llm_keys:
                for suggestion in self._llm.suggest_pairs(llm_exams, llm_keys):
                    if suggestion.confidence_score < 0.65:
                        continue
                    pair_key = (suggestion.exam_doc_id, suggestion.answer_key_doc_id)
                    if pair_key in candidates:
                        prev_raw, prev_conf, prev_reason = candidates[pair_key]
                        boosted = min(
                            1.0, round(max(prev_conf, suggestion.confidence_score) + 0.05, 2)
                        )
                        candidates[pair_key] = (
                            prev_raw + 3.0,
                            boosted,
                            f"Consenso Heurística + LLM: {suggestion.match_reason} ({prev_reason})",
                        )
                    else:
                        candidates[pair_key] = (
                            suggestion.confidence_score * 15.0,
                            round(suggestion.confidence_score, 2),
                            f"LLM: {suggestion.match_reason}",
                        )

        # 3. Greedy 1:1 assignment by UNCLAMPED raw_rank_score (then confidence)
        ranked = sorted(
            candidates.items(), key=lambda item: (item[1][0], item[1][1]), reverse=True
        )
        used_exams: set[str] = set()
        used_keys: set[str] = set()
        exam_by_id = {e.id: e for e in orphan_exams}
        key_by_id = {k.id: k for k in orphan_keys}
        created: list[ExamAnswerPair] = []
        now = datetime.now(UTC).isoformat()

        for (ex_id, ak_id), (_raw, conf, reason) in ranked:
            if ex_id in used_exams or ak_id in used_keys:
                continue
            used_exams.add(ex_id)
            used_keys.add(ak_id)
            pair_id = f"pair-{uuid.uuid4().hex[:10]}"
            pair = ExamAnswerPair(
                id=pair_id,
                exam_doc_id=ex_id,
                answer_key_doc_id=ak_id,
                confidence_score=conf,
                match_reason=reason,
                is_confirmed=False,
                created_at=now,
            )
            self._repo.save_pair(pair)
            self._repo.save_document(replace(exam_by_id[ex_id], pair_id=pair_id, status="PAIRED"))
            self._repo.save_document(replace(key_by_id[ak_id], pair_id=pair_id, status="PAIRED"))
            created.append(pair)

        return AutoMatchReport(
            created_pairs=created,
            remaining_orphan_exams=len(orphan_exams) - len(used_exams),
            remaining_orphan_keys=len(orphan_keys) - len(used_keys),
        )


class ManageDocumentPairsUseCase:
    """Phase 2: Manual pairing (including exam-only without answer key) and unpairing."""

    def __init__(self, repo: IDocumentVaultRepository) -> None:
        self._repo = repo

    def create_pair(
        self,
        exam_doc_id: str,
        answer_key_doc_id: str | None = None,
    ) -> ExamAnswerPair:
        exam_doc = self._repo.find_document(exam_doc_id)
        if exam_doc is None:
            raise ValueError("Documento da prova não encontrado.")

        key_doc: StoredPdfDocument | None = None
        if answer_key_doc_id:
            key_doc = self._repo.find_document(answer_key_doc_id)
            if key_doc is None:
                raise ValueError("Documento do gabarito não encontrado.")

        # Dissolve any previous pair involving these docs
        for doc in [d for d in (exam_doc, key_doc) if d is not None and d.pair_id]:
            if doc.pair_id:
                self.delete_pair(doc.pair_id)

        pair_id = f"pair-{uuid.uuid4().hex[:10]}"
        reason = (
            "Pareamento manual confirmado pelo usuário"
            if key_doc is not None
            else "Extração manual sem gabarito"
        )
        pair = ExamAnswerPair(
            id=pair_id,
            exam_doc_id=exam_doc.id,
            answer_key_doc_id=key_doc.id if key_doc else None,
            confidence_score=1.0,
            match_reason=reason,
            is_confirmed=True,
            created_at=datetime.now(UTC).isoformat(),
        )
        self._repo.save_pair(pair)
        self._repo.save_document(replace(exam_doc, pair_id=pair_id, status="PAIRED"))
        if key_doc is not None:
            self._repo.save_document(replace(key_doc, pair_id=pair_id, status="PAIRED"))
        return pair

    def delete_pair(self, pair_id: str) -> bool:
        pair = self._repo.find_pair(pair_id)
        if pair is None:
            return False
        for doc_id in (pair.exam_doc_id, pair.answer_key_doc_id):
            if not doc_id:
                continue
            doc = self._repo.find_document(doc_id)
            if doc is not None:
                self._repo.save_document(replace(doc, pair_id=None, status="UPLOADED"))
        return self._repo.delete_pair(pair_id)


class InspectPairCategoriesUseCase:
    """Phase 3: Detects internal exam categories/sections and their question ranges."""

    def __init__(
        self,
        repo: IDocumentVaultRepository,
        pdf_parser: IDocumentParserPort,
        assets_dir: Path,
    ) -> None:
        self._repo = repo
        self._pdf_parser = pdf_parser
        self._assets_dir = assets_dir
        self._segmenter = GenericExamParserStrategy()

    def execute(self, pair_id: str, *, force: bool = False) -> list[ExamCategorySection]:
        pair = self._repo.find_pair(pair_id)
        if pair is None:
            raise ValueError("Par de documentos não encontrado.")
        if (
            not force
            and pair.categories_inspected_at is not None
            and pair.inspected_categories is not None
        ):
            return list(pair.inspected_categories)
        exam_doc = self._repo.find_document(pair.exam_doc_id)
        if exam_doc is None or not Path(exam_doc.storage_path).exists():
            raise ValueError("Arquivo PDF da prova não encontrado no cofre.")

        raw_bytes = Path(exam_doc.storage_path).read_bytes()
        pages_text = _extract_fast_pages_text(raw_bytes)

        sections_map: dict[str, list[int]] = {}
        section_order: list[str] = []
        current_section = "Prova Completa"

        for page_text in pages_text:
            for raw_line in page_text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if len(line) <= 70 and _SECTION_HEADING_RE.match(line):
                    normalized_name = " ".join(line.split()).title()
                    current_section = normalized_name
                    if current_section not in sections_map:
                        sections_map[current_section] = []
                        section_order.append(current_section)
                    continue
                q_m = _Q_NUM_RE.match(line)
                if q_m:
                    qnum = int(q_m.group(1) or q_m.group(2) or q_m.group(3))
                    if 1 <= qnum <= 150:
                        if current_section not in sections_map:
                            sections_map[current_section] = []
                            section_order.append(current_section)
                        if qnum not in sections_map[current_section]:
                            sections_map[current_section].append(qnum)

        categories: list[ExamCategorySection] = []
        for name in section_order:
            nums = sorted(sections_map[name])
            if not nums:
                continue
            categories.append(
                ExamCategorySection(
                    name=name,
                    start_question=nums[0],
                    end_question=nums[-1],
                    question_count=len(nums),
                )
            )

        if not categories:
            # Lightweight fallback: try full parser only when text-only found nothing
            # and PDF is not a heavy vector/image scan.
            pages = self._pdf_parser.parse_pdf(raw_bytes, f"preview-{pair_id}", self._assets_dir)
            segmented = self._segmenter.segment(
                pages, f"preview-{pair_id}", BoardMetadata(board="Desconhecida")
            )
            if segmented:
                nums = sorted(q.original_number for q in segmented)
                categories.append(
                    ExamCategorySection(
                        name="Prova Completa",
                        start_question=nums[0],
                        end_question=nums[-1],
                        question_count=len(nums),
                    )
                )

        updated_pair = replace(
            pair,
            inspected_categories=tuple(categories),
            categories_inspected_at=datetime.now(UTC).isoformat(),
        )
        self._repo.save_pair(updated_pair)
        return categories

    def execute_all_pending(self, *, force: bool = False) -> dict[str, list[ExamCategorySection]]:
        results: dict[str, list[ExamCategorySection]] = {}
        for pair in self._repo.list_pairs():
            if not force and pair.categories_inspected_at is not None:
                continue
            try:
                results[pair.id] = self.execute(pair.id, force=force)
            except ValueError:
                continue
        return results


_RAG_BG_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rag-index")


class ExtractPairQuestionsUseCase:
    """Phase 3: Selective extraction by category + 1:1 answer key + RAG syllabus labeling."""

    def __init__(
        self,
        repo: IDocumentVaultRepository,
        pdf_parser: IDocumentParserPort,
        answer_key_parser: PdfAnswerKeyParser,
        questions_repo: IQuestionRepository,
        notices_repo: SqlitePublicNoticeRepository,
        rag_index: IndexQuestionsForRagUseCase,
        rag_match: MapSyllabusToQuestionsUseCase,
        assets_dir: Path,
        classifier: PdfRoleClassifierService | None = None,
        on_extracted: Callable[[], object] | None = None,
    ) -> None:
        self._repo = repo
        self._pdf_parser = pdf_parser
        self._ak_parser = answer_key_parser
        self._questions = questions_repo
        self._notices = notices_repo
        self._rag_index = rag_index
        self._rag_match = rag_match
        self._assets_dir = assets_dir
        self._classifier = classifier or PdfRoleClassifierService()
        self._segmenter = GenericExamParserStrategy()
        self._inspect = InspectPairCategoriesUseCase(repo, pdf_parser, assets_dir)
        self._on_extracted = on_extracted

    def execute(
        self,
        pair_id: str,
        *,
        selected_categories: list[str] | None = None,
        public_notice_id: str | None = None,
    ) -> PairExtractionResult:
        pair = self._repo.find_pair(pair_id)
        if pair is None:
            raise ValueError("Par de documentos não encontrado.")
        exam_doc = self._repo.find_document(pair.exam_doc_id)
        if exam_doc is None or not Path(exam_doc.storage_path).exists():
            raise ValueError("Arquivo PDF da prova não encontrado no cofre.")

        exam_bytes = Path(exam_doc.storage_path).read_bytes()
        sig = self._classifier.extract_signature(
            exam_doc.filename, exam_doc.extracted_header_summary
        )

        answer_key = None
        key_doc: StoredPdfDocument | None = None
        key_sig = None
        if pair.answer_key_doc_id:
            key_doc = self._repo.find_document(pair.answer_key_doc_id)
            if key_doc is not None and Path(key_doc.storage_path).exists():
                key_sig = self._classifier.extract_signature(
                    key_doc.filename, key_doc.extracted_header_summary
                )

        resolved_board = (
            sig.board
            if sig.board != "Desconhecida"
            else (key_sig.board if key_sig and key_sig.board != "Desconhecida" else sig.board)
        )
        resolved_year = sig.year or (key_sig.year if key_sig else None)
        resolved_organ = sig.organ or (key_sig.organ if key_sig else None)
        metadata = BoardMetadata(board=resolved_board, year=resolved_year, organ=resolved_organ)

        if key_doc is not None and Path(key_doc.storage_path).exists():
            is_ceb = "cebraspe" in resolved_board.lower() or "cespe" in resolved_board.lower()
            # Read full page 1 text so footer identifiers like "Caderno de Prova 'H08', Tipo 004"
            # (past the 1500-char header summary) are always visible to the answer-key matcher.
            cover_text = exam_doc.extracted_header_summary
            with contextlib.suppress(Exception):
                ex_pdf: Any = pymupdf.open(stream=exam_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
                try:
                    if len(ex_pdf) > 0:
                        cover_text = str(ex_pdf[0].get_text("text") or "") or cover_text
                finally:
                    ex_pdf.close()
            answer_key = self._ak_parser.parse_pdf_bytes(
                Path(key_doc.storage_path).read_bytes(),
                exam_filename=exam_doc.filename,
                exam_header=cover_text,
                is_cebraspe=True if is_ceb else None,
            )

        categories = self._inspect.execute(pair_id)
        allowed_numbers: set[int] | None = None
        chosen_names: list[str] = []
        if selected_categories:
            wanted = {c.strip().lower() for c in selected_categories if c.strip()}
            allowed_numbers = set()
            for cat in categories:
                if cat.name.lower() in wanted:
                    chosen_names.append(cat.name)
                    for n in range(cat.start_question, cat.end_question + 1):
                        allowed_numbers.add(n)

        exam_uid = f"exam-{exam_doc.sha256[:8]}"
        # Remove any stale PNG captures from prior parser versions before re-extracting
        if self._assets_dir.exists():
            for stale in self._assets_dir.glob(f"{exam_uid}_*.png"):
                stale.unlink(missing_ok=True)
        pages = self._pdf_parser.parse_pdf(exam_bytes, exam_uid, self._assets_dir)
        segmented = self._segmenter.segment(
            pages=pages,
            exam_uid=exam_uid,
            metadata=metadata,
            answer_key=answer_key,
        )

        # Attach category name as initial discipline & filter by selected_categories
        cat_by_num: dict[int, str] = {}
        for cat in categories:
            for n in range(cat.start_question, cat.end_question + 1):
                cat_by_num.setdefault(n, cat.name)

        filtered: list[ExtractedQuestion] = []
        for q in segmented:
            if allowed_numbers is not None and q.original_number not in allowed_numbers:
                continue
            filtered.append(
                replace(
                    q,
                    discipline=cat_by_num.get(q.original_number, q.discipline),
                    review_status="APPROVED",
                )
            )

        self._questions.save_many(filtered)
        self._rag_index.warm_lexical_index()
        if filtered:
            _RAG_BG_EXECUTOR.submit(self._index_subset_bg, list(filtered))

        # RAG syllabus labeling against selected or active PublicNotice
        labeled_count = 0
        target_notice = self._resolve_notice(public_notice_id)
        if target_notice is not None and filtered:
            topics = _flatten_notice_topics(target_notice.get("extracted_nodes", []))
            if topics:
                try:
                    matches = self._rag_match.execute(topics=topics)
                except Exception:
                    matches = []
                match_by_uid = {m.question_uid: m for m in matches}
                updated_labeled: list[ExtractedQuestion] = []
                for q in filtered:
                    m = match_by_uid.get(q.uid)
                    if m is not None and m.matched_topics:
                        top_topic = m.matched_topics[0]
                        updated_labeled.append(
                            replace(
                                q,
                                edital_topic_id=top_topic.topic_id,
                                discipline=top_topic.title,
                                adherence_score=round(m.overall_score, 4),
                            )
                        )
                        labeled_count += 1
                    else:
                        updated_labeled.append(q)
                filtered = updated_labeled
                self._questions.save_many(filtered)

        self._repo.save_document(replace(exam_doc, status="EXTRACTED"))
        if key_doc is not None:
            self._repo.save_document(replace(key_doc, status="EXTRACTED"))
        if self._on_extracted is not None:
            self._on_extracted()

        return PairExtractionResult(
            pair_id=pair_id,
            exam_uid=exam_uid,
            extracted_count=len(filtered),
            labeled_count=labeled_count,
            selected_categories=chosen_names or [c.name for c in categories],
            questions=filtered,
        )

    def _index_subset_bg(self, questions: list[ExtractedQuestion]) -> None:
        with contextlib.suppress(Exception):
            self._rag_index.index_subset(questions)

    def _resolve_notice(self, public_notice_id: str | None) -> dict[str, Any] | None:
        notices = self._notices.list_all()
        if not notices:
            return None
        if public_notice_id:
            for n in notices:
                if n.get("id") == public_notice_id:
                    return n
        return notices[0]
