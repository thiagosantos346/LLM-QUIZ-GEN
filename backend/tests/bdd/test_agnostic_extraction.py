# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for agnostic extraction and answer-key pairing."""

from pytest_bdd import given, parsers, scenarios, then, when

from src.application.strategies.question_segmenter import GenericExamParserStrategy
from src.domain import BoardMetadata, ExtractedQuestion, ParsedPage
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser

scenarios("agnostic_extraction.feature")


@given(
    "um caderno de prova com texto associado para as questões 1 a 2 e sem gabarito inicial",
    target_fixture="pages",
)
def exam_pages() -> list[ParsedPage]:
    md = """
    Texto para as questões 1 a 2
    O controle externo auxilia o Poder Legislativo.

    QUESTÃO 1
    Qual o papel constitucional do Tribunal de Contas?
    A) Julgar leis
    B) Auxiliar o controle externo

    QUESTÃO 2
    Assertiva que será anulada.
    A) Opção 1
    B) Opção 2
    """
    return [ParsedPage(page_number=1, markdown_text=md)]


@when(
    parsers.parse(
        'segmento as questões e aplico o gabarito com questão 1 "{ans1}" e questão 2 "{ans2}"'
    ),
    target_fixture="extracted",
)
def segment_and_pair(pages: list[ParsedPage], ans1: str, ans2: str) -> list[ExtractedQuestion]:
    key = PdfAnswerKeyParser().parse(f"1 {ans1}\n2 {ans2}")
    return GenericExamParserStrategy().segment(
        pages=pages,
        exam_uid="bdd-exam",
        metadata=BoardMetadata(board="FCC", year=2024),
        answer_key=key,
    )


@then(
    parsers.parse(
        'ambas as questões devem conter o texto associado e os status "{s1}" e "{s2}"'
    )
)
def verify_result(extracted: list[ExtractedQuestion], s1: str, s2: str) -> None:
    assert len(extracted) == 2
    assert extracted[0].associated_text is not None
    assert "controle externo" in extracted[0].associated_text
    assert extracted[1].associated_text == extracted[0].associated_text
    assert extracted[0].status == s1
    assert extracted[1].status == s2
