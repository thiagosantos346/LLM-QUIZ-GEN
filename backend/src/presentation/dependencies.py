# SPDX-License-Identifier: AGPL-3.0-only
"""Dependency Injection container for FastAPI."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from src.application.services.batch_job_manager import BatchJobManager
from src.application.services.board_stylometry_service import BoardStylometryService
from src.application.services.exam_discovery_service import ExamDiscoveryService
from src.application.services.llm_syllabus_structurer import LlmSyllabusStructurerService
from src.application.services.llm_topic_classifier import LlmQuestionTopicClassifier
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.application.use_cases.batch_ingestion_use_case import BatchExamIngestionUseCase
from src.application.use_cases.clear_question_bank_use_case import ClearQuestionBankUseCase
from src.application.use_cases.document_vault_use_cases import (
    AutoMatchDocumentsUseCase,
    DeleteDocumentUseCase,
    ExtractPairQuestionsUseCase,
    InspectPairCategoriesUseCase,
    ListDocumentsUseCase,
    ManageDocumentPairsUseCase,
    ReplaceDocumentUseCase,
    UploadDocumentsUseCase,
)
from src.application.use_cases.dual_generation_use_case import (
    DualModeGenerateQuestionsUseCase,
    ReviewQuestionUseCase,
)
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
from src.application.use_cases.local_runtime_use_cases import InspectLocalRuntimeUseCase
from src.application.use_cases.rag_use_cases import (
    IndexQuestionsForRagUseCase,
    MapSyllabusToQuestionsUseCase,
    RecommendStudyPyramidUseCase,
)
from src.domain import (
    IDocumentPairingLlmPort,
    IEmbeddingGatewayPort,
    IExamDiscoveryMcpPort,
    ILocalLlmRuntimePort,
    LlmProfile,
    PipelineRole,
)
from src.infrastructure.llm.document_pairing_llm import OpenAiCompatibleDocumentPairingLlm
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.llm.ollama_runtime_adapter import OllamaRuntimeAdapter
from src.infrastructure.llm.openai_structured_generator import OpenAiCompatibleStructuredGenerator
from src.infrastructure.llm.openai_vision import OpenAiCompatibleVisionEnricher
from src.infrastructure.mcp.pci_concursos_mcp_client import PciConcursosMcpClient
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.parsers.pdf_parser import DoclingPdfParserAdapter
from src.infrastructure.parsers.web_parser import BeautifulSoupWebParser
from src.infrastructure.persistence.sqlite_app_state_repository import (
    SqliteExamAttemptRepository,
    SqlitePublicNoticeRepository,
)
from src.infrastructure.persistence.sqlite_documents_repository import SqliteDocumentVaultRepository
from src.infrastructure.persistence.sqlite_knowledge_repository import SqliteKnowledgeRepository
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
    SqliteRoleRoutingRepository,
    open_sqlite_session,
)
from src.infrastructure.rag.lexical_search import Bm25LexicalSearchAdapter
from src.infrastructure.rag.openai_embeddings import (
    DeterministicHashEmbeddingAdapter,
    OpenAiCompatibleEmbeddingAdapter,
)
from src.infrastructure.rag.vector_store import ChromaVectorStoreAdapter
from src.infrastructure.web.official_web_research_gateway import OfficialWebResearchService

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
    role_router: RoleBasedLlmRouter
    upload_documents: UploadDocumentsUseCase
    list_documents: ListDocumentsUseCase
    replace_document: ReplaceDocumentUseCase
    delete_document: DeleteDocumentUseCase
    auto_match_documents: AutoMatchDocumentsUseCase
    manage_pairs: ManageDocumentPairsUseCase
    inspect_pair_categories: InspectPairCategoriesUseCase
    extract_pair_questions: ExtractPairQuestionsUseCase
    dual_generate: DualModeGenerateQuestionsUseCase
    review_question: ReviewQuestionUseCase
    knowledge_repo: SqliteKnowledgeRepository
    exam_discovery: ExamDiscoveryService
    board_stylometry: BoardStylometryService
    syllabus_structurer: LlmSyllabusStructurerService
    topic_classifier: LlmQuestionTopicClassifier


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
    documents_dir: Path | None = None,
    pairing_llm: IDocumentPairingLlmPort | None = None,
    exam_discovery_mcp: IExamDiscoveryMcpPort | None = None,
) -> ServiceContainer:
    root = Path(__file__).resolve().parents[2]
    resolved_db = db_path or Path(os.getenv("EXAM_ENGINE_DB", root / "storage" / "exam_engine.db"))
    resolved_assets = assets_dir or Path(
        os.getenv("EXAM_ENGINE_ASSETS_DIR", root / "storage" / "assets")
    )
    resolved_chroma = chroma_dir or (
        resolved_db.parent / "chroma"
        if db_path is not None
        else Path(os.getenv("EXAM_ENGINE_CHROMA_DIR", root / "storage" / "chroma"))
    )
    resolved_documents = documents_dir or (resolved_db.parent / "documents")
    resolved_assets.mkdir(parents=True, exist_ok=True)
    resolved_chroma.mkdir(parents=True, exist_ok=True)
    resolved_documents.mkdir(parents=True, exist_ok=True)

    q_repo = SqliteQuestionRepository(resolved_db)
    p_repo = SqliteProviderRepository(resolved_db)
    routing_repo = SqliteRoleRoutingRepository(resolved_db)
    k_repo = SqliteKnowledgeRepository(resolved_db)
    notices_repo = SqlitePublicNoticeRepository(resolved_db)
    attempts_repo = SqliteExamAttemptRepository(resolved_db)
    docs_repo = SqliteDocumentVaultRepository(resolved_db)
    ak_parser = PdfAnswerKeyParser()
    pdf_parser = DoclingPdfParserAdapter()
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
    # Warm only the fast in-memory BM25 index on boot; Chroma vectors are already persisted on disk.
    rag_index.warm_lexical_index()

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

    pairing_llm_port: IDocumentPairingLlmPort = pairing_llm or OpenAiCompatibleDocumentPairingLlm(
        profile_resolver=lambda: role_router.resolve_profile(PipelineRole.GENERATION),
    )

    def _clear_vault_and_jobs() -> None:
        job_manager.clear()
        docs_repo.clear_all()
        if resolved_documents.exists() and resolved_documents.is_dir():
            for entry in resolved_documents.iterdir():
                if entry.is_file() and entry.name != ".gitkeep":
                    entry.unlink(missing_ok=True)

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
            on_cleared=_clear_vault_and_jobs,
        ),
        notices_repo=notices_repo,
        attempts_repo=attempts_repo,
        inspect_local_llm=InspectLocalRuntimeUseCase(runtime_port),
        role_router=role_router,
        upload_documents=(upload_docs_uc := UploadDocumentsUseCase(docs_repo, resolved_documents)),
        list_documents=ListDocumentsUseCase(docs_repo),
        replace_document=ReplaceDocumentUseCase(docs_repo, resolved_documents),
        delete_document=DeleteDocumentUseCase(docs_repo),
        auto_match_documents=AutoMatchDocumentsUseCase(docs_repo, llm_matcher=pairing_llm_port),
        manage_pairs=ManageDocumentPairsUseCase(docs_repo),
        inspect_pair_categories=InspectPairCategoriesUseCase(
            docs_repo, pdf_parser, resolved_assets
        ),
        extract_pair_questions=ExtractPairQuestionsUseCase(
            repo=docs_repo,
            pdf_parser=pdf_parser,
            answer_key_parser=ak_parser,
            questions_repo=q_repo,
            notices_repo=notices_repo,
            rag_index=rag_index,
            rag_match=rag_match,
            assets_dir=resolved_assets,
        ),
        dual_generate=DualModeGenerateQuestionsUseCase(
            knowledge_repo=k_repo,
            questions_repo=q_repo,
            providers_repo=p_repo,
            notices_repo=notices_repo,
            embeddings=embedder,
            knowledge_vectors=knowledge_vectors,
            llm=structured_llm,
            stylometry=(
                board_stylometry_svc := BoardStylometryService(
                    questions_repo=q_repo,
                    role_router=role_router,
                    llm_gateway=(llm_json_gw := LlmJsonGateway()),
                )
            ),
            web_research=OfficialWebResearchService(),
        ),
        review_question=ReviewQuestionUseCase(
            questions_repo=q_repo,
            on_approved=rag_index.execute,
        ),
        knowledge_repo=k_repo,
        exam_discovery=ExamDiscoveryService(
            mcp_port=exam_discovery_mcp or PciConcursosMcpClient(),
            notices_repo=notices_repo,
            role_router=role_router,
            vault_repo=docs_repo,
            upload_documents=upload_docs_uc,
            llm_gateway=llm_json_gw,
        ),
        board_stylometry=board_stylometry_svc,
        syllabus_structurer=LlmSyllabusStructurerService(
            role_router=role_router,
            llm_gateway=llm_json_gw,
        ),
        topic_classifier=LlmQuestionTopicClassifier(
            notices_repo=notices_repo,
            question_repo=q_repo,
            role_router=role_router,
            llm_gateway=llm_json_gw,
        ),
    )


def check_sqlite_health(db_path: Path) -> bool:
    with open_sqlite_session(db_path, row_factory=False) as conn:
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
