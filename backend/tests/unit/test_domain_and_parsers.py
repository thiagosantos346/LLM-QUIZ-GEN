# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for domain value objects, question segmenter, answer-key parser and SQLite."""

from pathlib import Path

import pytest

from src.application.strategies.question_segmenter import GenericExamParserStrategy
from src.domain import (
    AlternativeMap,
    AnswerKeyEntry,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
    LlmProfile,
    ParsedPage,
)
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteQuestionRepository,
)


def test_latex_text_preserves_brl_currency_and_sanitizes_unbalanced() -> None:
    text = LatexText("Salário de R$ 1.500,00 com juros $i = 2\\%$ resulta em R$1.530,00.")
    assert text.has_formula is True
    assert LatexText("Valor líquido de R$ 250,00.").has_formula is False

    unbalanced = LatexText("Variável $PATH, regex a$ e fórmula quebrada $x^2")
    assert unbalanced.raw.count(r"\$") >= 3
    assert unbalanced.has_formula is False

    mixed = LatexText("Use $PATH e calcule $$x^2 + y^2$$ com R$ 100,00.")
    assert mixed.has_formula is True
    assert "$$x^2 + y^2$$" in mixed.raw
    assert r"\$PATH" in mixed.raw


def test_alternative_map_validates_keys_and_non_empty() -> None:
    alts = AlternativeMap.from_mapping({"b": "2", "a": "1"})
    assert alts.keys() == ("A", "B")
    with pytest.raises(ValueError):
        AlternativeMap.from_mapping({"A": "só uma"})
    with pytest.raises(ValueError):
        AlternativeMap.from_mapping({"A": "ok", "Z": "inválida"})


def test_llm_profile_rejects_invalid_url() -> None:
    with pytest.raises(ValueError, match="base_url"):
        LlmProfile(
            id="p1",
            name="Bad",
            kind="custom",
            base_url="ftp://bad",
            api_key="",
            model_id="m",
        )


def test_answer_key_parser_handles_valid_annulled_and_altered() -> None:
    raw = """
    01, A
    02 - ANULADA
    03: B (ALTERADA)
    04 C
    05 *
    06 CERTO
    07 ERRADO
    Item 11 12 13
    Gabarito D E C
    """
    parsed = PdfAnswerKeyParser().parse(raw)
    assert parsed[1] == AnswerKeyEntry(question_number=1, answer="A", status="valida")
    assert parsed[2] == AnswerKeyEntry(question_number=2, answer=None, status="anulada")
    assert parsed[3] == AnswerKeyEntry(question_number=3, answer="B", status="alterada")
    assert parsed[4] == AnswerKeyEntry(question_number=4, answer="C", status="valida")
    assert parsed[5] == AnswerKeyEntry(question_number=5, answer=None, status="anulada")
    assert parsed[6] == AnswerKeyEntry(question_number=6, answer="A", status="valida")
    assert parsed[7] == AnswerKeyEntry(question_number=7, answer="B", status="valida")
    assert parsed[11] == AnswerKeyEntry(question_number=11, answer="D", status="valida")
    assert parsed[12] == AnswerKeyEntry(question_number=12, answer="E", status="valida")
    assert parsed[13] == AnswerKeyEntry(question_number=13, answer="C", status="valida")


def test_segmenter_links_shared_associated_text_and_answer_key() -> None:
    md = """
    Texto para as questões 01 a 02
    A Administração Pública direta obedece ao princípio da legalidade.

    QUESTÃO 01
    Sobre o texto e o valor R$ 100,00, assinale a correta:
    A) Opção alfa
    B) Opção beta

    QUESTÃO 02
    A legalidade aplica-se apenas ao Executivo.
    """
    pages = [ParsedPage(page_number=1, markdown_text=md)]
    key = {
        1: AnswerKeyEntry(question_number=1, answer="A", status="valida"),
        2: AnswerKeyEntry(question_number=2, answer=None, status="anulada"),
    }
    questions = GenericExamParserStrategy().segment(
        pages=pages,
        exam_uid="exam-1",
        metadata=BoardMetadata(board="CEBRASPE", year=2025),
        answer_key=key,
    )
    assert len(questions) == 2
    assert questions[0].associated_text is not None
    assert "princípio da legalidade" in questions[0].associated_text
    assert questions[1].associated_text == questions[0].associated_text
    assert questions[0].status == "valida"
    assert questions[0].answer == "A"
    assert questions[1].alternatives.to_dict() == {"A": "Certo", "B": "Errado"}
    assert questions[1].status == "anulada"
    assert questions[1].answer is None


def test_sqlite_repositories_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    q_repo = SqliteQuestionRepository(db_path)
    q = ExtractedQuestion(
        uid="ex-q1",
        exam_uid="ex",
        original_number=1,
        metadata=BoardMetadata(board="FCC", year=2024, organ="TCE-GO"),
        associated_text=None,
        statement=LatexText("Calcule $1+1$."),
        alternatives=AlternativeMap.from_mapping({"A": "1", "B": "2"}),
    )
    q_repo.save_many([q])
    loaded = q_repo.find_by_uid("ex-q1")
    assert loaded is not None
    assert loaded.status == "pendente_gabarito"

    updated = q_repo.update_answer_key("ex-q1", AnswerKeyEntry(1, "B", "valida"))
    assert updated is not None
    assert updated.answer == "B"
    assert updated.status == "valida"

    p_repo = SqliteProviderRepository(db_path)
    assert len(p_repo.list_all()) == 3
    assert p_repo.get_active() is not None


def test_sqlite_hydration_handles_incomplete_alternatives_and_malformed_rows(
    tmp_path: Path,
) -> None:
    import sqlite3

    from src.presentation.dependencies import build_container
    from src.presentation.main import create_app

    db_path = tmp_path / "legacy.db"
    q_repo = SqliteQuestionRepository(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO extracted_questions (
              uid, exam_uid, original_number, board, statement, alternatives_json,
              status, assets_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("leg-0", "leg", 1, "FCC", "Enunciado 0 alts", "{}", "pendente_gabarito", "[]"),
        )
        conn.execute(
            """
            INSERT INTO extracted_questions (
              uid, exam_uid, original_number, board, statement, alternatives_json,
              status, assets_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "leg-1",
                "leg",
                2,
                "FCC",
                "Enunciado 1 alt",
                '{"A": "Unica"}',
                "pendente_gabarito",
                "[]",
            ),
        )
        conn.execute(
            """
            INSERT INTO extracted_questions (
              uid, exam_uid, original_number, board, statement, alternatives_json,
              status, assets_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("corrupt", "leg", 3, "FCC", "Corrompida", "not-json", "pendente_gabarito", "[]"),
        )

    items = q_repo.list_all()
    assert len(items) == 2
    assert all(item.is_incomplete for item in items)
    assert all(item.extraction_warning == "alternativas_incompletas" for item in items)
    assert q_repo.find_by_uid("corrupt") is None

    container = build_container(
        db_path=db_path,
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    app = create_app(container)
    assert app is not None
