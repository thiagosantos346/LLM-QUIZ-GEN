# SPDX-License-Identifier: AGPL-3.0-only
"""Pydantic v2 API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.domain import AnswerKeyStatus, ExtractedQuestion, LlmProfile, LlmRole, ProviderKind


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
