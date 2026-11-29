# SPDX-License-Identifier: AGPL-3.0-only
"""Application Use Cases for grounded question generation, audit, regeneration and promotion."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Literal

from src.application.audit.quality_chain import QualityAuditChain
from src.application.strategies.board_emulation import BoardEmulationRegistry
from src.domain import (
    BoardMetadata,
    ExtractedQuestion,
    GeneratedQuestionDraft,
    IEmbeddingGatewayPort,
    IKnowledgeSourceRepository,
    ILlmProfileRepository,
    IQuestionRepository,
    IStructuredLlmPort,
    IVectorStorePort,
    KnowledgeSource,
)


def _chunk_text(text: str, max_chars: int = 700) -> list[str]:
    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paragraphs:
        if len(buf) + len(p) + 1 <= max_chars:
            buf = f"{buf}\n{p}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)
    return chunks or [text.strip()]


class IngestKnowledgeSourceUseCase:
    """Stores theoretical study material and indexes chunks into Chroma `knowledge_sources`."""

    def __init__(
        self,
        knowledge_repo: IKnowledgeSourceRepository,
        embeddings: IEmbeddingGatewayPort,
        knowledge_vectors: IVectorStorePort,
    ) -> None:
        self._repo = knowledge_repo
        self._embeddings = embeddings
        self._vectors = knowledge_vectors

    def execute(
        self,
        *,
        title: str,
        content: str,
        source_type: str = "text",
        source_id: str | None = None,
    ) -> KnowledgeSource:
        resolved_id = source_id or f"ks-{uuid.uuid4().hex[:8]}"
        src_type: Literal["text", "pdf"] = "pdf" if source_type == "pdf" else "text"
        source = KnowledgeSource(
            id=resolved_id,
            title=title,
            content=content,
            source_type=src_type,
            created_at=datetime.now(UTC).isoformat(),
        )
        self._repo.save_source(source)

        chunks = _chunk_text(content)
        ids = [f"{resolved_id}-c{idx}" for idx in range(len(chunks))]
        vectors = self._embeddings.embed_texts(chunks)
        metadatas = [{"source_id": resolved_id, "title": title} for _ in chunks]
        self._vectors.upsert_documents(ids, vectors, chunks, metadatas)
        return source

    def list_all(self) -> list[KnowledgeSource]:
        return self._repo.list_sources()


class GenerateAuditedQuestionsUseCase:
    """Generates board-emulated questions grounded in KnowledgeSources and runs AuditChain."""

    def __init__(
        self,
        knowledge_repo: IKnowledgeSourceRepository,
        questions_repo: IQuestionRepository,
        providers_repo: ILlmProfileRepository,
        embeddings: IEmbeddingGatewayPort,
        knowledge_vectors: IVectorStorePort,
        llm: IStructuredLlmPort,
        emulation: BoardEmulationRegistry | None = None,
    ) -> None:
        self._knowledge = knowledge_repo
        self._questions = questions_repo
        self._providers = providers_repo
        self._embeddings = embeddings
        self._vectors = knowledge_vectors
        self._llm = llm
        self._emulation = emulation or BoardEmulationRegistry()
        self._audit_chain = QualityAuditChain(llm)

    def execute(
        self,
        *,
        board: str,
        topic: str,
        bloom_level: str = "aplicar",
        quantity: int = 1,
        source_id: str | None = None,
    ) -> list[GeneratedQuestionDraft]:
        chunks = self._retrieve_chunks(topic=topic, source_id=source_id)
        if not chunks:
            raise ValueError("Cadastre ao menos uma Fonte Teórica antes de gerar questões.")

        strategy = self._emulation.get(board)
        few_shots = strategy.select_style_few_shots(self._questions, target_topic=topic, limit=3)
        system_prompt = strategy.build_system_prompt(
            topic=topic,
            bloom_level=bloom_level,
            quantity=quantity,
            style_few_shots=few_shots,
        )
        profile = self._providers.get_active()
        raw_drafts = self._llm.generate_questions(
            board=strategy.board_id,
            topic=topic,
            bloom_level=bloom_level,
            quantity=quantity,
            alternative_count=strategy.alternative_count,
            system_prompt=system_prompt,
            source_chunks=chunks,
            style_few_shots=few_shots,
            profile=profile,
        )

        audited: list[GeneratedQuestionDraft] = []
        for draft in raw_drafts:
            checked = self._audit_chain.run(draft, profile=profile)
            self._knowledge.save_draft(checked)
            audited.append(checked)
        return audited

    def _retrieve_chunks(self, *, topic: str, source_id: str | None) -> list[str]:
        if source_id:
            src = self._knowledge.find_source(source_id)
            return _chunk_text(src.content) if src else []

        sources = self._knowledge.list_sources()
        if not sources:
            return []
        if self._vectors.count() == 0:
            return [c for s in sources for c in _chunk_text(s.content)][:3]

        q_vec = self._embeddings.embed_texts([topic])[0]
        hits = self._vectors.query_similar(q_vec, top_k=3)
        all_chunks: dict[str, str] = {}
        for s in sources:
            for idx, chunk in enumerate(_chunk_text(s.content)):
                all_chunks[f"{s.id}-c{idx}"] = chunk
        matched = [all_chunks[h.uid] for h in hits if h.uid in all_chunks]
        return matched or list(all_chunks.values())[:3]


class RegenerateDistractorsUseCase:
    def __init__(
        self,
        knowledge_repo: IKnowledgeSourceRepository,
        providers_repo: ILlmProfileRepository,
        llm: IStructuredLlmPort,
    ) -> None:
        self._knowledge = knowledge_repo
        self._providers = providers_repo
        self._llm = llm
        self._audit_chain = QualityAuditChain(llm)

    def execute(self, draft_id: str) -> GeneratedQuestionDraft:
        draft = self._knowledge.find_draft(draft_id)
        if draft is None:
            raise ValueError(f"Draft {draft_id} not found.")
        weak = draft.audit_report.weak_distractor_letters if draft.audit_report else ()
        profile = self._providers.get_active()
        updated = self._llm.regenerate_weak_distractors(draft, weak, profile)
        re_audited = self._audit_chain.run(updated, profile=profile)
        self._knowledge.save_draft(re_audited)
        return re_audited


class PromoteDraftToQuestionBankUseCase:
    def __init__(
        self,
        knowledge_repo: IKnowledgeSourceRepository,
        questions_repo: IQuestionRepository,
        on_promoted: Callable[[], object] | None = None,
    ) -> None:
        self._knowledge = knowledge_repo
        self._questions = questions_repo
        self._on_promoted = on_promoted

    def execute(self, draft_id: str) -> ExtractedQuestion:
        draft = self._knowledge.find_draft(draft_id)
        if draft is None:
            raise ValueError(f"Draft {draft_id} not found.")
        if draft.audit_report and not draft.audit_report.approved:
            raise ValueError("Apenas rascunhos aprovados na auditoria podem ser promovidos.")

        uid = draft.promoted_question_uid or f"gen-{draft.id}"
        question = ExtractedQuestion(
            uid=uid,
            exam_uid="generated-bank",
            original_number=1,
            metadata=BoardMetadata(
                board=draft.board,
                year=datetime.now(UTC).year,
                organ="IA Auditada",
                role=draft.topic,
            ),
            associated_text=None,
            statement=draft.stem,
            alternatives=draft.alternatives,
            answer=draft.correct_option,
            status="valida",
            visual_description=f"Evidência: {draft.evidence_quote}",
        )
        self._questions.save_many([question])
        self._knowledge.save_draft(replace(draft, promoted_question_uid=uid))
        if self._on_promoted is not None:
            self._on_promoted()
        return question
