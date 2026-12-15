# SPDX-License-Identifier: AGPL-3.0-only
"""Phase 4: Dual-mode question generation (EDITAL_TOPIC | CUSTOM_PROMPT) & human review workflow."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from src.application.audit.quality_chain import QualityAuditChain
from src.application.services.board_stylometry_service import BoardStylometryService
from src.application.services.official_web_research_service import OfficialWebResearchService
from src.application.strategies.board_emulation import BoardEmulationRegistry
from src.domain import (
    AlternativeMap,
    BoardMetadata,
    ExtractedQuestion,
    GeneratedQuestionDraft,
    IEmbeddingGatewayPort,
    IKnowledgeSourceRepository,
    ILlmProfileRepository,
    IQuestionRepository,
    IStructuredLlmPort,
    IVectorStorePort,
    LatexText,
)
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

GenerationMode = Literal["EDITAL_TOPIC", "CUSTOM_PROMPT"]
ReviewAction = Literal["APPROVE", "EDIT", "DISCARD"]


def _find_topic_in_nodes(
    nodes: list[dict[str, Any]], topic_id: str, parent_title: str = ""
) -> tuple[str, str] | None:
    for node in nodes:
        nid = str(node.get("id", "")).strip()
        title = str(node.get("title", "")).strip()
        if nid == topic_id:
            return title, parent_title or title
        children = node.get("children") or []
        if isinstance(children, list):
            hit = _find_topic_in_nodes(children, topic_id, parent_title=parent_title or title)
            if hit is not None:
                return hit
    return None


@dataclass(frozen=True)
class GeneratedReviewItem:
    question: ExtractedQuestion
    draft: GeneratedQuestionDraft


class DualModeGenerateQuestionsUseCase:
    """Generates questions via EDITAL_TOPIC or CUSTOM_PROMPT, always starting as PENDING_REVIEW."""

    def __init__(
        self,
        *,
        knowledge_repo: IKnowledgeSourceRepository,
        questions_repo: IQuestionRepository,
        providers_repo: ILlmProfileRepository,
        notices_repo: SqlitePublicNoticeRepository,
        embeddings: IEmbeddingGatewayPort,
        knowledge_vectors: IVectorStorePort,
        llm: IStructuredLlmPort,
        emulation: BoardEmulationRegistry | None = None,
        stylometry: BoardStylometryService | None = None,
        web_research: OfficialWebResearchService | None = None,
    ) -> None:
        self._knowledge = knowledge_repo
        self._questions = questions_repo
        self._providers = providers_repo
        self._notices = notices_repo
        self._embeddings = embeddings
        self._vectors = knowledge_vectors
        self._llm = llm
        self._emulation = emulation or BoardEmulationRegistry()
        self._stylometry = stylometry
        self._web_research = web_research
        self._audit_chain = QualityAuditChain(llm)

    def execute(
        self,
        *,
        mode: GenerationMode,
        banca: str = "FCC",
        count: int = 1,
        bloom_level: str = "aplicar",
        public_notice_id: str | None = None,
        topic_id: str | None = None,
        prompt: str | None = None,
        methodologies: list[str] | None = None,
        use_web_research: bool = True,
    ) -> list[GeneratedReviewItem]:
        if count < 1 or count > 10:
            raise ValueError("count deve estar entre 1 e 10.")

        resolved_topic_id: str | None = None
        resolved_discipline: str = "Geral"
        topic_label: str = "Geral"
        chunks: list[str] = []

        if mode == "EDITAL_TOPIC":
            if not topic_id or not topic_id.strip():
                raise ValueError("Informe topic_id no modo EDITAL_TOPIC.")
            resolved_topic_id = topic_id.strip()
            notice = self._find_notice(public_notice_id)
            if notice is not None:
                hit = _find_topic_in_nodes(
                    notice.get("extracted_nodes", []), resolved_topic_id
                )
                if hit is not None:
                    topic_label, resolved_discipline = hit
                else:
                    topic_label = resolved_topic_id
                    resolved_discipline = str(notice.get("title") or "Edital")
            else:
                topic_label = resolved_topic_id
                resolved_discipline = resolved_topic_id

            if use_web_research and self._web_research is not None:
                official_sources = self._web_research.research_topic(
                    topic=topic_label,
                    discipline=resolved_discipline,
                    max_sources=3,
                )
                for src in official_sources:
                    chunks.append(src.to_chunk())

            # Append clean local theoretical RAG chunks (skip raw exam-cover dumps)
            rag_chunks = [
                c
                for c in self._retrieve_knowledge_chunks(topic_label)
                if "pcimarkpci" not in c.lower() and "www.pciconcursos" not in c.lower()
            ]
            if rag_chunks:
                chunks.extend(rag_chunks)

            if not chunks:
                chunks = [
                    f"Tópico oficial do edital: {topic_label} (Disciplina: {resolved_discipline}). "
                    f"Elabore questão técnica e rigorosa EXCLUSIVAMENTE sobre este tópico no "
                    f"padrão de escrita da banca {banca}."
                ]
        else:
            if not prompt or not prompt.strip():
                raise ValueError("Informe prompt no modo CUSTOM_PROMPT.")
            clean_prompt = prompt.strip()
            topic_label = clean_prompt[:80]
            resolved_discipline = "Prompt Livre"
            chunks = [clean_prompt]

        profile = self._providers.get_active()
        strategy = self._emulation.get(banca)
        if self._stylometry is not None:
            twin_block, few_shots, _style_meta = self._stylometry.build_twin_prompt_block(
                board=strategy.board_id,
                topic=topic_label,
                discipline=resolved_discipline,
                methodology_ids=methodologies,
            )
            system_prompt = strategy.build_system_prompt(
                topic=topic_label,
                bloom_level=bloom_level,
                quantity=count,
                style_few_shots=few_shots,
            )
            system_prompt = f"{system_prompt}\n\n{twin_block}"
        else:
            few_shots = strategy.select_style_few_shots(
                self._questions, target_topic=topic_label, limit=3
            )
            system_prompt = strategy.build_system_prompt(
                topic=topic_label,
                bloom_level=bloom_level,
                quantity=count,
                style_few_shots=few_shots,
            )
        if mode == "CUSTOM_PROMPT" and prompt:
            system_prompt = (
                f"{system_prompt}\n\nDIRETRIZ EXPLÍCITA DO USUÁRIO:\n{prompt.strip()}"
            )

        raw_drafts = self._llm.generate_questions(
            board=strategy.board_id,
            topic=topic_label,
            bloom_level=bloom_level,
            quantity=count,
            alternative_count=strategy.alternative_count,
            system_prompt=system_prompt,
            source_chunks=chunks,
            style_few_shots=few_shots,
            profile=profile,
        )

        results: list[GeneratedReviewItem] = []
        for idx, raw_draft in enumerate(raw_drafts):
            draft_id = raw_draft.id or f"gen-{uuid.uuid4().hex[:8]}"
            checked = self._audit_chain.run(raw_draft, profile=profile)
            audited = replace(checked, id=draft_id)
            self._knowledge.save_draft(audited)

            question = ExtractedQuestion(
                uid=draft_id,
                exam_uid=f"generated-{mode.lower()}",
                original_number=idx + 1,
                metadata=BoardMetadata(board=banca, year=2026, organ="IA Curadoria"),
                associated_text=None,
                statement=audited.stem,
                alternatives=audited.alternatives,
                answer=audited.correct_option,
                status="valida",
                assets=(),
                visual_description=f"Evidência: {audited.evidence_quote}",
                edital_topic_id=resolved_topic_id,
                discipline=resolved_discipline,
                adherence_score=1.0 if mode == "EDITAL_TOPIC" else None,
                review_status="PENDING_REVIEW",
            )
            self._questions.save_many([question])
            results.append(GeneratedReviewItem(question=question, draft=audited))

        return results

    def _find_notice(self, public_notice_id: str | None) -> dict[str, Any] | None:
        notices = self._notices.list_all()
        if not notices:
            return None
        if public_notice_id:
            for n in notices:
                if n.get("id") == public_notice_id:
                    return n
        return notices[0]

    def _retrieve_knowledge_chunks(self, topic: str) -> list[str]:
        sources = self._knowledge.list_sources()
        if not sources:
            return []
        try:
            q_vec = self._embeddings.embed_texts([topic])[0]
            hits = self._vectors.query_similar(q_vec, top_k=3)
            by_id = {f"{s.id}-c0": s.content[:900] for s in sources}
            matched = [by_id[h.uid] for h in hits if h.uid in by_id]
            if matched:
                return matched
        except Exception:
            pass
        return [sources[0].content[:900]]


class ReviewQuestionUseCase:
    """Phase 4: Approves, edits inline, or discards a PENDING_REVIEW question."""

    def __init__(
        self,
        questions_repo: IQuestionRepository,
        on_approved: Callable[[], object] | None = None,
    ) -> None:
        self._questions = questions_repo
        self._on_approved = on_approved

    def execute(
        self,
        uid: str,
        *,
        action: ReviewAction,
        statement: str | None = None,
        alternatives: dict[str, str] | None = None,
        answer: str | None = None,
        discipline: str | None = None,
        edital_topic_id: str | None = None,
    ) -> ExtractedQuestion:
        existing = self._questions.find_by_uid(uid)
        if existing is None:
            raise ValueError("Questão não encontrada.")

        new_statement = (
            LatexText(statement.strip())
            if statement and statement.strip()
            else existing.statement
        )
        new_alts = (
            AlternativeMap.from_mapping(alternatives)
            if alternatives is not None and len(alternatives) >= 2
            else existing.alternatives
        )
        new_answer = answer.strip().upper() if answer and answer.strip() else existing.answer
        new_discipline = (
            discipline.strip() if discipline and discipline.strip() else existing.discipline
        )
        new_topic_id = (
            edital_topic_id.strip()
            if edital_topic_id and edital_topic_id.strip()
            else existing.edital_topic_id
        )

        if action == "APPROVE":
            next_review: Literal["PENDING_REVIEW", "APPROVED", "DISCARDED"] = "APPROVED"
        elif action == "DISCARD":
            next_review = "DISCARDED"
        else:
            next_review = existing.review_status

        updated = replace(
            existing,
            statement=new_statement,
            alternatives=new_alts,
            answer=new_answer,
            discipline=new_discipline,
            edital_topic_id=new_topic_id,
            review_status=next_review,
        )
        self._questions.save_many([updated])
        if action == "APPROVE" and self._on_approved is not None:
            self._on_approved()
        return updated
