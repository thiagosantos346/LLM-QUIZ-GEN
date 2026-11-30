# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for batch PDF classification and automatic exam-answer-key pairing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("batch_ingestion.feature")


def _pdf_with_text(text: str) -> bytes:
    doc: Any = pymupdf.open()  # type: ignore[no-untyped-call]
    page: Any = doc.new_page()
    page.insert_textbox(pymupdf.Rect(40, 40, 550, 500), text, fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data


@given("uma API FastAPI limpa pronta para ingestão em lote", target_fixture="client")
def clean_batch_client(tmp_path: Path) -> TestClient:
    container = build_container(
        db_path=tmp_path / "batch.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    return TestClient(create_app(container))


@when(
    "envio 4 PDFs misturados (FCC 2024 e FGV 2025 com seus gabaritos fora de ordem)",
    target_fixture="batch_report",
)
def upload_four_mixed_pdfs(client: TestClient) -> dict[str, Any]:
    fcc_exam = _pdf_with_text(
        "FCC 2024 TCE-GO\nQUESTÃO 1\nEm SQL, SELECT retorna:\nA) Linhas\nB) Triggers"
    )
    fgv_exam = _pdf_with_text(
        "FGV 2025 TCE-GO\nQUESTÃO 1\nNo COBIT 2019, governança visa:\nA) Código\nB) Alinhamento"
    )
    fgv_key = _pdf_with_text("Gabarito Definitivo FGV 2025 TCE-GO\n01 B\n")
    fcc_key = _pdf_with_text("Gabarito Definitivo FCC 2024 TCE-GO\n01 A\n")

    # Send out of order: key FGV, exam FCC, key FCC, exam FGV
    resp = client.post(
        "/api/v1/extractions/batch",
        files=[
            ("files", ("gabarito_fgv_2025.pdf", fgv_key, "application/pdf")),
            ("files", ("prova_fcc_2024.pdf", fcc_exam, "application/pdf")),
            ("files", ("gabarito_fcc_2024.pdf", fcc_key, "application/pdf")),
            ("files", ("prova_fgv_2025.pdf", fgv_exam, "application/pdf")),
        ],
    )
    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    job_resp = client.get(f"/api/v1/extractions/jobs/{job_id}")
    assert job_resp.status_code == 200
    job = job_resp.json()
    assert job["status"] == "completed"
    return dict(job["report"])


@then(
    "o relatório deve registrar 2 pares casados corretamente "
    "e persistir todas as questões no SQLite"
)
def verify_batch_pairing(client: TestClient, batch_report: dict[str, Any]) -> None:
    pairs = batch_report["matched_pairs"]
    assert len(pairs) == 2
    by_exam = {p["exam_filename"]: p["answer_key_filename"] for p in pairs}
    assert by_exam["prova_fcc_2024.pdf"] == "gabarito_fcc_2024.pdf"
    assert by_exam["prova_fgv_2025.pdf"] == "gabarito_fgv_2025.pdf"

    questions = client.get("/api/v1/questions").json()
    assert len(questions) == 2
    answers = {q["board"]: q["answer"] for q in questions}
    assert answers["FCC"] == "A"
    assert answers["FGV"] == "B"
