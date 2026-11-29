# SPDX-License-Identifier: AGPL-3.0-only
"""Dependency Injection container for FastAPI."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from src.application.use_cases.extraction_use_cases import (
    ExtractExamFromPdfUseCase,
    ExtractExamFromUrlUseCase,
    ListExtractedQuestionsUseCase,
    ManageLlmProfilesUseCase,
)
from src.infrastructure.llm.openai_vision import OpenAiCompatibleVisionEnricher
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.parsers.pdf_parser import DoclingPdfParserAdapter
from src.infrastructure.parsers.web_parser import BeautifulSoupWebParser
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
)


@dataclass
class ServiceContainer:
    assets_dir: Path
    extract_pdf: ExtractExamFromPdfUseCase
    extract_url: ExtractExamFromUrlUseCase
    questions: ListExtractedQuestionsUseCase
    providers: ManageLlmProfilesUseCase


def build_container(
    db_path: Path | None = None,
    assets_dir: Path | None = None,
) -> ServiceContainer:
    root = Path(__file__).resolve().parents[2]
    resolved_db = db_path or Path(os.getenv("EXAM_ENGINE_DB", root / "storage" / "exam_engine.db"))
    resolved_assets = assets_dir or Path(
        os.getenv("EXAM_ENGINE_ASSETS_DIR", root / "storage" / "assets")
    )
    resolved_assets.mkdir(parents=True, exist_ok=True)

    q_repo = SqliteQuestionRepository(resolved_db)
    p_repo = SqliteProviderRepository(resolved_db)
    ak_parser = PdfAnswerKeyParser()

    return ServiceContainer(
        assets_dir=resolved_assets,
        extract_pdf=ExtractExamFromPdfUseCase(
            pdf_parser=DoclingPdfParserAdapter(),
            answer_key_parser=ak_parser,
            questions=q_repo,
            providers=p_repo,
            vision_enricher=OpenAiCompatibleVisionEnricher(),
            assets_dir=resolved_assets,
        ),
        extract_url=ExtractExamFromUrlUseCase(
            web_parser=BeautifulSoupWebParser(),
            answer_key_parser=ak_parser,
            questions=q_repo,
        ),
        questions=ListExtractedQuestionsUseCase(q_repo),
        providers=ManageLlmProfilesUseCase(p_repo),
    )


_container: ServiceContainer | None = None


def get_container() -> ServiceContainer:
    global _container
    if _container is None:
        _container = build_container()
    return _container


def set_container(container: ServiceContainer | None) -> None:
    global _container
    _container = container
