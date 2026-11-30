# SPDX-License-Identifier: AGPL-3.0-only
"""Dependency Injection container for FastAPI."""

from __future__ import annotations

import logging
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from src.application.services.batch_job_manager import BatchJobManager
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.application.use_cases.batch_ingestion_use_case import BatchExamIngestionUseCase
from src.application.use_cases.clear_question_bank_use_case import ClearQuestionBankUseCase
from src.application.use_cases.extraction_use_cases import (
    ExtractExamFromPdfUseCase,
    ExtractExamFromUrlUseCase,
    ListExtractedQuestionsUseCase,
    ManageLlmProfilesUseCase,
)
from src.application.use_cases.generation_use_cases import (
    GenerateAuditedQuestionsUseCase,
    IngestKnowledgeSourceUseCase,
    PromoteDraftToQuestionBankUseCase,
    RegenerateDistractorsUseCase,
)
from src.application.use_cases.local_runtime_use_cases import (
    InspectLocalRuntimeUseCase,
    UpdateLocalModelUseCase,
)
from src.application.use_cases.rag_use_cases import (
    IndexQuestionsForRagUseCase,
    MapSyllabusToQuestionsUseCase,
    RecommendStudyPyramidUseCase,
)
from src.domain import IEmbeddingGatewayPort, ILocalLlmRuntimePort, LlmProfile
from src.infrastructure.llm.ollama_runtime_adapter import OllamaRuntimeAdapter
from src.infrastructure.llm.openai_structured_generator import OpenAiCompatibleStructuredGenerator
from src.infrastructure.llm.openai_vision import OpenAiCompatibleVisionEnricher
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.parsers.pdf_parser import DoclingPdfParserAdapter
from src.infrastructure.parsers.web_parser import BeautifulSoupWebParser
from src.infrastructure.persistence.sqlite_app_state_repository import (
    SqliteExamAttemptRepository,
    SqlitePublicNoticeRepository,
)
from src.infrastructure.persistence.sqlite_knowledge_repository import SqliteKnowledgeRepository
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
    SqliteRoleRoutingRepository,
)
from src.infrastructure.rag.lexical_search import Bm25LexicalSearchAdapter
from src.infrastructure.rag.openai_embeddings import (
    DeterministicHashEmbeddingAdapter,
    OpenAiCompatibleEmbeddingAdapter,
)
from src.infrastructure.rag.vector_store import ChromaVectorStoreAdapter

logger = logging.getLogger(__name__)


@dataclass
class ServiceContainer:
    db_path: Path
    assets_dir: Path
    extract_pdf: ExtractExamFromPdfUseCase
    extract_url: ExtractExamFromUrlUseCase
    questions: ListExtractedQuestionsUseCase
    providers: ManageLlmProfilesUseCase
    rag_index: IndexQuestionsForRagUseCase
    rag_match: MapSyllabusToQuestionsUseCase
    rag_recommend: RecommendStudyPyramidUseCase
    ingest_knowledge: IngestKnowledgeSourceUseCase
    generate_questions: GenerateAuditedQuestionsUseCase
    regenerate_distractors: RegenerateDistractorsUseCase
    promote_draft: PromoteDraftToQuestionBankUseCase
    batch_ingest: BatchExamIngestionUseCase
    job_manager: BatchJobManager
    clear_question_bank: ClearQuestionBankUseCase
    notices_repo: SqlitePublicNoticeRepository
    attempts_repo: SqliteExamAttemptRepository
    inspect_local_llm: InspectLocalRuntimeUseCase
    update_local_model: UpdateLocalModelUseCase
    role_router: RoleBasedLlmRouter


def _resolve_embedder() -> IEmbeddingGatewayPort:
    embed_url = os.getenv("EXAM_ENGINE_EMBED_URL")
    if embed_url:
        profile = LlmProfile(
            id="env-embed",
            name="Configured Embedder",
            kind="ollama",
            base_url=embed_url,
            api_key=os.getenv("EXAM_ENGINE_EMBED_API_KEY", ""),
            model_id=os.getenv("EXAM_ENGINE_EMBED_MODEL", "nomic-embed-text"),
            role="parser_helper",
        )
        return OpenAiCompatibleEmbeddingAdapter(profile)
    return DeterministicHashEmbeddingAdapter()


def build_container(
    db_path: Path | None = None,
    assets_dir: Path | None = None,
    chroma_dir: Path | None = None,
    local_runtime: ILocalLlmRuntimePort | None = None,
) -> ServiceContainer:
    root = Path(__file__).resolve().parents[2]
    resolved_db = db_path or Path(os.getenv("EXAM_ENGINE_DB", root / "storage" / "exam_engine.db"))
    resolved_assets = assets_dir or Path(
        os.getenv("EXAM_ENGINE_ASSETS_DIR", root / "storage" / "assets")
    )
    resolved_chroma = chroma_dir or Path(
        os.getenv("EXAM_ENGINE_CHROMA_DIR", root / "storage" / "chroma")
    )
    resolved_assets.mkdir(parents=True, exist_ok=True)
    resolved_chroma.mkdir(parents=True, exist_ok=True)

    q_repo = SqliteQuestionRepository(resolved_db)
    p_repo = SqliteProviderRepository(resolved_db)
    routing_repo = SqliteRoleRoutingRepository(resolved_db)
    k_repo = SqliteKnowledgeRepository(resolved_db)
    notices_repo = SqlitePublicNoticeRepository(resolved_db)
    attempts_repo = SqliteExamAttemptRepository(resolved_db)
    ak_parser = PdfAnswerKeyParser()
    runtime_port: ILocalLlmRuntimePort = local_runtime or OllamaRuntimeAdapter()
    role_router = RoleBasedLlmRouter(
        profiles=p_repo,
        routing=routing_repo,
        runtime=runtime_port,
    )

    embedder = _resolve_embedder()
    vector_store = ChromaVectorStoreAdapter(resolved_chroma, collection_name="exam_questions")
    knowledge_vectors = ChromaVectorStoreAdapter(
        resolved_chroma, collection_name="knowledge_sources"
    )
    lexical_search = Bm25LexicalSearchAdapter()
    structured_llm = OpenAiCompatibleStructuredGenerator()

    rag_index = IndexQuestionsForRagUseCase(q_repo, embedder, vector_store, lexical_search)
    rag_match = MapSyllabusToQuestionsUseCase(q_repo, embedder, vector_store, lexical_search)
    rag_recommend = RecommendStudyPyramidUseCase(rag_match)
    if q_repo.list_all():
        try:
            rag_index.execute()
        except Exception as exc:
            logger.warning("Startup RAG reindex skipped (external service unavailable): %s", exc)

    extract_pdf_uc = ExtractExamFromPdfUseCase(
        pdf_parser=DoclingPdfParserAdapter(),
        answer_key_parser=ak_parser,
        questions=q_repo,
        providers=p_repo,
        vision_enricher=OpenAiCompatibleVisionEnricher(),
        assets_dir=resolved_assets,
        on_saved=rag_index.execute,
    )
    ingest_knowledge_uc = IngestKnowledgeSourceUseCase(k_repo, embedder, knowledge_vectors)
    job_manager = BatchJobManager()

    return ServiceContainer(
        db_path=resolved_db,
        assets_dir=resolved_assets,
        extract_pdf=extract_pdf_uc,
        extract_url=ExtractExamFromUrlUseCase(
            web_parser=BeautifulSoupWebParser(),
            answer_key_parser=ak_parser,
            questions=q_repo,
            on_saved=rag_index.execute,
        ),
        questions=ListExtractedQuestionsUseCase(q_repo),
        providers=ManageLlmProfilesUseCase(p_repo),
        rag_index=rag_index,
        rag_match=rag_match,
        rag_recommend=rag_recommend,
        ingest_knowledge=ingest_knowledge_uc,
        generate_questions=GenerateAuditedQuestionsUseCase(
            k_repo, q_repo, p_repo, embedder, knowledge_vectors, structured_llm
        ),
        regenerate_distractors=RegenerateDistractorsUseCase(k_repo, p_repo, structured_llm),
        promote_draft=PromoteDraftToQuestionBankUseCase(
            k_repo, q_repo, on_promoted=rag_index.execute
        ),
        batch_ingest=BatchExamIngestionUseCase(
            extract_pdf=extract_pdf_uc,
            answer_key_parser=ak_parser,
            questions=q_repo,
            ingest_knowledge=ingest_knowledge_uc,
            on_completed=rag_index.execute,
            on_orphan_key=job_manager.register_orphan_key,
        ),
        job_manager=job_manager,
        clear_question_bank=ClearQuestionBankUseCase(
            questions=q_repo,
            vector_store=vector_store,
            lexical_search=lexical_search,
            assets_dir=resolved_assets,
            on_cleared=job_manager.clear,
        ),
        notices_repo=notices_repo,
        attempts_repo=attempts_repo,
        inspect_local_llm=InspectLocalRuntimeUseCase(runtime_port),
        update_local_model=UpdateLocalModelUseCase(runtime_port),
        role_router=role_router,
    )


def check_sqlite_health(db_path: Path) -> bool:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT 1").fetchone()
    return row is not None and row[0] == 1


_container: ServiceContainer | None = None


def get_container() -> ServiceContainer:
    global _container
    if _container is None:
        _container = build_container()
    return _container


def set_container(container: ServiceContainer | None) -> None:
    global _container
    _container = container
