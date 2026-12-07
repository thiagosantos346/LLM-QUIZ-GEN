# SPDX-License-Identifier: AGPL-3.0-only
"""RAG Use Cases: indexing, hybrid syllabus mapping and weak-spot pyramid recommendations."""

from __future__ import annotations

from collections.abc import Sequence

from src.application.strategies.rag_strategies import (
    IRankingFusionStrategy,
    PyramidKnowledgeBoostStrategy,
    ReciprocalRankFusionStrategy,
    SyllabusNodeInput,
    SyllabusTreeFlattener,
)
from src.domain import (
    ExtractedQuestion,
    IEmbeddingGatewayPort,
    ILexicalSearchPort,
    IndexSyncStatus,
    IQuestionRepository,
    IVectorStorePort,
    PyramidMatchResult,
    SyllabusTopicQuery,
)


def build_semantic_document(question: ExtractedQuestion) -> str:
    """Builds a rich document from statement + correct alternative + visual description."""
    parts = [question.metadata.board, question.associated_text, question.statement.raw]
    if question.answer:
        correct_text = question.alternatives.to_dict().get(question.answer)
        if correct_text:
            parts.append(correct_text)
    if question.visual_description:
        parts.append(question.visual_description)
    return "\n".join(p.strip() for p in parts if p and p.strip())


class IndexQuestionsForRagUseCase:
    """Indexes SQLite questions idempotently into Vector Store + BM25."""

    def __init__(
        self,
        questions: IQuestionRepository,
        embeddings: IEmbeddingGatewayPort,
        vector_store: IVectorStorePort,
        lexical_search: ILexicalSearchPort,
    ) -> None:
        self._questions = questions
        self._embeddings = embeddings
        self._vectors = vector_store
        self._lexical = lexical_search

    def execute(self) -> IndexSyncStatus:
        all_questions = self._questions.list_all()
        if not all_questions:
            self._lexical.index_documents([], [])
            return IndexSyncStatus(
                total_questions=0,
                indexed_vectors=self._vectors.count(),
                pending_count=0,
                embedding_model=self._embeddings.model_name,
            )

        unique_by_uid = list({q.uid: q for q in all_questions}.values())
        ids = [q.uid for q in unique_by_uid]
        docs = [build_semantic_document(q) for q in unique_by_uid]
        metadatas = [
            {
                "board": q.metadata.board,
                "year": str(q.metadata.year or ""),
                "status": q.status,
                "exam_uid": q.exam_uid,
            }
            for q in unique_by_uid
        ]
        vectors = self._embeddings.embed_texts(docs)
        self._vectors.upsert_documents(ids, vectors, docs, metadatas)
        self._lexical.index_documents(ids, docs)

        indexed = self._vectors.count()
        return IndexSyncStatus(
            total_questions=len(unique_by_uid),
            indexed_vectors=indexed,
            pending_count=max(0, len(unique_by_uid) - indexed),
            embedding_model=self._embeddings.model_name,
        )

    def index_subset(self, subset: Sequence[ExtractedQuestion]) -> IndexSyncStatus:
        """Incrementally embeds `subset` into Vector Store and refreshes fast in-memory BM25."""
        unique_subset = list({q.uid: q for q in subset}.values())
        if unique_subset:
            sub_ids = [q.uid for q in unique_subset]
            sub_docs = [build_semantic_document(q) for q in unique_subset]
            sub_metas = [
                {
                    "board": q.metadata.board,
                    "year": str(q.metadata.year or ""),
                    "status": q.status,
                    "exam_uid": q.exam_uid,
                }
                for q in unique_subset
            ]
            vectors = self._embeddings.embed_texts(sub_docs)
            self._vectors.upsert_documents(sub_ids, vectors, sub_docs, sub_metas)

        all_questions = self._questions.list_all()
        if all_questions:
            self._lexical.index_documents(
                [q.uid for q in all_questions],
                [build_semantic_document(q) for q in all_questions],
            )
        else:
            self._lexical.index_documents([], [])

        indexed = self._vectors.count()
        return IndexSyncStatus(
            total_questions=len(all_questions),
            indexed_vectors=indexed,
            pending_count=max(0, len(all_questions) - indexed),
            embedding_model=self._embeddings.model_name,
        )

    def warm_lexical_index(self) -> int:
        """Fast in-memory BM25 warmup on boot without re-embedding persisted Chroma vectors."""
        all_questions = self._questions.list_all()
        if not all_questions:
            self._lexical.index_documents([], [])
            return 0
        unique_by_uid = list({q.uid: q for q in all_questions}.values())
        self._lexical.index_documents(
            [q.uid for q in unique_by_uid],
            [build_semantic_document(q) for q in unique_by_uid],
        )
        return len(unique_by_uid)

    def status(self) -> IndexSyncStatus:
        total = len(self._questions.list_all())
        indexed = self._vectors.count()
        return IndexSyncStatus(
            total_questions=total,
            indexed_vectors=indexed,
            pending_count=max(0, total - indexed),
            embedding_model=self._embeddings.model_name,
        )


class MapSyllabusToQuestionsUseCase:
    """Maps syllabus topics to bank questions using Hybrid RAG (Vector + BM25 + RRF + Pyramid)."""

    def __init__(
        self,
        questions: IQuestionRepository,
        embeddings: IEmbeddingGatewayPort,
        vector_store: IVectorStorePort,
        lexical_search: ILexicalSearchPort,
        *,
        fusion: IRankingFusionStrategy | None = None,
        pyramid_boost: PyramidKnowledgeBoostStrategy | None = None,
        flattener: SyllabusTreeFlattener | None = None,
    ) -> None:
        self._questions = questions
        self._embeddings = embeddings
        self._vectors = vector_store
        self._lexical = lexical_search
        self._fusion = fusion or ReciprocalRankFusionStrategy()
        self._pyramid = pyramid_boost or PyramidKnowledgeBoostStrategy()
        self._flattener = flattener or SyllabusTreeFlattener()

    def execute(
        self,
        topics: Sequence[SyllabusTopicQuery] | Sequence[SyllabusNodeInput],
        *,
        board: str | None = None,
        year: int | None = None,
        pyramid_only: bool = False,
        top_k_per_topic: int = 10,
    ) -> list[PyramidMatchResult]:
        if not topics:
            return []
        queries: list[SyllabusTopicQuery] = (
            self._flattener.flatten(topics)  # type: ignore[arg-type]
            if isinstance(topics[0], SyllabusNodeInput)
            else list(topics)  # type: ignore[arg-type]
        )
        if not queries:
            return []

        allowed_uids = {
            q.uid
            for q in self._questions.list_all(board=board)
            if year is None or q.metadata.year == year
        }
        if not allowed_uids:
            return []

        query_texts = [t.to_query_text() for t in queries]
        query_embeddings = self._embeddings.embed_texts(query_texts)

        per_question: dict[str, list[tuple[SyllabusTopicQuery, float, float, float]]] = {}
        for topic, q_vec in zip(queries, query_embeddings, strict=True):
            v_hits = [
                h
                for h in self._vectors.query_similar(q_vec, top_k=top_k_per_topic)
                if h.uid in allowed_uids
            ]
            l_hits = [
                h
                for h in self._lexical.search_bm25(
                    " ".join([topic.title, *topic.keywords]),
                    top_k=top_k_per_topic,
                )
                if h.uid in allowed_uids
            ]
            fused = self._fusion.fuse(v_hits, l_hits)
            for uid, (fused_score, vec_score, lex_score) in fused.items():
                per_question.setdefault(uid, []).append((topic, fused_score, vec_score, lex_score))

        ranked = self._pyramid.build_results(per_question)
        if pyramid_only:
            return [r for r in ranked if r.is_pyramid_question]
        return ranked


class RecommendStudyPyramidUseCase:
    """Recommends multi-topic questions targeting the student's weakest syllabus topics."""

    def __init__(self, mapper: MapSyllabusToQuestionsUseCase) -> None:
        self._mapper = mapper

    def execute(
        self,
        weak_topics: Sequence[SyllabusTopicQuery],
        *,
        limit: int = 5,
    ) -> list[PyramidMatchResult]:
        ranked = self._mapper.execute(weak_topics, pyramid_only=False)
        return ranked[:limit]
