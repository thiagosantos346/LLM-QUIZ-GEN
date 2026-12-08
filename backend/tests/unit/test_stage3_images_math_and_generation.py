# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for Stage 3: tight PDF cropping, KaTeX math normalizer & generation quality."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf

from src.application.services.math_normalizer import normalize_math_to_latex
from src.application.strategies.board_emulation import BoardEmulationRegistry
from src.infrastructure.llm.openai_structured_generator import _strip_json_fences
from src.infrastructure.parsers.pdf_parser import PyMuPdfFallbackParser


def test_pdf_parser_ignores_page_borders_column_dividers_and_cover_pages(tmp_path: Path) -> None:
    doc = pymupdf.open()

    # Page 1: Cover page with logo/border and instructions (0 questions -> 0 figures)
    p1 = doc.new_page(width=595, height=842)
    p1.draw_rect(pymupdf.Rect(40, 40, 555, 800))
    p1.draw_rect(pymupdf.Rect(240, 120, 355, 220), fill=(0.2, 0.2, 0.2))
    p1.insert_textbox(
        pymupdf.Rect(60, 260, 530, 600),
        "INSTRUÇÕES\nSUA PROVA\nNÃO ABRA ESTE CADERNO\nTIPO 1 – BRANCA",
        fontsize=12,
    )

    # Page 2: Text-only exam page with column divider & header rule (must capture 0 PNGs!)
    p2 = doc.new_page(width=595, height=842)
    p2.draw_line(pymupdf.Point(40, 50), pymupdf.Point(555, 50))  # header rule
    p2.draw_line(pymupdf.Point(297, 70), pymupdf.Point(297, 790))  # column divider
    p2.draw_rect(pymupdf.Rect(35, 65, 560, 795))  # full-page frame
    p2.insert_textbox(
        pymupdf.Rect(50, 80, 285, 400),
        "QUESTÃO 1\nAssinale a alternativa correta:\n(A) Opção A\n(B) Opção B\n(C) Opção C",
        fontsize=10,
    )

    # Page 3: Exam page with an actual compact vector diagram inside Q2 (must capture 1 tight PNG!)
    p3 = doc.new_page(width=595, height=842)
    p3.insert_textbox(
        pymupdf.Rect(50, 80, 530, 140), "QUESTÃO 2\nObserve o grafo abaixo:", fontsize=10
    )
    # Draw a real small vector diagram (triangle + circles + connecting lines)
    p3.draw_circle(pymupdf.Point(150, 220), 15)
    p3.draw_circle(pymupdf.Point(250, 220), 15)
    p3.draw_circle(pymupdf.Point(200, 300), 15)
    p3.draw_line(pymupdf.Point(165, 220), pymupdf.Point(235, 220))
    p3.draw_line(pymupdf.Point(158, 233), pymupdf.Point(192, 287))
    p3.draw_line(pymupdf.Point(242, 233), pymupdf.Point(208, 287))

    pdf_bytes = bytes(doc.tobytes())
    doc.close()

    assets_dir = tmp_path / "assets"
    pages = PyMuPdfFallbackParser().parse_pdf(pdf_bytes, "exam-stage3", assets_dir)

    assert len(pages) == 3
    assert len(pages[0].assets) == 0  # cover page ignored
    assert len(pages[1].assets) == 0  # text-only page with borders/dividers ignored
    assert len(pages[2].assets) == 1  # only the tight diagram captured!
    asset = pages[2].assets[0]
    assert asset.y0 is not None and asset.y1 is not None
    assert (asset.y1 - asset.y0) < 200.0  # tight crop, not full page


def test_math_symbol_normalizer_converts_symbols_and_preserves_currency() -> None:
    text = (
        "Se p → q e ¬q, então x ≤ 10 e 2²⁰ + √16 = 1048580. "
        "O contrato custa R$ 1.500,00 e já possui fórmula "
        "$K = \\frac{10}{3}$ e $\\centernot\\exists x$."
    )
    normalized = normalize_math_to_latex(text)

    assert r"\rightarrow" in normalized
    assert r"\neg" in normalized
    assert r"\le" in normalized
    assert "$2^{20}$" in normalized
    assert r"\sqrt{16}" in normalized
    assert "R$ 1.500,00" in normalized
    assert r"\frac{10}{3}" in normalized
    assert r"\centernot" not in normalized
    assert r"\not\exists" in normalized

    # Regression for real TCE-SC question: must NEVER swallow Portuguese words or cross newlines
    tce_sc = (
        "letras diferentes representam algarismos diferentes, A ≠ 0 e D ≠ 0.\n"
        "A B A\n+ D C C D"
    )
    norm_tce = normalize_math_to_latex(tce_sc)
    assert "algarismos diferentes, $A \\neq 0$ e $D \\neq 0$." in norm_tce
    assert "\\$" not in norm_tce

    # Must NEVER touch fenced code blocks
    code = "Veja:\n```\nint x = 2^3; // a → b\n```"
    assert normalize_math_to_latex(code) == code

    # Windows legacy Symbol font PUA glyphs (e.g. TCE-GO FGV Q98/Q99)
    pua = (
        "média \uf06d e variância \uf0732; "
        "parâmetro \uf071 por T tendencioso para \uf071\uf02e"
    )
    norm_pua = normalize_math_to_latex(pua)
    assert "média $\\mu$ e variância $\\sigma^2$;" in norm_pua
    assert "parâmetro $\\theta$ por T tendencioso para $\\theta$." in norm_pua


def test_strip_json_fences_handles_deepseek_r1_think_blocks() -> None:
    raw = (
        "<think>\nVou estruturar uma questão estilo FCC sobre normalização...\n</think>\n"
        "Aqui está o JSON solicitado:\n"
        '```json\n{"questions": [{"stem": "Teste", "correct_option": "A"}]}\n```'
    )
    cleaned = _strip_json_fences(raw)
    parsed = json.loads(cleaned)
    assert parsed["questions"][0]["stem"] == "Teste"


def test_board_emulation_prompt_enforces_tce_go_2027_quality_and_katex_rules() -> None:
    strategy = BoardEmulationRegistry().get("FCC")
    prompt = strategy.build_system_prompt(
        topic="Raciocínio Lógico",
        bloom_level="analisar",
        quantity=2,
        style_few_shots=[],
    )
    assert "TCE-GO-2027" in prompt
    assert "KaTeX/LaTeX" in prompt
    assert r"\centernot" in prompt
    assert "distractor_diagnostics" in prompt
