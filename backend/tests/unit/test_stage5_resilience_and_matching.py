# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for Stage 5: 3-layer matching, vector diagrams, logo filtering, manual pairing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from src.application.services.batch_ingestion_services import (
    ExamAnswerKeyMatcherService,
    ExamSignature,
)
from src.infrastructure.parsers.pdf_parser import PyMuPdfFallbackParser
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _make_exam_sig(
    filename: str,
    *,
    board: str = "FGV",
    year: int = 2025,
    organ: str = "TCE-GO",
    question_numbers: frozenset[int],
    is_definitive: bool = False,
) -> ExamSignature:
    return ExamSignature(
        filename=filename,
        board=board,
        year=year,
        organ=organ,
        exam_type=None,
        tokens=frozenset({"tce", "go", "ti"}),
        is_definitive=is_definitive,
        is_preliminar=False,
        question_numbers=question_numbers,
        role_tokens=frozenset({"analista", "tecnologia"}),
    )


def test_layer1_structural_filter_rejects_disjoint_question_numbers() -> None:
    matcher = ExamAnswerKeyMatcherService()
    exam_sig = _make_exam_sig(
        "prova_especifica.pdf",
        question_numbers=frozenset(range(31, 61)),
    )
    wrong_key = _make_exam_sig(
        "gabarito_basico.pdf",
        question_numbers=frozenset(range(1, 21)),
        is_definitive=True,
    )
    right_key = _make_exam_sig(
        "gabarito_especifico.pdf",
        question_numbers=frozenset(range(31, 61)),
        is_definitive=True,
    )

    assert not matcher.is_structurally_compatible(exam_sig, wrong_key)
    assert matcher.is_structurally_compatible(exam_sig, right_key)

    matched = matcher.match_batch(
        [exam_sig],
        [wrong_key, right_key],
    )
    assert list(matched.keys()) == ["prova_especifica.pdf"]
    assert matched["prova_especifica.pdf"][0].filename == "gabarito_especifico.pdf"


def _make_1x1_png_bytes(r: int, g: int, b: int) -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
    pix.set_rect(pix.irect, (r, g, b))
    return bytes(pix.tobytes("png"))


def test_vector_diagram_cropping_and_repetitive_logo_filtering(tmp_path: Path) -> None:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    logo_png = _make_1x1_png_bytes(10, 20, 30)

    # Page 1: repeated small header logo + Question 1 + vector diagram cluster
    p1: Any = doc.new_page()
    p1.insert_image(pymupdf.Rect(20, 20, 40, 40), stream=logo_png)
    p1.insert_textbox(
        pymupdf.Rect(40, 60, 550, 180),
        "QUESTAO 1\nAnalise o diagrama de classes abaixo:\nA) Heranca\nB) Composicao",
        fontsize=10,
    )
    shape = p1.new_shape()
    shape.draw_rect(pymupdf.Rect(80, 220, 240, 310))
    shape.draw_circle(pymupdf.Point(160, 265), 25)
    shape.draw_line(pymupdf.Point(80, 265), pymupdf.Point(240, 265))
    shape.finish(color=(0, 0, 0), fill=(0.9, 0.9, 0.9), width=1.5)
    shape.commit()

    # Page 2: same logo repeated + Question 2
    p2: Any = doc.new_page()
    p2.insert_image(pymupdf.Rect(20, 20, 40, 40), stream=logo_png)
    p2.insert_textbox(
        pymupdf.Rect(40, 60, 550, 180),
        "QUESTAO 2\nQual padrao GoF desacopla a criacao?\nA) Factory Method\nB) Singleton",
        fontsize=10,
    )
    pdf_bytes = bytes(doc.tobytes())
    doc.close()

    assets_dir = tmp_path / "assets"
    parser = PyMuPdfFallbackParser()
    pages = parser.parse_pdf(pdf_bytes, "prova_diagrama", assets_dir)

    assert len(pages) == 2
    # Logo must be filtered out; only the vector diagram crop should be saved
    saved_files = list(assets_dir.glob("*.png"))
    assert len(saved_files) == 1
    assert saved_files[0].name == "prova_diagrama_p1_fig1.png"
    assert len(pages[0].assets) >= 1
    assert pages[1].assets == ()


def test_orphan_keys_listing_and_manual_pairing_endpoint(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "pair.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    # Build an exam with question 31 and an answer key with 31..35 (disjoint board so unmatched)
    exam_doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    exam_page: Any = exam_doc.new_page()
    exam_page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 400),
        "FCC 2024\nQUESTAO 31\nQual protocolo?\nA) HTTP\nB) FTP",
        fontsize=10,
    )
    exam_bytes = bytes(exam_doc.tobytes())
    exam_doc.close()

    key_doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    key_page: Any = key_doc.new_page()
    key_page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 400),
        "Gabarito Definitivo FGV 2025\n31 B\n32 A\n33 C\n34 D\n",
        fontsize=10,
    )
    key_bytes = bytes(key_doc.tobytes())
    key_doc.close()

    resp = client.post(
        "/api/v1/extractions/batch",
        files=[
            ("files", ("prova_fcc.pdf", exam_bytes, "application/pdf")),
            ("files", ("gab_fgv.pdf", key_bytes, "application/pdf")),
        ],
    )
    assert resp.status_code == 202
    job = client.get(f"/api/v1/extractions/jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "completed"
    report = job["report"]
    assert len(report["unmatched_exams"]) == 1
    assert len(report["unmatched_answer_keys"]) == 1

    exam_uid = report["unmatched_exams"][0]["exam_uid"]
    orphans = client.get("/api/v1/extractions/orphan-keys").json()
    assert len(orphans) == 1
    file_id = orphans[0]["file_id"]

    pair_resp = client.post(
        "/api/v1/extractions/pair",
        json={"exam_uid": exam_uid, "answer_key_file_id": file_id},
    )
    assert pair_resp.status_code == 200
    assert pair_resp.json()["updated_count"] == 1

    questions = client.get("/api/v1/questions").json()
    assert questions[0]["answer"] == "B"
