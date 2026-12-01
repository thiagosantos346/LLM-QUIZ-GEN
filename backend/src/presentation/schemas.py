# SPDX-License-Identifier: AGPL-3.0-only
"""Pydantic v2 API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.domain import (
    AnswerKeyStatus,
    AuditReport,
    ExtractedQuestion,
    GeneratedQuestionDraft,
    IndexSyncStatus,
    KnowledgeSource,
    LlmProfile,
    LlmRole,
    ProviderKind,
    PyramidMatchResult,
)


class AssetOut(BaseModel):
    filename: str
    url: str
    alt_text: str | None = None


class ExtractedQuestionOut(BaseModel):
    uid: str
    exam_uid: str
    original_number: int
    board: str
    year: int | None
    organ: str | None
    role: str | None
    associated_text: str | None
    statement: str
    alternatives: dict[str, str]
    answer: str | None
    status: str
    assets: list[AssetOut]
    visual_description: str | None = None
    edital_topic_id: str | None = None
    discipline: str | None = None
    adherence_score: float | None = None
    review_status: str = "APPROVED"

    @classmethod
    def from_domain(cls, q: ExtractedQuestion) -> ExtractedQuestionOut:
        return cls(
            uid=q.uid,
            exam_uid=q.exam_uid,
            original_number=q.original_number,
            board=q.metadata.board,
            year=q.metadata.year,
            organ=q.metadata.organ,
            role=q.metadata.role,
            associated_text=q.associated_text,
            statement=q.statement.raw,
            alternatives=q.alternatives.to_dict(),
            answer=q.answer,
            status=q.status,
            assets=[
                AssetOut(filename=a.filename, url=a.url, alt_text=a.alt_text)
                for a in q.assets
            ],
            visual_description=q.visual_description,
            edital_topic_id=q.edital_topic_id,
            discipline=q.discipline,
            adherence_score=q.adherence_score,
            review_status=q.review_status,
        )


class ExtractionResponse(BaseModel):
    exam_uid: str
    question_count: int
    questions: list[ExtractedQuestionOut]


class UrlExtractionRequest(BaseModel):
    url: str
    board: str = "Desconhecida"
    year: int | None = None
    organ: str | None = None
    role: str | None = None
    answer_key_text: str | None = None


class AnswerKeyPatchRequest(BaseModel):
    answer: str | None = None
    status: AnswerKeyStatus = "valida"


class LlmProfileIn(BaseModel):
    id: str | None = None
    name: str
    kind: ProviderKind
    base_url: str
    api_key: str = ""
    model_id: str
    role: LlmRole = "vision_enricher"
    is_active: bool = False


class LlmProfileOut(BaseModel):
    id: str
    name: str
    kind: ProviderKind
    base_url: str
    model_id: str
    role: LlmRole
    is_active: bool
    has_api_key: bool = Field(default=False)

    @classmethod
    def from_domain(cls, p: LlmProfile) -> LlmProfileOut:
        return cls(
            id=p.id,
            name=p.name,
            kind=p.kind,
            base_url=p.base_url,
            model_id=p.model_id,
            role=p.role,
            is_active=p.is_active,
            has_api_key=bool(p.api_key.strip()),
        )


class IndexSyncStatusOut(BaseModel):
    total_questions: int
    indexed_vectors: int
    pending_count: int
    embedding_model: str

    @classmethod
    def from_domain(cls, s: IndexSyncStatus) -> IndexSyncStatusOut:
        return cls(
            total_questions=s.total_questions,
            indexed_vectors=s.indexed_vectors,
            pending_count=s.pending_count,
            embedding_model=s.embedding_model,
        )


class SyllabusTopicIn(BaseModel):
    topic_id: str
    title: str
    keywords: list[str] = Field(default_factory=list)
    parent_axis: str | None = None


class MatchSyllabusRequest(BaseModel):
    topics: list[SyllabusTopicIn]
    board: str | None = None
    year: int | None = None
    apenas_piramide: bool = False
    top_k_per_topic: int = 10


class TopicAdherenceOut(BaseModel):
    topic_id: str
    title: str
    score: float


class PyramidMatchOut(BaseModel):
    question_uid: str
    overall_score: float
    vector_score: float
    lexical_score: float
    matched_topics: list[TopicAdherenceOut]
    is_pyramid_question: bool

    @classmethod
    def from_domain(cls, m: PyramidMatchResult) -> PyramidMatchOut:
        return cls(
            question_uid=m.question_uid,
            overall_score=m.overall_score,
            vector_score=m.vector_score,
            lexical_score=m.lexical_score,
            matched_topics=[
                TopicAdherenceOut(topic_id=t.topic_id, title=t.title, score=t.score)
                for t in m.matched_topics
            ],
            is_pyramid_question=m.is_pyramid_question,
        )


class KnowledgeSourceIn(BaseModel):
    title: str
    content: str
    source_type: str = "text"


class KnowledgeSourceOut(BaseModel):
    id: str
    title: str
    content: str
    source_type: str
    created_at: str

    @classmethod
    def from_domain(cls, s: KnowledgeSource) -> KnowledgeSourceOut:
        return cls(
            id=s.id,
            title=s.title,
            content=s.content,
            source_type=s.source_type,
            created_at=s.created_at,
        )


class GenerationRequestIn(BaseModel):
    board: str = "FCC"
    topic: str
    bloom_level: str = "aplicar"
    quantity: int = 1
    source_id: str | None = None


class DistractorDiagnosticOut(BaseModel):
    letter: str
    trap_type: str
    explanation: str


class AuditFindingOut(BaseModel):
    validator: str
    severity: str
    message: str
    letter: str | None = None


class AuditReportOut(BaseModel):
    approved: bool
    evidence_valid: bool
    length_ratio: float
    length_bias_detected: bool
    blind_solver_passed: bool
    blind_solver_notes: str
    findings: list[AuditFindingOut]

    @classmethod
    def from_domain(cls, r: AuditReport) -> AuditReportOut:
        return cls(
            approved=r.approved,
            evidence_valid=r.evidence_valid,
            length_ratio=r.length_ratio,
            length_bias_detected=r.length_bias_detected,
            blind_solver_passed=r.blind_solver_passed,
            blind_solver_notes=r.blind_solver_notes,
            findings=[
                AuditFindingOut(
                    validator=f.validator,
                    severity=f.severity,
                    message=f.message,
                    letter=f.letter,
                )
                for f in r.findings
            ],
        )


class GeneratedDraftOut(BaseModel):
    id: str
    board: str
    bloom_level: str
    topic: str
    stem: str
    alternatives: dict[str, str]
    correct_option: str
    evidence_quote: str
    distractor_diagnostics: list[DistractorDiagnosticOut]
    audit_report: AuditReportOut | None = None
    promoted_question_uid: str | None = None

    @classmethod
    def from_domain(cls, d: GeneratedQuestionDraft) -> GeneratedDraftOut:
        return cls(
            id=d.id,
            board=d.board,
            bloom_level=d.bloom_level,
            topic=d.topic,
            stem=d.stem.raw,
            alternatives=d.alternatives.to_dict(),
            correct_option=d.correct_option,
            evidence_quote=d.evidence_quote,
            distractor_diagnostics=[
                DistractorDiagnosticOut(
                    letter=diag.letter,
                    trap_type=diag.trap_type,
                    explanation=diag.explanation,
                )
                for diag in d.distractor_diagnostics
            ],
            audit_report=(
                AuditReportOut.from_domain(d.audit_report) if d.audit_report else None
            ),
            promoted_question_uid=d.promoted_question_uid,
        )
