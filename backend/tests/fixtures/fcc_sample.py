# SPDX-License-Identifier: AGPL-3.0-only
"""Realistic FCC / PCI Concursos 2-column PDF fixture reproducing TRT24 layout challenges."""

from __future__ import annotations

from typing import Any

import pymupdf


def build_fcc_trt24_pdf(*, include_diagram_in_q3: bool = True) -> bytes:
    """Builds a 2-column FCC/PCI Concursos PDF with watermarks, shared context, and RASCUNHO."""
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page(width=595, height=842)

    # Top header strip (y < 63.15 = 842 * 0.075)
    page.insert_textbox(
        pymupdf.Rect(35, 18, 560, 52),
        "TRT24-Conhecimentos Gerais\nCaderno de Prova ’H08’, Tipo 004",
        fontsize=9,
    )

    # Bottom footer strip (y > 778.85 = 842 * 0.925)
    page.insert_textbox(
        pymupdf.Rect(35, 790, 560, 830),
        "www.pciconcursos.com.br\npcimarkpci MDAwMDowMDAwOjAwMDA6MDAwMDowMDAwOmZmZmY6YzAxMDowMDAw",
        fontsize=8,
    )

    # Left column (x: 35..285)
    page.insert_textbox(
        pymupdf.Rect(35, 80, 285, 155),
        "Atenção: As questões de números 1 a 4 referem-se ao texto abaixo.\n"
        "A transformação digital no Judiciário exige governança clara e rastreabilidade.",
        fontsize=9,
    )
    page.insert_textbox(
        pymupdf.Rect(35, 165, 285, 360),
        "1. De acordo com o texto, a transformação digital depende principalmente de\n"
        "(A) governança clara e rastreabilidade.\n"
        "(B) redução arbitrária de pessoal.\n"
        "(C) eliminação de auditorias.\n"
        "(D) terceirização irrestrita.\n"
        "(E) sigilo absoluto dos atos.",
        fontsize=9,
    )
    page.insert_textbox(
        pymupdf.Rect(35, 370, 285, 575),
        "www.pciconcursos.com.br\n"
        "2. No trecho 'rastreabilidade', o sufixo indica\n"
        "(A) negação imediata.\n"
        "(B) qualidade do que pode ser rastreado.\n"
        "(C) ação repetitiva no passado.\n"
        "(D) diminutivo coloquial.\n"
        "(E) aumento de intensidade.",
        fontsize=9,
    )

    # Right column (x: 310..560)
    page.insert_textbox(
        pymupdf.Rect(310, 80, 560, 260),
        "3. Analise o fluxo abaixo e assinale a etapa inicial:\n"
        "(A) Planejamento estratégico.\n"
        "(B) Descarte imediato.\n"
        "(C) Homologação tácita.\n"
        "(D) Arquivo definitivo.\n"
        "(E) Encerramento contábil.",
        fontsize=9,
    )

    if include_diagram_in_q3:
        # Real vector diagram inside Q3 vertical span (y: 268..355)
        diag = page.new_shape()
        diag.draw_rect(pymupdf.Rect(330, 268, 430, 345))
        diag.draw_circle(pymupdf.Point(490, 306), 24)
        diag.draw_line(pymupdf.Point(430, 306), pymupdf.Point(466, 306))
        diag.finish(color=(0, 0, 0), fill=(0.92, 0.92, 0.95), width=1.5)
        diag.commit()

    page.insert_textbox(
        pymupdf.Rect(310, 370, 560, 565),
        "4. Conforme o regimento, a competência para julgar recursos é do\n"
        "(A) Tribunal Pleno.\n"
        "(B) Conselho Fiscal.\n"
        "(C) Núcleo de Estágio.\n"
        "(D) Almoxarifado Central.\n"
        "(E) Protocolo Geral.",
        fontsize=9,
    )

    # RASCUNHO draft box at bottom right (must NOT be extracted as an image!)
    draft = page.new_shape()
    draft.draw_rect(pymupdf.Rect(310, 600, 560, 740))
    draft.finish(color=(0.3, 0.3, 0.3), width=1.0)
    draft.commit()
    page.insert_textbox(
        pymupdf.Rect(320, 610, 550, 640),
        "RASCUNHO",
        fontsize=10,
    )

    data = bytes(doc.tobytes())
    doc.close()
    return data
