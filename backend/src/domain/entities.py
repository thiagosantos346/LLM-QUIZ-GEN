# SPDX-License-Identifier: AGPL-3.0-only
"""Domain Entities (pure Python, zero framework dependencies)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal
from urllib.parse import urlparse

from src.domain.value_objects import (
    AlternativeMap,
    AssetReference,
    BoardMetadata,
    LatexText,
    TopicAdherence,
)

QuestionStatus = Literal["valida", "anulada", "alterada", "pendente_gabarito"]
AnswerKeyStatus = Literal["valida", "anulada", "alterada"]
ReviewStatus = Literal["PENDING_REVIEW", "APPROVED", "DISCARDED"]
ProviderKind = Literal["openrouter", "groq", "ollama", "cliproxyapi", "custom"]
LlmRole = Literal["vision_enricher", "parser_helper"]


@dataclass(frozen=True)
class AnswerKeyEntry:
    """Normalized entry parsed from an official answer key."""

    question_number: int
    answer: str | None
    status: AnswerKeyStatus

    def __post_init__(self) -> None:
        if self.question_number < 1:
            raise ValueError("question_number must be >= 1.")
        if self.status != "anulada" and not self.answer:
            raise ValueError("Non-annulled answer key entry must carry an answer.")


@dataclass(frozen=True)
class ExtractedQuestion:
    """Board-agnostic extracted exam question."""

    uid: str
    exam_uid: str
    original_number: int
    metadata: BoardMetadata
    associated_text: str | None
    statement: LatexText
    alternatives: AlternativeMap
    answer: str | None = None
    status: QuestionStatus = "pendente_gabarito"
    assets: tuple[AssetReference, ...] = ()
    visual_description: str | None = None
    extraction_warning: str | None = None
    edital_topic_id: str | None = None
    discipline: str | None = None
    adherence_score: float | None = None
    review_status: ReviewStatus = "APPROVED"

    def __post_init__(self) -> None:
        if not self.uid.strip():
            raise ValueError("Question uid is required.")
        if self.original_number < 1:
            raise ValueError("original_number must be >= 1.")
        if not self.statement.raw.strip():
            raise ValueError("Question statement cannot be empty.")

    def with_answer_key(self, entry: AnswerKeyEntry) -> ExtractedQuestion:
        if entry.status == "anulada":
            return replace(self, answer=None, status="anulada")
        return replace(self, answer=entry.answer, status=entry.status)

    def with_visual_description(self, description: str) -> ExtractedQuestion:
        return replace(self, visual_description=description.strip() or None)

    @property
    def is_incomplete(self) -> bool:
        return len(self.alternatives.items) < 2 or self.extraction_warning is not None


@dataclass(frozen=True)
class ExtractionJob:
    """Summary of an extraction run."""

    uid: str
    source_type: Literal["pdf", "url"]
    source_name: str
    status: Literal["completed", "failed"]
    question_count: int
    created_at: str


@dataclass(frozen=True)
class LlmProfile:
    """OpenAI-compatible LLM provider configuration."""

    id: str
    name: str
    kind: ProviderKind
    base_url: str
    api_key: str
    model_id: str
    role: LlmRole = "vision_enricher"
    is_active: bool = False

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Profile name is required.")
        if not self.model_id.strip():
            raise ValueError("Model id is required.")
        parsed = urlparse(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Invalid base_url: must be http or https.")


@dataclass(frozen=True)
class PyramidMatchResult:
    """Hybrid RAG + Knowledge Pyramid match result for a question."""

    question_uid: str
    overall_score: float
    vector_score: float
    lexical_score: float
    matched_topics: tuple[TopicAdherence, ...]
    is_pyramid_question: bool


@dataclass(frozen=True)
class IndexSyncStatus:
    """Synchronization status between SQLite question bank and RAG indices."""

    total_questions: int
    indexed_vectors: int
    pending_count: int
    embedding_model: str


@dataclass(frozen=True)
class KnowledgeSource:
    """Theoretical study material or normative text used for grounded generation."""

    id: str
    title: str
    content: str
    source_type: Literal["text", "pdf"] = "text"
    created_at: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("KnowledgeSource id is required.")
        if not self.title.strip():
            raise ValueError("KnowledgeSource title is required.")
        if not self.content.strip():
            raise ValueError("KnowledgeSource content cannot be empty.")


@dataclass(frozen=True)
class DistractorDiagnostic:
    """Diagnostic metadata for an incorrect alternative."""

    letter: str
    trap_type: str
    explanation: str


@dataclass(frozen=True)
class AuditFinding:
    """Single finding emitted by an AuditChain validator."""

    validator: str
    severity: Literal["info", "warning", "error"]
    message: str
    letter: str | None = None


@dataclass(frozen=True)
class AuditReport:
    """Aggregated psychometric and factual quality report for a generated draft."""

    approved: bool
    evidence_valid: bool
    length_ratio: float
    length_bias_detected: bool
    blind_solver_passed: bool
    blind_solver_notes: str
    findings: tuple[AuditFinding, ...] = ()

    @property
    def weak_distractor_letters(self) -> tuple[str, ...]:
        letters: list[str] = []
        for f in self.findings:
            if f.letter and f.letter not in letters:
                letters.append(f.letter)
        return tuple(letters)


@dataclass(frozen=True)
class GeneratedQuestionDraft:
    """Structured generated item draft awaiting or passing quality audit."""

    id: str
    board: str
    bloom_level: str
    topic: str
    stem: LatexText
    alternatives: AlternativeMap
    correct_option: str
    evidence_quote: str
    distractor_diagnostics: tuple[DistractorDiagnostic, ...]
    source_chunks: tuple[str, ...] = ()
    audit_report: AuditReport | None = None
    promoted_question_uid: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("Draft id is required.")
        if self.correct_option not in self.alternatives.to_dict():
            raise ValueError("correct_option must exist in alternatives.")
