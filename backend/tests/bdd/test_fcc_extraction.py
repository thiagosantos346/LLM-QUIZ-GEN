# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for FCC / PCI Concursos 2-column layout extraction (Stage 5.5)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.presentation.dependencies import build_container
from src.presentation.main import create_app
from tests.fixtures.fcc_sample import build_fcc_trt24_pdf

scenarios("fcc_extraction.feature")


@given(
    "um PDF real simulado da FCC TRT24 com marcas d'água PCI, texto associado 1 a 4, "
    "diagrama na questão 3 e quadro RASCUNHO",
    target_fixture="ctx",
)
def fcc_pdf_and_client(tmp_path: Path) -> dict[str, Any]:
    assets_dir = tmp_path / "assets"
    container = build_container(
        db_path=tmp_path / "fcc.db",
        assets_dir=assets_dir,
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))
    return {
        "client": client,
        "pdf": build_fcc_trt24_pdf(include_diagram_in_q3=True),
        "assets": assets_dir,
    }


@when("executo a extração via POST /api/v1/extractions/pdf com gabarito", target_fixture="resp")
def extract_fcc_pdf(ctx: dict[str, Any]) -> Any:
    client: TestClient = ctx["client"]
    return client.post(
        "/api/v1/extractions/pdf",
        files={"exam_pdf": ("trt24_fcc.pdf", ctx["pdf"], "application/pdf")},
        data={
            "board": "FCC",
            "year": "2024",
            "organ": "TRT24",
            "answer_key_text": "1 A\n2 B\n3 A\n4 A\n",
        },
    )


@then("as 4 questões devem ser persistidas sem marcas d'água e com alternativas A até E reais")
def verify_four_clean_questions(ctx: dict[str, Any], resp: Any) -> None:
    assert resp.status_code == 200
    questions = ctx["client"].get("/api/v1/questions").json()
    assert len(questions) == 4
    for q in questions:
        assert sorted(q["alternatives"].keys()) == ["A", "B", "C", "D", "E"]
        assert q["alternatives"]["A"] != "Certo"
        assert "pcimarkpci" not in q["statement"].lower()
        assert "pciconcursos" not in q["statement"].lower()


@then("apenas a questão 3 deve possuir imagem recortada e o quadro RASCUNHO não deve gerar PNG")
def verify_only_q3_has_image(ctx: dict[str, Any]) -> None:
    questions = ctx["client"].get("/api/v1/questions").json()
    by_num = {q["original_number"]: q for q in questions}
    assert by_num[1]["assets"] == []
    assert by_num[2]["assets"] == []
    assert len(by_num[3]["assets"]) == 1
    assert by_num[4]["assets"] == []
