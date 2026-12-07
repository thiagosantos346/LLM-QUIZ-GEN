# SPDX-License-Identifier: AGPL-3.0-only
"""Domain entities & ports for the decoupled 4-phase PDF Vault & Auto-Matching pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

DocumentKind = Literal["EXAM", "ANSWER_KEY", "UNKNOWN"]
DocumentStatus = Literal["UPLOADED", "PAIRED", "EXTRACTED"]


@dataclass(frozen=True)
class StoredPdfDocument:
    """Cataloged PDF file stored in the vault before any question extraction."""

    id: str
    filename: str
    storage_path: str
    sha256: str
    page_count: int
    detected_kind: DocumentKind
    extracted_header_summary: str
    pair_id: str | None
    status: DocumentStatus
    created_at: str


@dataclass(frozen=True)
class ExamCategorySection:
    """Detected internal exam section with its question number range."""

    name: str
    start_question: int
    end_question: int
    question_count: int


@dataclass(frozen=True)
class ExamAnswerPair:
    """Link between an exam PDF document and an optional answer-key PDF document."""

    id: str
    exam_doc_id: str
    answer_key_doc_id: str | None
    confidence_score: float
    match_reason: str
    is_confirmed: bool
    created_at: str
    inspected_categories: tuple[ExamCategorySection, ...] | None = None
    categories_inspected_at: str | None = None


@dataclass(frozen=True)
class LlmPairSuggestion:
    """Pairing suggestion produced by an LLM analyzing document headers."""

    exam_doc_id: str
    answer_key_doc_id: str
    confidence_score: float
    match_reason: str


class IDocumentVaultRepository(ABC):
    """Persistence port for StoredPdfDocument and ExamAnswerPair."""

    @abstractmethod
    def save_document(self, doc: StoredPdfDocument) -> None: ...

    @abstractmethod
    def find_document(self, doc_id: str) -> StoredPdfDocument | None: ...

    @abstractmethod
    def list_documents(self) -> list[StoredPdfDocument]: ...

    @abstractmethod
    def delete_document(self, doc_id: str) -> bool: ...

    @abstractmethod
    def save_pair(self, pair: ExamAnswerPair) -> None: ...

    @abstractmethod
    def find_pair(self, pair_id: str) -> ExamAnswerPair | None: ...

    @abstractmethod
    def list_pairs(self) -> list[ExamAnswerPair]: ...

    @abstractmethod
    def delete_pair(self, pair_id: str) -> bool: ...


class IDocumentPairingLlmPort(ABC):
    """Port for LLM-assisted matching between orphan exam & answer-key headers."""

    @abstractmethod
    def suggest_pairs(
        self,
        exams: list[StoredPdfDocument],
        answer_keys: list[StoredPdfDocument],
    ) -> list[LlmPairSuggestion]: ...
