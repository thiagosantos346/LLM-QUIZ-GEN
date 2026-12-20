# SPDX-License-Identifier: AGPL-3.0-only
"""Domain Ports (ABC interfaces)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.domain.entities import (
    AnswerKeyEntry,
    ExtractedQuestion,
    GeneratedQuestionDraft,
    KnowledgeSource,
    LlmProfile,
)
from src.domain.local_runtime import (
    HardwarePreset,
    LocalRuntimeStatus,
    PipelineRole,
)
from src.domain.value_objects import AlternativeMap, AssetReference


@dataclass(frozen=True)
class ParsedTextBlock:
    """Positioned text block emitted by layout-aware PDF parsers."""

    text: str
    column: int
    y0: float
    y1: float


@dataclass(frozen=True)
class ParsedPage:
    """Normalized page representation returned by PDF parser adapters."""

    page_number: int
    markdown_text: str
    assets: tuple[AssetReference, ...] = ()
    blocks: tuple[ParsedTextBlock, ...] = ()


class IQuestionRepository(ABC):
    @abstractmethod
    def save_many(self, questions: list[ExtractedQuestion]) -> None: ...

    @abstractmethod
    def list_all(
        self,
        *,
        board: str | None = None,
        status: str | None = None,
        exam_uid: str | None = None,
    ) -> list[ExtractedQuestion]: ...

    @abstractmethod
    def find_by_uid(self, uid: str) -> ExtractedQuestion | None: ...

    @abstractmethod
    def update_answer_key(self, uid: str, entry: AnswerKeyEntry) -> ExtractedQuestion | None: ...

    @abstractmethod
    def clear_all(self) -> int: ...


class ILlmProfileRepository(ABC):
    @abstractmethod
    def list_all(self) -> list[LlmProfile]: ...

    @abstractmethod
    def save(self, profile: LlmProfile) -> None: ...

    @abstractmethod
    def delete(self, profile_id: str) -> None: ...

    @abstractmethod
    def get_active(self) -> LlmProfile | None: ...

    @abstractmethod
    def set_active(self, profile_id: str) -> None: ...


class IDocumentParserPort(ABC):
    @abstractmethod
    def parse_pdf(self, pdf_bytes: bytes, exam_uid: str, assets_dir: Path) -> list[ParsedPage]: ...


class IWebParserPort(ABC):
    @abstractmethod
    def extract_text_from_url(self, url: str) -> str: ...


class IAnswerKeyParserPort(ABC):
    @abstractmethod
    def parse(
        self,
        content: str,
        *,
        is_cebraspe: bool | None = None,
    ) -> dict[int, AnswerKeyEntry]: ...

    @abstractmethod
    def parse_pdf_bytes(
        self,
        pdf_bytes: bytes,
        *,
        target_role: str | None = None,
        exam_filename: str | None = None,
        exam_header: str | None = None,
        is_cebraspe: bool | None = None,
    ) -> dict[int, AnswerKeyEntry]: ...


class IVisionEnricherPort(ABC):
    @abstractmethod
    def describe_image(self, image_path: Path, profile: LlmProfile) -> str: ...


@dataclass(frozen=True)
class VectorHit:
    uid: str
    score: float


@dataclass(frozen=True)
class LexicalHit:
    uid: str
    score: float


class IEmbeddingGatewayPort(ABC):
    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class IVectorStorePort(ABC):
    @abstractmethod
    def upsert_documents(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, str]],
    ) -> None: ...

    @abstractmethod
    def query_similar(self, query_embedding: list[float], top_k: int = 10) -> list[VectorHit]: ...

    @abstractmethod
    def count(self) -> int: ...

    @abstractmethod
    def clear(self) -> None: ...


class ILexicalSearchPort(ABC):
    @abstractmethod
    def index_documents(self, ids: list[str], documents: list[str]) -> None: ...

    @abstractmethod
    def search_bm25(self, query: str, top_k: int = 10) -> list[LexicalHit]: ...

    @abstractmethod
    def clear(self) -> None: ...


class IKnowledgeSourceRepository(ABC):
    @abstractmethod
    def save_source(self, source: KnowledgeSource) -> None: ...

    @abstractmethod
    def list_sources(self) -> list[KnowledgeSource]: ...

    @abstractmethod
    def find_source(self, source_id: str) -> KnowledgeSource | None: ...

    @abstractmethod
    def save_draft(self, draft: GeneratedQuestionDraft) -> None: ...

    @abstractmethod
    def find_draft(self, draft_id: str) -> GeneratedQuestionDraft | None: ...

    @abstractmethod
    def list_drafts(self) -> list[GeneratedQuestionDraft]: ...


@dataclass(frozen=True)
class BlindSolveAssessment:
    passed: bool
    notes: str


class IStructuredLlmPort(ABC):
    """Port for OpenAI-compatible structured question generation, balancing and blind solving."""

    @abstractmethod
    def generate_questions(
        self,
        *,
        board: str,
        topic: str,
        bloom_level: str,
        quantity: int,
        alternative_count: int,
        system_prompt: str,
        source_chunks: list[str],
        style_few_shots: list[str],
        profile: LlmProfile | None = None,
    ) -> list[GeneratedQuestionDraft]: ...

    @abstractmethod
    def rebalance_alternatives(
        self,
        draft: GeneratedQuestionDraft,
        profile: LlmProfile | None = None,
    ) -> AlternativeMap: ...

    @abstractmethod
    def regenerate_weak_distractors(
        self,
        draft: GeneratedQuestionDraft,
        weak_letters: tuple[str, ...],
        profile: LlmProfile | None = None,
    ) -> GeneratedQuestionDraft: ...

    @abstractmethod
    def blind_solve(
        self,
        stem: str,
        alternatives: dict[str, str],
        correct_option: str,
        profile: LlmProfile | None = None,
    ) -> BlindSolveAssessment: ...


class IRoleRoutingRepository(ABC):
    @abstractmethod
    def get_role_bindings(self) -> dict[PipelineRole, str]: ...

    @abstractmethod
    def set_role_binding(self, role: PipelineRole, profile_id: str) -> None: ...


class ILocalLlmRuntimePort(ABC):
    @abstractmethod
    def get_status(self) -> LocalRuntimeStatus: ...

    @abstractmethod
    def get_hardware_presets(self) -> list[HardwarePreset]: ...


class ILlmJsonGatewayPort(ABC):
    """Unified port for structured JSON chat completions across Ollama and OpenAI LLMs."""

    @abstractmethod
    def complete_json(
        self,
        *,
        profile: LlmProfile,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
        timeout_seconds: float = 90.0,
    ) -> dict[str, Any] | list[Any] | None: ...


@dataclass(frozen=True)
class DiscoveredExam:
    """Normalized exam metadata returned by an external exam discovery MCP server."""

    external_id: str
    title: str
    organization: str
    year: int | None
    board: str
    page_url: str
    slug: str


@dataclass(frozen=True)
class DownloadedExamFile:
    """Single PDF file downloaded from an exam source."""

    filename: str
    content: bytes
    url: str


@dataclass(frozen=True)
class ExamDownloadResult:
    """Outcome of downloading exam/answer-key PDFs from a discovered exam page."""

    files: tuple[DownloadedExamFile, ...]
    blocked_by_antibot: bool = False
    detail: str = ""


class IExamDiscoveryMcpPort(ABC):
    """Port for querying external MCP exam catalogs (e.g. PCI Concursos) and fetching PDFs."""

    @abstractmethod
    def search_exams(self, query: str) -> list[DiscoveredExam]: ...

    @abstractmethod
    def download_exam_pdfs(self, exam: DiscoveredExam) -> ExamDownloadResult: ...


class IPublicNoticeRepository(ABC):
    """Port for persisting public notices (editais) and their LLM topic classifications."""

    @abstractmethod
    def list_all(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def save(self, notice: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def delete(self, notice_id: str) -> None: ...

    @abstractmethod
    def get_by_id(self, notice_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def get_classifications(self, notice_id: str) -> dict[str, str | None]: ...

    @abstractmethod
    def save_classifications(
        self,
        notice_id: str,
        mapping: dict[str, str | None],
        model_name: str,
        classified_at: str,
    ) -> None: ...

    @abstractmethod
    def clear_classifications(self, notice_id: str) -> None: ...


@dataclass(frozen=True)
class OfficialWebSource:
    """Authoritative web documentation excerpt fetched for question grounding."""

    title: str
    url: str
    domain: str
    excerpt: str
    is_official: bool = True

    def to_chunk(self) -> str:
        badge = "FONTE OFICIAL" if self.is_official else "REFERÊNCIA TÉCNICA"
        return f"[{badge} · {self.domain}] {self.title}\nURL: {self.url}\n{self.excerpt}"

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "title": self.title,
            "url": self.url,
            "domain": self.domain,
            "excerpt": self.excerpt[:400],
            "is_official": self.is_official,
        }


class IOfficialWebResearchPort(ABC):
    """Port for researching official technical/legal documentation on the web."""

    @abstractmethod
    def research_topic(
        self,
        *,
        topic: str,
        discipline: str | None = None,
        max_sources: int = 3,
    ) -> list[OfficialWebSource]: ...
