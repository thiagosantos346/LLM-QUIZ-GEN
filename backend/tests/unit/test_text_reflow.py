# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for Step 1: prose reflow, hyphenation repair, margin numbers & section-leak trim."""

from __future__ import annotations

from src.application.services.text_reflow import reflow_pdf_prose, trim_trailing_section_leak


def test_reflow_joins_mid_sentence_wraps_and_strips_cebraspe_margin_numbers() -> None:
    raw = (
        "Um requisito básico para que o crescimento\n"
        "econômico dos países se traduza em menos pobreza e maior\n"
        "7\n"
        "bem-estar e justiça social é a distribuição de renda.\n"
        "I. A primeira assertiva começa aqui\n"
        "e continua na segunda linha.\n"
        "II. A segunda assertiva fica separada."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "\n7\n" not in cleaned
    assert "maior bem-estar e justiça social" in cleaned
    assert "I. A primeira assertiva começa aqui e continua na segunda linha." in cleaned
    assert "\nII. A segunda assertiva fica separada." in cleaned


def test_reflow_repairs_broken_hyphenation_preserving_compound_prefixes() -> None:
    raw = (
        "O desen-\nvolvimento de software pelo vice-\npresidente e a "
        "queixa-\ncrime foram analisados."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "desenvolvimento" in cleaned
    assert "vice-presidente" in cleaned
    assert "queixa-crime" in cleaned


def test_trim_trailing_section_leak_cuts_essay_and_next_discipline() -> None:
    leaked_essay = (
        "Quatro. QUESTÃO DISCURSIVA Analise o código JavaScript da função XPTO exibido a seguir."
    )
    assert trim_trailing_section_leak(leaked_essay) == "Quatro."

    leaked_section = (
        "constatou que os dicionários registram o melhor da vida. "
        "LÍNGUA INGLESA Here's why we'll never be able to build a brain."
    )
    assert (
        trim_trailing_section_leak(leaked_section)
        == "constatou que os dicionários registram o melhor da vida."
    )


def test_reflow_wraps_and_indents_code_snippets_without_breaking_surrounding_prose() -> None:
    raw = (
        "O trecho de código mostrado abaixo\n"
        "apresenta polimorfismo.\n"
        "using System;\n"
        "public class Humano\n"
        "{\n"
        "public virtual void Respirar()\n"
        "{\n"
        'Console.WriteLine("Ok");\n'
        "}\n"
        "}\n"
        "Julgue o item subsequente\n"
        "com base na classe acima."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "O trecho de código mostrado abaixo apresenta polimorfismo." in cleaned
    assert "```" in cleaned
    assert "  public virtual void Respirar()" in cleaned
    assert '    Console.WriteLine("Ok");' in cleaned
    assert "Julgue o item subsequente com base na classe acima." in cleaned
