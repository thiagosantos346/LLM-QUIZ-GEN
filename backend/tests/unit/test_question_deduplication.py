# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for root-cause cross-exam question deduplication on SQLite persistence."""

from __future__ import annotations

from pathlib import Path

from src.domain import AlternativeMap, BoardMetadata, ExtractedQuestion, LatexText
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteQuestionRepository,
    compute_question_content_hash,
)


def _make_q(
    uid: str,
    exam_uid: str,
    statement: str,
    *,
    board: str = "FGV",
    answer: str | None = "A",
    status: str = "valida",
    alts: dict[str, str] | None = None,
) -> ExtractedQuestion:
    alt_map = AlternativeMap.from_mapping(
        alts or {"A": "Alpha", "B": "Beta", "C": "Gamma", "D": "Delta", "E": "Epsilon"}
    )
    return ExtractedQuestion(
        uid=uid,
        exam_uid=exam_uid,
        original_number=16,
        metadata=BoardMetadata(board=board, year=2024, role="Analista"),
        associated_text=None,
        statement=LatexText(statement),
        alternatives=alt_map,
        answer=answer,
        status=status,  # type: ignore[arg-type]
    )


def test_save_many_eliminates_cross_exam_duplicates_and_upgrades_metadata(tmp_path: Path) -> None:
    repo = SqliteQuestionRepository(tmp_path / "dedup.db")
    stmt = (
        "Ao compulsar a Lei nº 5.810/1994 do Estado do Pará, que dispõe sobre o "
        "Regime Jurídico Único dos Servidores Públicos Civis."
    )

    # First exam saves with lower-quality metadata ("Desconhecida", no answer)
    q_low = _make_q(
        "exam-a0128c19-q16",
        "exam-a0128c19",
        stmt,
        board="Desconhecida",
        answer=None,
        status="pendente_gabarito",
    )
    repo.save_many([q_low])
    assert len(repo.list_all()) == 1

    # Second exam has the exact same question (with minor punctuation/case variance) + FGV + answer
    q_high = _make_q(
        "exam-a38cc3cb-q16",
        "exam-a38cc3cb",
        stmt.upper(),
        board="FGV",
        answer="C",
        status="valida",
    )
    repo.save_many([q_high])

    all_saved = repo.list_all()
    assert len(all_saved) == 1
    assert all_saved[0].uid == "exam-a0128c19-q16"
    assert all_saved[0].metadata.board == "FGV"
    assert all_saved[0].answer == "C"

    # Third exam with lower quality is silently skipped
    q_dup_low = _make_q(
        "exam-99999999-q16",
        "exam-99999999",
        stmt,
        board="Desconhecida",
        answer=None,
        status="pendente_gabarito",
    )
    repo.save_many([q_dup_low])
    all_saved = repo.list_all()
    assert len(all_saved) == 1
    assert all_saved[0].metadata.board == "FGV"
    assert all_saved[0].answer == "C"


def test_short_statements_do_not_collide_when_alternatives_differ() -> None:
    h1 = compute_question_content_hash(
        "Assinale a afirmativa correta:", {"A": "O Brasil é uma república.", "B": "Outra."}
    )
    h2 = compute_question_content_hash(
        "Assinale a afirmativa correta:", {"A": "SQL é uma linguagem declarativa.", "B": "Outra."}
    )
    assert h1 != h2
