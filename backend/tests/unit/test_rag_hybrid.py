# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for Hybrid RAG (BM25 + Chroma + RRF + Knowledge Pyramid)."""

from __future__ import annotations

from pathlib import Path

from src.application.strategies.rag_strategies import (
    PyramidKnowledgeBoostStrategy,
    ReciprocalRankFusionStrategy,
    SyllabusNodeInput,
    SyllabusTreeFlattener,
)
from src.application.use_cases.rag_use_cases import (
    IndexQuestionsForRagUseCase,
    MapSyllabusToQuestionsUseCase,
)
from src.domain import (
    AlternativeMap,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
    SyllabusTopicQuery,
)
from src.infrastructure.persistence.sqlite_repositories import SqliteQuestionRepository
from src.infrastructure.rag.lexical_search import Bm25LexicalSearchAdapter
from src.infrastructure.rag.openai_embeddings import DeterministicHashEmbeddingAdapter
from src.infrastructure.rag.vector_store import ChromaVectorStoreAdapter


def _make_q(
    uid: str,
    num: int,
    statement: str,
    correct_text: str,
    board: str = "FGV",
    year: int = 2025,
) -> ExtractedQuestion:
    return ExtractedQuestion(
        uid=uid,
        exam_uid="rag-test",
        original_number=num,
        metadata=BoardMetadata(board=board, year=year),
        associated_text=None,
        statement=LatexText(statement),
        alternatives=AlternativeMap.from_mapping({"A": "Distrator plausível", "B": correct_text}),
        answer="B",
        status="valida",
    )


def test_bm25_finds_exact_statute_and_resolution_numbers(tmp_path: Path) -> None:
    db = tmp_path / "rag.db"
    repo = SqliteQuestionRepository(db)
    q_lei = _make_q(
        "q-lei",
        1,
        "Sobre a contratação de soluções de TIC conforme a Lei 14.133/2021:",
        "Exige estudo técnico preliminar e planejamento formal.",
    )
    q_res = _make_q(
        "q-res",
        2,
        "A Resolução Normativa 13/2016 do TCE-GO institui qual órgão?",
        "Comitê Estratégico de Tecnologia da Informação (CETI).",
    )
    q_other = _make_q(
        "q-other",
        3,
        "Sobre planejamento institucional no setor público:",
        "Define metas anuais da organização.",
    )
    repo.save_many([q_lei, q_res, q_other])

    embedder = DeterministicHashEmbeddingAdapter()
    chroma = ChromaVectorStoreAdapter(tmp_path / "chroma", collection_name="test_bm25")
    bm25 = Bm25LexicalSearchAdapter()
    IndexQuestionsForRagUseCase(repo, embedder, chroma, bm25).execute()

    lei_hits = bm25.search_bm25("Lei 14.133/2021")
    assert lei_hits[0].uid == "q-lei"

    res_hits = bm25.search_bm25("Resolução Normativa 13/2016")
    assert res_hits[0].uid == "q-res"


def test_pyramid_boost_ranks_multi_topic_question_above_single_topic(tmp_path: Path) -> None:
    db = tmp_path / "rag2.db"
    repo = SqliteQuestionRepository(db)
    q_multi = _make_q(
        "q-multi",
        1,
        "Como o framework COBIT 2019 se integra à contratação de TIC prevista na Lei 14.133/2021?",
        "Alinha governança de TI ao planejamento exigido pela Lei 14.133/2021.",
    )
    q_single = _make_q(
        "q-single",
        2,
        "No COBIT 2019, o domínio EDM trata de:",
        "Avaliar, dirigir e monitorar a governança corporativa de TI.",
    )
    repo.save_many([q_single, q_multi])

    embedder = DeterministicHashEmbeddingAdapter()
    chroma = ChromaVectorStoreAdapter(tmp_path / "chroma2", collection_name="test_pyramid")
    bm25 = Bm25LexicalSearchAdapter()
    IndexQuestionsForRagUseCase(repo, embedder, chroma, bm25).execute()

    topics = [
        SyllabusTopicQuery("t-cobit", "Boas práticas COBIT 2019", parent_axis="Governança de TI"),
        SyllabusTopicQuery(
            "t-lei",
            "Contratação de soluções de TIC Lei 14.133/2021",
            parent_axis="Governança de TI",
        ),
    ]
    mapper = MapSyllabusToQuestionsUseCase(
        repo,
        embedder,
        chroma,
        bm25,
        fusion=ReciprocalRankFusionStrategy(),
        pyramid_boost=PyramidKnowledgeBoostStrategy(),
    )
    ranked = mapper.execute(topics)
    assert ranked[0].question_uid == "q-multi"
    assert ranked[0].is_pyramid_question is True
    assert len(ranked[0].matched_topics) == 2


def test_syllabus_tree_flattener_preserves_parent_axis() -> None:
    tree = [
        SyllabusNodeInput(
            id="gov",
            title="Governança de TI",
            children=[SyllabusNodeInput(id="gov-1", title="COBIT 2019")],
        )
    ]
    flat = SyllabusTreeFlattener().flatten(tree)
    assert len(flat) == 1
    assert flat[0].parent_axis == "Governança de TI"
    assert "Governança de TI COBIT 2019" in flat[0].to_query_text()
