# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for the multi-cargo, multi-layout PdfAnswerKeyParser."""

from __future__ import annotations

import pymupdf

from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser


def _build_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    try:
        for text in pages:
            page = doc.new_page()
            page.insert_text((40, 50), text, fontsize=10)
        return bytes(doc.tobytes())
    finally:
        doc.close()


def test_stacked_vertical_runs_and_multi_cargo_fgv_selection() -> None:
    """FGV stacked 1-token-per-line layout picks the exact matching Cargo + Tipo 1."""
    page_1 = "\n".join(
        [
            "TRIBUNAL DE JUSTIÇA DE MATO GROSSO",
            "TÉCNICO JUDICIÁRIO – PROVA TIPO 1 (BRANCA)",
            "1",
            "2",
            "3",
            "4",
            "5",
            "A",
            "A",
            "A",
            "A",
            "A",
            "TÉCNICO JUDICIÁRIO – PROVA TIPO 2 (VERDE)",
            "1",
            "2",
            "3",
            "4",
            "5",
            "B",
            "B",
            "B",
            "B",
            "B",
        ]
    )
    page_2 = "\n".join(
        [
            "ANALISTA JUDICIÁRIO - TECNOLOGIA DA INFORMAÇÃO – PROVA TIPO 1 (BRANCA)",
            "1",
            "2",
            "3",
            "4",
            "5",
            "D",
            "E",
            "C",
            "B",
            "*",
            "ANALISTA JUDICIÁRIO - TECNOLOGIA DA INFORMAÇÃO – PROVA TIPO 2 (VERDE)",
            "1",
            "2",
            "3",
            "4",
            "5",
            "E",
            "E",
            "E",
            "E",
            "E",
        ]
    )
    pdf_bytes = _build_pdf([page_1, page_2])
    parser = PdfAnswerKeyParser()

    entries = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-tecnologia-da-informacao-tj-mt-fgv-2024___prova.pdf",
        exam_header="ANALISTA JUDICIÁRIO - TECNOLOGIA DA INFORMAÇÃO - TIPO 1 BRANCA",
    )
    assert entries[1].answer == "D"
    assert entries[2].answer == "E"
    assert entries[3].answer == "C"
    assert entries[4].answer == "B"
    assert entries[5].answer is None
    assert entries[5].status == "anulada"


def test_alternating_two_line_pairs_fumarc_and_caderno_matching() -> None:
    """FUMARC alternating `01\\nB` pairs select the exact matching Cargo / Caderno."""
    page_1 = "\n".join(
        [
            "GABARITO OFICIAL",
            "CADERNO 201",
            "Analista Judiciário – Judiciária – Oficial de Justiça",
            "01",
            "A",
            "02",
            "A",
            "03",
            "A",
        ]
    )
    page_2 = "\n".join(
        [
            "GABARITO OFICIAL",
            "CADERNO 225",
            "Analista Judiciário – Apoio Especializado – Tecnologia da Informação",
            "01",
            "B",
            "02",
            "D",
            "03",
            "E",
        ]
    )
    pdf_bytes = _build_pdf([page_1, page_2])
    parser = PdfAnswerKeyParser()

    entries = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-apoio-especializado-tecnologia-da-informacao-trt-3-fumarc.pdf",
    )
    assert [entries[i].answer for i in (1, 2, 3)] == ["B", "D", "E"]


def test_fcc_cargo_code_selection_with_underscores_in_filename() -> None:
    """FCC `prova_t20_tipo_001.pdf` matches Cargo T20 even with underscores around code."""
    page_1 = "\n".join(
        [
            "Cargo ou opção A01 - ANALISTA JUDICIÁRIO - ÁREA JUDICIÁRIA",
            "Tipo gabarito 1",
            "001 - A",
            "002 - A",
            "003 - A",
            "Cargo ou opção T20 - AN JUD-ÁREA APOIO ESP - ESP TEC DA INFORMAÇÃO",
            "Tipo gabarito 1",
            "001 - C",
            "002 - E",
            "003 - B",
        ]
    )
    pdf_bytes = _build_pdf([page_1])
    parser = PdfAnswerKeyParser()

    entries = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-tecnologia-da-informacao-trt-6-fcc___prova_t20_tipo_001.pdf",
    )
    assert [entries[i].answer for i in (1, 2, 3)] == ["C", "E", "B"]


def test_cebraspe_zero_padding_ce_to_ab_and_conhecimentos_basicos_merge() -> None:
    """CEBRASPE strips leading/trailing 0s, maps C/E -> A/B, and merges Básicos + Específicos."""
    page_basicos = "\n".join(
        [
            "CONHECIMENTOS BÁSICOS SOMENTE PARA OS CARGOS 3 e 18",
            "0",
            "0",
            "Item",
            "1",
            "2",
            "3",
            "4",
            "5",
            "C",
            "E",
            "C",
            "X",
            "E",
            "Gabarito",
        ]
    )
    page_esp = "\n".join(
        [
            "CARGO 18: ANALISTA JUDICIÁRIO – ESPECIALIDADE: SUPORTE EM TECNOLOGIA DA INFORMAÇÃO",
            "0",
            "Item",
            "51",
            "52",
            "53",
            "0",
            "0",
            "E",
            "C",
            "E",
            "0",
            "0",
        ]
    )
    pdf_bytes = _build_pdf([page_basicos, page_esp])
    parser = PdfAnswerKeyParser()

    entries = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-suporte-em-tecnologia-da-informacao-stj-cebraspe.pdf",
        is_cebraspe=True,
    )
    assert entries[1].answer == "A"
    assert entries[2].answer == "B"
    assert entries[4].answer is None
    assert entries[4].status == "anulada"
    assert entries[51].answer == "B"
    assert entries[52].answer == "A"
    assert entries[53].answer == "B"
    assert 0 not in entries


def test_ibfc_discipline_subheadings_do_not_split_cargo_section() -> None:
    """IBFC discipline sub-headings (e.g. INGLÊS TÉCNICO) continue the same cargo section."""
    page_1 = "\n".join(
        [
            "IBFC_15 - ANALISTA JUDICIÁRIO - ANALISTA DE TECNOLOGIA DA INFORMAÇÃO",
            "LÍNGUA PORTUGUESA",
            "1",
            "2",
            "3",
            "A",
            "B",
            "C",
            "INGLÊS TÉCNICO",
            "4",
            "5",
            "6",
            "D",
            "E",
            "A",
        ]
    )
    pdf_bytes = _build_pdf([page_1])
    parser = PdfAnswerKeyParser()

    entries = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-de-tecnologia-da-informacao-tj-mg-ibfc.pdf",
    )
    assert [entries[i].answer for i in range(1, 7)] == ["A", "B", "C", "D", "E", "A"]


def test_fcc_cover_footer_tipo_004_and_tipo_005_selection() -> None:
    """FCC cover-page footer `Caderno de Prova 'H08', Tipo 004` selects Tipo 4, not Tipo 1."""
    page_1 = "\n".join(
        [
            "Cargo ou opção H08 - ANALISTA JUD -APOIO ESP- TECNOLOGIA DA INFORMAÇÃO",
            "Tipo gabarito 1",
            "022 - D",
            "Cargo ou opção H08 - ANALISTA JUD -APOIO ESP- TECNOLOGIA DA INFORMAÇÃO",
            "Tipo gabarito 4",
            "022 - C",
            "Cargo ou opção H08 - ANALISTA JUD -APOIO ESP- TECNOLOGIA DA INFORMAÇÃO",
            "Tipo gabarito 5",
            "022 - B",
        ]
    )
    pdf_bytes = _build_pdf([page_1])
    parser = PdfAnswerKeyParser()

    # Simulate a long FCC cover page with instructions ("tinta preta ou azul") before the footer
    long_cover = (
        "Analista Judiciário - Área Apoio Especializado\n"
        "Especialidade Tecnologia da Informação\n"
        + ("INSTRUÇÕES: use caneta esferográfica de tinta preta ou azul.\n" * 25)
        + "Caderno de Prova ’H08’, Tipo 004\nMODELO\nTIPO−004\n"
    )
    entries_t4 = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-tecnologia-da-informacao-trt-24-fcc-2017.pdf",
        exam_header=long_cover,
    )
    assert entries_t4[22].answer == "C"

    cover_t5 = long_cover.replace("Tipo 004", "Tipo 005").replace("TIPO−004", "TIPO−005")
    entries_t5 = parser.parse_pdf_bytes(
        pdf_bytes,
        exam_filename="analista-judiciario-tecnologia-da-informacao-trt-11-fcc-2017.pdf",
        exam_header=cover_t5,
    )
    assert entries_t5[22].answer == "B"
