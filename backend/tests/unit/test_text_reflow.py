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

    leaked_bold_en = (
        "em um hotel à Rua Santa Clara, em Copacabana. "
        "**Língua Inglesa** READ THE TEXT AND ANSWER QUESTIONS 01 to 08:"
    )
    assert (
        trim_trailing_section_leak(leaked_bold_en)
        == "em um hotel à Rua Santa Clara, em Copacabana."
    )
    assert (
        trim_trailing_section_leak(
            "Suposições incluem: populações normalmente distribuídas e de mesma variância. "
            "Realização"
        )
        == "Suposições incluem: populações normalmente distribuídas e de mesma variância."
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


def test_reflow_preserves_paragraph_breaks_and_isolates_abnt_citation() -> None:
    raw = (
        "Leia o texto a seguir.\n"
        "\n"
        "Vendo-a comer, não entendo os motivos de termos nos separado,\n"
        "agora é tudo tão nebuloso que me perco buscando razões.\n"
        "\n"
        "SIQUEIRA, Mauro. Pequenas colisões. Rio de Janeiro: Bando, 2025. p.177.\n"
        "\n"
        "No fragmento apresentado, observa-se a presença de diferentes\n"
        "tipologias textuais."
    )
    cleaned = reflow_pdf_prose(raw)
    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    assert len(paragraphs) == 4
    assert paragraphs[0] == "Leia o texto a seguir."
    assert "separado, agora é tudo tão nebuloso" in paragraphs[1]
    assert paragraphs[2] == (
        "SIQUEIRA, Mauro. Pequenas colisões. Rio de Janeiro: Bando, 2025. p.177."
    )
    assert paragraphs[3] == (
        "No fragmento apresentado, observa-se a presença de diferentes tipologias textuais."
    )


def test_reflow_preserves_poem_stanzas_bold_title_and_url() -> None:
    raw = (
        "Leia o poema a seguir.\n"
        "\n"
        "**Acrobata da Dor**\n"
        "Gargalha, ri, num riso de tormenta,\n"
        "como um palhaço, que desengonçado,\n"
        "nervoso, ri, num riso absurdo, inflado\n"
        "de uma ironia e de uma dor violenta.\n"
        "\n"
        "Da gargalhada atroz, sanguinolenta,\n"
        "agita os guizos, e convulsionado\n"
        "Salta, gavroche, salta clown, varado\n"
        "pelo estertor dessa agonia lenta...\n"
        "\n"
        "https://www.escritas.org/pt/t/13184/acrobata-da-dor\n"
        "\n"
        "No poema, o eu lírico constrói sentidos."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "**Acrobata da Dor**\nGargalha, ri, num riso de tormenta,\n" in cleaned
    assert "como um palhaço, que desengonçado,\nnervoso, ri, num riso absurdo, inflado" in cleaned
    assert "\n\nDa gargalhada atroz, sanguinolenta,\nagita os guizos" in cleaned
    assert "\n\nhttps://www.escritas.org/pt/t/13184/acrobata-da-dor\n\n" in cleaned


def test_reflow_preserves_key_value_profile_checkboxes_and_markdown_table() -> None:
    raw = (
        "**Perfil do Acadêmico**\n"
        "Cadeira: 35\n"
        "Posição: Atual\n"
        "Antecessor: Cândido Mendes de Almeida\n"
        "\n"
        "| Categoria | Papel específico |\n"
        "| --- | --- |\n"
        "| 1. Interpessoal | ( ) Líder |\n"
        "\n"
        "( ) Primeira afirmação.\n"
        "( ) Segunda afirmação."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "**Perfil do Acadêmico**\nCadeira: 35\nPosição: Atual" in cleaned
    assert "| Categoria | Papel específico |\n| --- | --- |" in cleaned
    assert "( ) Primeira afirmação.\n( ) Segunda afirmação." in cleaned


def test_reflow_separates_markdown_table_from_adjacent_prose() -> None:
    raw = (
        "Relacione as colunas.\n"
        "| Categoria | Papel específico |\n"
        "| --- | --- |\n"
        "| 1. Interpessoal | ( ) Disseminação |\n"
        "| 2. Informacional | ( ) Liderança |\n"
        "Assinale a opção que indica a relação correta."
    )
    cleaned = reflow_pdf_prose(raw)
    assert "Relacione as colunas.\n\n| Categoria | Papel específico |" in cleaned
    assert (
        "| 2. Informacional | ( ) Liderança |\n\nAssinale a opção que indica a relação correta."
        in cleaned
    )


def test_reflow_fences_lowercase_sql_and_normalizes_pua_degree_and_bullet() -> None:
    from src.application.services.math_normalizer import normalize_math_to_latex

    raw_sql = (
        "Analise o comando SQL:\n"
        "select *\n"
        "from competidor c, disputa d\n"
        "where c.nome = d.azul\n"
        "O resultado é:"
    )
    cleaned = reflow_pdf_prose(raw_sql)
    assert "```\nselect *\nfrom competidor c, disputa d\nwhere c.nome = d.azul\n```" in cleaned

    pua_text = "\uf0b7 Ângulo de 20\uf0b0 + 125\uf0b0 e $\\sqrt{2}$ vs $√9$"
    norm = normalize_math_to_latex(pua_text)
    assert "•" in norm
    assert "20°" in norm
    assert "125°" in norm
    assert "√" not in norm
    assert r"\sqrt{9}" in norm


def test_segmenter_terminates_alt_e_on_discipline_banners_and_handles_cebraspe_code_items() -> None:
    from src.application.strategies.question_segmenter import TwoColumnExamParserStrategy
    from src.domain import BoardMetadata, ParsedPage, ParsedTextBlock

    seg = TwoColumnExamParserStrategy()

    # 1. FGV discipline banner after (E) must not leak into alternative E
    fgv_page = ParsedPage(
        page_number=1,
        markdown_text="",
        blocks=(
            ParsedTextBlock(text="33", column=1, y0=10.0, y1=20.0),
            ParsedTextBlock(
                text="Assinale a afirmativa correta sobre controle.", column=1, y0=22.0, y1=32.0
            ),
            ParsedTextBlock(text="(A) Opção A.", column=1, y0=34.0, y1=44.0),
            ParsedTextBlock(text="(B) Opção B.", column=1, y0=46.0, y1=56.0),
            ParsedTextBlock(text="(C) Opção C.", column=1, y0=58.0, y1=68.0),
            ParsedTextBlock(text="(D) Opção D.", column=1, y0=70.0, y1=80.0),
            ParsedTextBlock(text="(E) Opção E final.", column=1, y0=82.0, y1=92.0),
            ParsedTextBlock(text="**Controle Externo**", column=1, y0=100.0, y1=110.0),
            ParsedTextBlock(text="34", column=1, y0=115.0, y1=125.0),
            ParsedTextBlock(
                text="Outra questão completa de controle.", column=1, y0=127.0, y1=137.0
            ),
            ParsedTextBlock(text="(A) X.", column=1, y0=140.0, y1=150.0),
            ParsedTextBlock(text="(B) Y.", column=1, y0=152.0, y1=162.0),
            ParsedTextBlock(text="(C) Z.", column=1, y0=164.0, y1=174.0),
            ParsedTextBlock(text="(D) W.", column=1, y0=176.0, y1=186.0),
            ParsedTextBlock(text="(E) V.", column=1, y0=188.0, y1=198.0),
        ),
    )
    qs = seg.segment([fgv_page], "ex1", BoardMetadata(board="FGV", year=2024, role="Analista"))
    assert len(qs) == 2
    alt_e = dict(qs[0].alternatives.items)["E"].raw
    assert alt_e == "Opção E final."

    # 2. CEBRASPE: ignore "100 MHz" line wrap, accept sequential lowercase code/JSON items
    ceb_page = ParsedPage(
        page_number=1,
        markdown_text="",
        blocks=(
            ParsedTextBlock(text="96 A rede opera na frequência de", column=1, y0=10.0, y1=20.0),
            ParsedTextBlock(text="100 MHz, limitada a 100 m de cabo.", column=1, y0=22.0, y1=32.0),
            ParsedTextBlock(
                text="97 import java.io.*; // trecho de código Java.", column=1, y0=40.0, y1=50.0
            ),
            ParsedTextBlock(
                text='98 [{"id": 1}] representa um array JSON válido.', column=1, y0=60.0, y1=70.0
            ),
        ),
    )
    cqs = seg.segment([ceb_page], "ex2", BoardMetadata(board="CEBRASPE", year=2024, role="TI"))
    assert [q.original_number for q in cqs] == [96, 97, 98]
    assert "100 MHz" in cqs[0].statement.raw


def test_single_line_sql_fencing_uppercase_hyphen_and_divider_strip() -> None:
    sql_alt = (
        "DELETE FROM TRABALHADOR WHERE NOT IN "
        "(SELECT 1 FROM CONTRATO as c WHERE c.id_trabalhador = TRABA- LHADOR.id);"
    )
    fenced = reflow_pdf_prose(sql_alt)
    assert fenced.startswith("```sql\n")
    assert "TRABALHADOR.id" in fenced
    assert "TRABA- LHADOR" not in fenced

    dirty_alt = "a verborragia solene, que ostenta erudição. _________________________"
    assert trim_trailing_section_leak(dirty_alt) == "a verborragia solene, que ostenta erudição."


def test_segmenter_ignores_floating_fraction_numerator_before_q20() -> None:
    from src.application.strategies.question_segmenter import TwoColumnExamParserStrategy
    from src.domain import BoardMetadata, ParsedPage, ParsedTextBlock

    seg = TwoColumnExamParserStrategy()
    page = ParsedPage(
        page_number=1,
        markdown_text="",
        blocks=(
            ParsedTextBlock(text="19. Questão dezenove completa.", column=0, y0=10.0, y1=20.0),
            ParsedTextBlock(text="(A) 1.", column=0, y0=22.0, y1=32.0),
            ParsedTextBlock(text="(B) 2.", column=0, y0=34.0, y1=44.0),
            ParsedTextBlock(text="(C) 3.", column=0, y0=46.0, y1=56.0),
            ParsedTextBlock(text="(D) 4.", column=0, y0=58.0, y1=68.0),
            ParsedTextBlock(text="(E) 5.", column=0, y0=70.0, y1=80.0),
            ParsedTextBlock(text="2", column=0, y0=95.0, y1=102.0),
            ParsedTextBlock(
                text="20. O cadastro dos pacientes indica que 2/5 eram homens.",
                column=0,
                y0=104.0,
                y1=114.0,
            ),
            ParsedTextBlock(text="(A) 420.", column=0, y0=120.0, y1=130.0),
            ParsedTextBlock(text="(B) 520.", column=0, y0=132.0, y1=142.0),
            ParsedTextBlock(text="(C) 490.", column=0, y0=144.0, y1=154.0),
            ParsedTextBlock(text="(D) 380.", column=0, y0=156.0, y1=166.0),
            ParsedTextBlock(text="(E) 350.", column=0, y0=168.0, y1=178.0),
        ),
    )
    qs = seg.segment([page], "ex3", BoardMetadata(board="FCC", year=2015, role="TI"))
    assert [q.original_number for q in qs] == [19, 20]
    assert [q.uid for q in qs] == ["ex3-q19", "ex3-q20"]
