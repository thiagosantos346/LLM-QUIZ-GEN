# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for resilient async batch ingestion (Stage 5)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("resilient_batch_ingestion.feature")


def _pdf_with_text(text: str) -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(pymupdf.Rect(40, 40, 550, 500), text, fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def _pdf_with_latex_and_diagram() -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(
        pymupdf.Rect(40, 40, 550, 180),
        "FGV 2025 TCE-GO\n"
        "QUESTAO 1\n"
        "No Linux, $PATH e $HOME custam R$ 0 e satisfazem $x^2 + y^2 = z^2$.\n"
        "A) Verdadeiro\n"
        "B) Falso",
        fontsize=10,
    )
    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(80, 220, 260, 320))
    shape.draw_line(pymupdf.Point(80, 270), pymupdf.Point(260, 270))
    shape.finish(color=(0, 0, 0), width=1.5)
    shape.commit()
    data = bytes(doc.tobytes())
    doc.close()
    return data


@given(
    "uma API FastAPI limpa pronta para ingestão em lote resiliente",
    target_fixture="client",
)
def clean_resilient_client(tmp_path: Path) -> TestClient:
    container = build_container(
        db_path=tmp_path / "resilient.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    return TestClient(create_app(container))


@when(
    "envio 5 PDFs misturados incluindo texto com $PATH e $x^2, "
    "diagrama vetorial e 1 PDF corrompido",
    target_fixture="job_result",
)
def upload_five_mixed_pdfs(client: TestClient) -> dict[str, Any]:
    exam_pdf = _pdf_with_latex_and_diagram()
    key_pdf = _pdf_with_text("Gabarito Definitivo FGV 2025 TCE-GO\n01 A\n")
    orphan_key_pdf = _pdf_with_text("Gabarito Preliminar FCC 2024\n21 C\n22 D\n23 E\n24 A\n")
    knowledge_pdf = _pdf_with_text(
        "Lei 14.133/2021 - Normas gerais de licitacao e contratacao para Administracao Publica."
    )
    corrupted_pdf = b"%PDF-1.4-corrupted-binary-trash-not-a-valid-pdf"

    resp = client.post(
        "/api/v1/extractions/batch",
        files=[
            ("files", ("prova_fgv_2025.pdf", exam_pdf, "application/pdf")),
            ("files", ("gabarito_fgv_2025.pdf", key_pdf, "application/pdf")),
            ("files", ("gabarito_orfao_fcc.pdf", orphan_key_pdf, "application/pdf")),
            ("files", ("lei_14133.pdf", knowledge_pdf, "application/pdf")),
            ("files", ("corrompido.pdf", corrupted_pdf, "application/pdf")),
        ],
    )
    assert resp.status_code == 202
    accepted = resp.json()
    assert accepted["total_files"] == 5

    job_resp = client.get(f"/api/v1/extractions/jobs/{accepted['job_id']}")
    assert job_resp.status_code == 200
    return dict(job_resp.json())


@then("o endpoint deve responder 202 com job_id e o polling deve concluir em 100 por cento")
def verify_job_completed(job_result: dict[str, Any]) -> None:
    assert job_result["status"] == "completed"
    assert job_result["progress_percent"] == 100
    assert job_result["processed_files"] == 5
    report = job_result["report"]
    assert len(report["matched_pairs"]) == 1
    assert len(report["unmatched_answer_keys"]) == 1
    assert len(report["knowledge_materials"]) == 1


@then("o arquivo corrompido deve aparecer em failed_files sem derrubar o lote")
def verify_failed_file_isolated(job_result: dict[str, Any]) -> None:
    failed = job_result["report"]["failed_files"]
    assert len(failed) == 1
    assert failed[0]["filename"] == "corrompido.pdf"


@then("a imagem do diagrama deve estar acessível via GET /assets/")
def verify_diagram_asset_served(client: TestClient) -> None:
    questions = client.get("/api/v1/questions").json()
    assert len(questions) == 1
    images = questions[0]["assets"]
    assert len(images) >= 1
    asset_url = images[0]["url"]
    assert asset_url.startswith("/assets/")
    asset_resp = client.get(asset_url)
    assert asset_resp.status_code == 200
    assert asset_resp.headers["content-type"].startswith("image/")
