# SPDX-License-Identifier: AGPL-3.0-only
"""GoF Strategies & Composite traversal for hybrid RAG ranking and Knowledge Pyramid scoring."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from src.domain import LexicalHit, PyramidMatchResult, SyllabusTopicQuery, TopicAdherence, VectorHit


@dataclass(frozen=True)
class SyllabusNodeInput:
    """Tree node input for SyllabusTreeFlattener (Composite traversal)."""

    id: str
    title: str
    children: Sequence[SyllabusNodeInput] = ()


class SyllabusTreeFlattener:
    """Composite/Tree traversal: flattens hierarchical syllabus nodes with parent axis context."""

    def flatten(
        self,
        nodes: Sequence[SyllabusNodeInput],
        parent_axis: str | None = None,
    ) -> list[SyllabusTopicQuery]:
        result: list[SyllabusTopicQuery] = []
        for node in nodes:
            if node.children:
                result.extend(self.flatten(node.children, parent_axis=node.title))
            else:
                result.append(
                    SyllabusTopicQuery(
                        topic_id=node.id,
                        title=node.title,
                        parent_axis=parent_axis,
                    )
                )
        return result


class IRankingFusionStrategy(ABC):
    """Strategy Pattern: fuses vector and lexical rankings into a unified score per question."""

    @abstractmethod
    def fuse(
        self,
        vector_hits: list[VectorHit],
        lexical_hits: list[LexicalHit],
    ) -> dict[str, tuple[float, float, float]]:
        """Returns `{uid: (fused_score, vector_score, lexical_score)}`."""


class ReciprocalRankFusionStrategy(IRankingFusionStrategy):
    """Reciprocal Rank Fusion (RRF): `weight / (k + rank)` for vector + BM25 rankings."""

    def __init__(
        self,
        *,
        k: int = 60,
        vector_weight: float = 1.0,
        lexical_weight: float = 1.2,
    ) -> None:
        self._k = k
        self._vector_weight = vector_weight
        self._lexical_weight = lexical_weight

    def fuse(
        self,
        vector_hits: list[VectorHit],
        lexical_hits: list[LexicalHit],
    ) -> dict[str, tuple[float, float, float]]:
        scores: dict[str, list[float]] = {}
        for rank, v_hit in enumerate(vector_hits, start=1):
            entry = scores.setdefault(v_hit.uid, [0.0, 0.0, 0.0])
            entry[0] += self._vector_weight / (self._k + rank)
            entry[1] = max(entry[1], v_hit.score)

        for rank, l_hit in enumerate(lexical_hits, start=1):
            entry = scores.setdefault(l_hit.uid, [0.0, 0.0, 0.0])
            entry[0] += self._lexical_weight / (self._k + rank)
            entry[2] = max(entry[2], l_hit.score)

        return {uid: (vals[0], vals[1], vals[2]) for uid, vals in scores.items()}


class PyramidKnowledgeBoostStrategy:
    """Applies a relevance multiplier when a question covers >= 2 syllabus topics."""

    def __init__(
        self,
        *,
        adherence_threshold: float = 0.015,
        min_vector_score: float = 0.50,
        multi_topic_boost: float = 0.35,
    ) -> None:
        self._threshold = adherence_threshold
        self._min_vector_score = min_vector_score
        self._boost = multi_topic_boost

    def build_results(
        self,
        per_topic_scores: dict[str, list[tuple[SyllabusTopicQuery, float, float, float]]],
    ) -> list[PyramidMatchResult]:
        results: list[PyramidMatchResult] = []
        for uid, entries in per_topic_scores.items():
            qualifying = [
                (topic, fused, vec, lex)
                for topic, fused, vec, lex in entries
                if lex > 0.0 or (fused >= self._threshold and vec >= self._min_vector_score)
            ]
            if not qualifying:
                continue
            qualifying.sort(key=lambda item: item[1], reverse=True)
            matched_topics = tuple(
                TopicAdherence(topic_id=t.topic_id, title=t.title, score=round(fused, 4))
                for t, fused, _, _ in qualifying
            )
            is_pyramid = len(matched_topics) >= 2
            base_score = sum(item[1] for item in qualifying[:3])
            multiplier = 1.0 + (self._boost * (len(matched_topics) - 1) if is_pyramid else 0.0)
            overall = round(base_score * multiplier, 4)
            best_vec = max(item[2] for item in qualifying)
            best_lex = max(item[3] for item in qualifying)
            results.append(
                PyramidMatchResult(
                    question_uid=uid,
                    overall_score=overall,
                    vector_score=round(best_vec, 4),
                    lexical_score=round(best_lex, 4),
                    matched_topics=matched_topics,
                    is_pyramid_question=is_pyramid,
                )
            )
        results.sort(
            key=lambda r: (
                r.is_pyramid_question,
                len(r.matched_topics),
                r.overall_score,
                r.lexical_score,
                r.vector_score,
            ),
            reverse=True,
        )
        return results
