# SPDX-License-Identifier: AGPL-3.0-only
"""Application Use Cases for agnostic extraction, question queries and LLM profile management."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from src.application.strategies.question_segmenter import (
    GenericExamParserStrategy,
    IExamParserStrategy,
    TwoColumnExamParserStrategy,
    WebHtmlParserStrategy,
)
from src.domain import (
    AnswerKeyEntry,
    AssetReference,
    BoardMetadata,
    ExtractedQuestion,
    IDocumentParserPort,
    ILlmProfileRepository,
    IQuestionRepository,
    IVisionEnricherPort,
    IWebParserPort,
    LlmProfile,
    ParsedPage,
)
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser


def _new_exam_uid() -> str:
    return f"exam-{uuid.uuid4().hex[:8]}"


class ExtractExamFromPdfUseCase:
    def __init__(
        self,
        pdf_parser: IDocumentParserPort,
        answer_key_parser: PdfAnswerKeyParser,
        questions: IQuestionRepository,
        providers: ILlmProfileRepository,
        vision_enricher: IVisionEnricherPort,
        assets_dir: Path,
        on_saved: Callable[[], object] | None = None,
    ) -> None:
        self._pdf_parser = pdf_parser
        self._answer_key_parser = answer_key_parser
        self._questions = questions
        self._providers = providers
        self._vision = vision_enricher
        self._assets_dir = assets_dir
        self._on_saved = on_saved

    def execute(
        self,
        *,
        exam_pdf_bytes: bytes,
        metadata: BoardMetadata,
        answer_key_pdf_bytes: bytes | None = None,
        answer_key_text: str | None = None,
        two_column: bool = True,
        enrich_images_with_llm: bool = False,
        exam_uid: str | None = None,
        exam_filename: str | None = None,
    ) -> list[ExtractedQuestion]:
        resolved_uid = exam_uid or _new_exam_uid()
        pages = self._pdf_parser.parse_pdf(exam_pdf_bytes, resolved_uid, self._assets_dir)
        exam_header = pages[0].markdown_text[:1500] if pages else None
        is_ceb = "cebraspe" in metadata.board.lower() or "cespe" in metadata.board.lower()

        answer_key: dict[int, AnswerKeyEntry] | None = None
        if answer_key_pdf_bytes:
            answer_key = self._answer_key_parser.parse_pdf_bytes(
                answer_key_pdf_bytes,
                target_role=metadata.role,
                exam_filename=exam_filename,
                exam_header=exam_header,
                is_cebraspe=True if is_ceb else None,
            )
        elif answer_key_text and answer_key_text.strip():
            answer_key = self._answer_key_parser.parse(
                answer_key_text, is_cebraspe=True if is_ceb else None
            )

        strategy: IExamParserStrategy = (
            TwoColumnExamParserStrategy() if two_column else GenericExamParserStrategy()
        )
        extracted = strategy.segment(pages, resolved_uid, metadata, answer_key)
        normalized = [self._normalize_asset_names(q, resolved_uid) for q in extracted]

        if enrich_images_with_llm:
            active = self._providers.get_active()
            if active is not None:
                normalized = [self._enrich_if_needed(q, active) for q in normalized]

        self._questions.save_many(normalized)
        if self._on_saved is not None:
            self._on_saved()
        return normalized

    def _normalize_asset_names(
        self, question: ExtractedQuestion, exam_uid: str
    ) -> ExtractedQuestion:
        if not question.assets:
            return question
        renamed: list[AssetReference] = []
        for idx, asset in enumerate(question.assets, start=1):
            src = self._assets_dir / asset.filename
            target_name = f"{exam_uid}_q{question.original_number}_fig{idx}.png"
            dst = self._assets_dir / target_name
            if src.exists() and not dst.exists():
                dst.write_bytes(src.read_bytes())
            renamed.append(
                AssetReference(
                    filename=target_name,
                    url=f"/assets/{target_name}",
                    alt_text=asset.alt_text,
                )
            )
        return replace(question, assets=tuple(renamed))

    def _enrich_if_needed(
        self, question: ExtractedQuestion, profile: LlmProfile
    ) -> ExtractedQuestion:
        if not question.assets:
            return question
        descriptions: list[str] = []
        for asset in question.assets:
            img_path = self._assets_dir / asset.filename
            if img_path.exists():
                desc = self._vision.describe_image(img_path, profile)
                if desc:
                    descriptions.append(desc)
        if not descriptions:
            return question
        return question.with_visual_description(" | ".join(descriptions))


class ExtractExamFromUrlUseCase:
    def __init__(
        self,
        web_parser: IWebParserPort,
        answer_key_parser: PdfAnswerKeyParser,
        questions: IQuestionRepository,
        on_saved: Callable[[], object] | None = None,
    ) -> None:
        self._web_parser = web_parser
        self._answer_key_parser = answer_key_parser
        self._questions = questions
        self._on_saved = on_saved

    def execute(
        self,
        *,
        url: str,
        metadata: BoardMetadata,
        answer_key_text: str | None = None,
        exam_uid: str | None = None,
    ) -> list[ExtractedQuestion]:
        resolved_uid = exam_uid or _new_exam_uid()
        text = self._web_parser.extract_text_from_url(url)
        answer_key = (
            self._answer_key_parser.parse(answer_key_text)
            if answer_key_text and answer_key_text.strip()
            else None
        )
        pages = [ParsedPage(page_number=1, markdown_text=text)]
        extracted = WebHtmlParserStrategy().segment(pages, resolved_uid, metadata, answer_key)
        self._questions.save_many(extracted)
        if self._on_saved is not None:
            self._on_saved()
        return extracted


class ListExtractedQuestionsUseCase:
    def __init__(self, questions: IQuestionRepository) -> None:
        self._questions = questions

    def list_all(
        self,
        *,
        board: str | None = None,
        status: str | None = None,
        exam_uid: str | None = None,
    ) -> list[ExtractedQuestion]:
        return self._questions.list_all(board=board, status=status, exam_uid=exam_uid)

    def find_by_uid(self, uid: str) -> ExtractedQuestion | None:
        return self._questions.find_by_uid(uid)

    def update_answer_key(self, uid: str, entry: AnswerKeyEntry) -> ExtractedQuestion | None:
        return self._questions.update_answer_key(uid, entry)


class ManageLlmProfilesUseCase:
    def __init__(self, providers: ILlmProfileRepository) -> None:
        self._providers = providers

    def list_all(self) -> list[LlmProfile]:
        return self._providers.list_all()

    def save(self, profile: LlmProfile) -> LlmProfile:
        self._providers.save(profile)
        return profile

    def delete(self, profile_id: str) -> None:
        self._providers.delete(profile_id)

    def set_active(self, profile_id: str) -> None:
        self._providers.set_active(profile_id)

    def get_active(self) -> LlmProfile | None:
        return self._providers.get_active()
