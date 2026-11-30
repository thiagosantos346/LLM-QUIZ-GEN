# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for Stage 5.5: FCC/PCI layout cleanup, A-E splitting, and image filtering."""

from __future__ import annotations

from pathlib import Path

from src.application.strategies.question_segmenter import TwoColumnExamParserStrategy
from src.domain import BoardMetadata, ParsedPage
from src.infrastructure.parsers.pdf_parser import PyMuPdfFallbackParser
from tests.fixtures.fcc_sample import build_fcc_trt24_pdf


def test_fcc_trt24_strips_watermarks_extracts_5_alternatives_and_discards_rascunho(
    tmp_path: Path,
) -> None:
    pdf_bytes = build_fcc_trt24_pdf(include_diagram_in_q3=False)
    assets_dir = tmp_path / "assets"
    parser = PyMuPdfFallbackParser()
    pages = parser.parse_pdf(pdf_bytes, "fcc-trt24", assets_dir)

    assert len(pages) == 1
    assert list(assets_dir.glob("*.png")) == []

    strategy = TwoColumnExamParserStrategy()
    questions = strategy.segment(
        pages,
        "fcc-trt24",
        BoardMetadata(board="FCC", year=2024, organ="TRT24"),
    )
    assert [q.original_number for q in questions] == [1, 2, 3, 4]

    for q in questions:
        joined = f"{q.associated_text or ''}\n{q.statement.raw}\n" + "\n".join(
            q.alternatives.to_dict().values()
        )
        assert "pciconcursos" not in joined.lower()
        assert "pcimarkpci" not in joined.lower()
        assert "caderno de prova" not in joined.lower()
        assert "trt24-conhecimentos gerais" not in joined.lower()
        assert q.alternatives.keys() == ("A", "B", "C", "D", "E")
        assert q.alternatives.to_dict()["A"] != "Certo"
        assert q.extraction_warning is None
        assert q.assets == ()
        assert q.associated_text is not None
        assert "transformação digital no Judiciário" in q.associated_text
        assert "1. De acordo com o texto" not in q.associated_text


def test_diagram_in_q3_is_linked_only_to_q3_and_rascunho_is_ignored(tmp_path: Path) -> None:
    pdf_bytes = build_fcc_trt24_pdf(include_diagram_in_q3=True)
    assets_dir = tmp_path / "assets"
    parser = PyMuPdfFallbackParser()
    pages = parser.parse_pdf(pdf_bytes, "fcc-trt24-diag", assets_dir)

    saved = list(assets_dir.glob("*.png"))
    assert len(saved) == 1

    questions = TwoColumnExamParserStrategy().segment(
        pages,
        "fcc-trt24-diag",
        BoardMetadata(board="FCC", year=2024, organ="TRT24"),
    )
    by_num = {q.original_number: q for q in questions}
    assert by_num[1].assets == ()
    assert by_num[2].assets == ()
    assert len(by_num[3].assets) == 1
    assert by_num[4].assets == ()


def test_objective_question_with_missing_alternatives_never_fakes_certo_errado() -> None:
    pages = [
        ParsedPage(
            page_number=1,
            markdown_text="1. Questão objetiva sem alternativas legíveis no OCR.",
        )
    ]
    questions = TwoColumnExamParserStrategy().segment(
        pages,
        "fcc-incomplete",
        BoardMetadata(board="FCC", year=2024),
    )
    assert len(questions) == 1
    assert questions[0].extraction_warning == "alternativas_incompletas"
    assert questions[0].alternatives.keys() == ()
