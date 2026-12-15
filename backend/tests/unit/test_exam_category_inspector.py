# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for layout- and typography-aware ExamCategoryInspector."""

from __future__ import annotations

import pymupdf

from src.application.services.exam_category_inspector import ExamCategoryInspector


def _build_fgv_like_pdf_with_discursive() -> bytes:
    """Synthesize a multi-page FGV-style exam PDF with custom disciplines + discursive lines."""
    doc = pymupdf.open()

    # Page 1: Cover page (should be skipped)
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text(
        (80, 120), "ASSEMBLEIA LEGISLATIVA DO ESTADO DE GOIÁS", fontsize=16, fontname="helv"
    )
    p1.insert_text((80, 200), "SUA PROVA", fontsize=12, fontname="hebo")
    p1.insert_text(
        (80, 220), "INFORMAÇÕES GERAIS - NÃO SERÁ PERMITIDO", fontsize=10, fontname="helv"
    )

    # Page 2: Língua Portuguesa (Q1-Q2) + Realidade Étnica (multi-line, Q3-Q4)
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((45, 70), "Conhecimentos Básicos", fontsize=14, fontname="hebo")
    p2.insert_text((45, 92), "Língua Portuguesa", fontsize=14, fontname="hebo")
    p2.insert_text((45, 120), "1", fontsize=9, fontname="hebo")
    p2.insert_text(
        (45, 134), "Leia o texto abaixo com atenção para responder.", fontsize=9, fontname="helv"
    )
    p2.insert_text((45, 148), "(A) Opção A  (B) Opção B", fontsize=9, fontname="helv")
    p2.insert_text((45, 180), "2", fontsize=9, fontname="hebo")
    p2.insert_text(
        (45, 194), "Assinale a alternativa correta sobre sintaxe.", fontsize=9, fontname="helv"
    )

    p2.insert_text((310, 70), "Realidade Étnica, Social e", fontsize=14, fontname="hebo")
    p2.insert_text((310, 88), "Histórica do Estado de Goiás", fontsize=14, fontname="hebo")
    p2.insert_text((310, 120), "3", fontsize=9, fontname="hebo")
    p2.insert_text(
        (310, 134), "Sobre o Ciclo do Ouro em Goiás, assinale.", fontsize=9, fontname="helv"
    )
    p2.insert_text((310, 180), "4", fontsize=9, fontname="hebo")
    p2.insert_text(
        (310, 194), "O Cerrado goiano possui características.", fontsize=9, fontname="helv"
    )

    # Page 3: Direito Administrativo (Q5-Q6) + Analista de Ciência de Dados (Q7-Q9)
    p3 = doc.new_page(width=595, height=842)
    p3.insert_text((45, 70), "Conhecimentos Específicos", fontsize=14, fontname="hebo")
    p3.insert_text((45, 92), "Direito Administrativo", fontsize=14, fontname="hebo")
    p3.insert_text((45, 120), "5", fontsize=9, fontname="hebo")
    p3.insert_text(
        (45, 134), "Considerando a Lei 14.133/2021, assinale.", fontsize=9, fontname="helv"
    )
    p3.insert_text((45, 180), "6", fontsize=9, fontname="hebo")
    p3.insert_text(
        (45, 194), "Sobre atos administrativos, é correto afirmar.", fontsize=9, fontname="helv"
    )

    p3.insert_text((310, 70), "Analista de Ciência de Dados", fontsize=14, fontname="hebo")
    p3.insert_text((310, 100), "7", fontsize=9, fontname="hebo")
    p3.insert_text(
        (310, 114), "Ciência de Dados utiliza modelos preditivos.", fontsize=9, fontname="helv"
    )
    p3.insert_text((310, 160), "8", fontsize=9, fontname="hebo")
    p3.insert_text(
        (310, 174), "O algoritmo K-Means realiza agrupamento.", fontsize=9, fontname="helv"
    )
    p3.insert_text((310, 220), "9", fontsize=9, fontname="hebo")
    p3.insert_text(
        (310, 234), "A matriz de confusão resume VP, FP, VN e FN.", fontsize=9, fontname="helv"
    )

    # Page 4: Prova discursiva with Q1 and lined numbers 1..15 (must not pollute)
    p4 = doc.new_page(width=595, height=842)
    p4.insert_text((45, 70), "Prova discursiva", fontsize=14, fontname="hebo")
    p4.insert_text((45, 100), "1", fontsize=9, fontname="hebo")
    p4.insert_text(
        (45, 114), "Elabore um diagrama ER segundo Peter Chen.", fontsize=9, fontname="helv"
    )
    for line_no in range(1, 16):
        p4.insert_text((45, 140 + line_no * 20), str(line_no), fontsize=9, fontname="helv")

    raw = doc.tobytes()
    doc.close()
    return raw


def _build_cebraspe_specific_booklet() -> bytes:
    """Synthesize a CEBRASPE specific-only booklet starting at item 51."""
    doc = pymupdf.open()
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((180, 70), "CONHECIMENTOS ESPECÍFICOS", fontsize=11, fontname="hebo")
    p1.insert_text(
        (45, 100), "Acerca da ISO 38500 e do COBIT 5, julgue os itens.", fontsize=9, fontname="helv"
    )
    p1.insert_text((45, 125), "51", fontsize=9, fontname="helv")
    p1.insert_text(
        (45, 140), "A ISO 38500 aponta princípios de governança de TI.", fontsize=9, fontname="helv"
    )
    p1.insert_text((45, 170), "52", fontsize=9, fontname="helv")
    p1.insert_text(
        (45, 185), "O COBIT 5 separa governança de gestão corporativa.", fontsize=9, fontname="helv"
    )
    p1.insert_text((45, 215), "53", fontsize=9, fontname="helv")
    p1.insert_text(
        (45, 230), "Em Linux, /etc/shadow armazena hashes de senhas.", fontsize=9, fontname="helv"
    )
    raw = doc.tobytes()
    doc.close()
    return raw


def test_inspector_detects_custom_fgv_disciplines_and_stops_before_discursive() -> None:
    inspector = ExamCategoryInspector()
    sections = inspector.inspect_pdf_bytes(_build_fgv_like_pdf_with_discursive())

    names_and_ranges = [(s.name, s.start_question, s.end_question) for s in sections]
    assert names_and_ranges == [
        ("Língua Portuguesa", 1, 2),
        ("Realidade Étnica, Social e Histórica do Estado de Goiás", 3, 4),
        ("Direito Administrativo", 5, 6),
        ("Analista de Ciência de Dados", 7, 9),
    ]


def test_inspector_handles_cebraspe_starting_at_51() -> None:
    inspector = ExamCategoryInspector()
    sections = inspector.inspect_pdf_bytes(_build_cebraspe_specific_booklet())

    assert len(sections) == 1
    assert sections[0].name == "Conhecimentos Específicos"
    assert sections[0].start_question == 51
    assert sections[0].end_question == 53
    assert sections[0].question_count == 3
