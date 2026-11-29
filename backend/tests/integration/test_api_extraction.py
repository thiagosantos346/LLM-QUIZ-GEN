# SPDX-License-Identifier: AGPL-3.0-only
"""Integration tests: FastAPI endpoints, synthetic 2-column PDF + image, URL & SQLite."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
import pymupdf
from fastapi.testclient import TestClient

from src.domain import LlmProfile
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory
from src.infrastructure.parsers.answer_key_parser import PdfAnswerKeyParser
from src.infrastructure.parsers.web_parser import BeautifulSoupWebParser
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _make_png_bytes() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 30), False)
    pix.set_rect(pix.irect, (30, 90, 200))
    return bytes(pix.tobytes("png"))


def _build_two_column_exam_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Full-width associated text header
    page.insert_textbox(
        pymupdf.Rect(40, 30, 555, 110),
        "Texto para as questões 1 a 2\nO Tribunal de Contas fiscaliza recursos públicos.",
        fontsize=10,
    )
    # Left column: Question 1 + embedded image
    page.insert_textbox(
        pymupdf.Rect(40, 130, 280, 320),
        "QUESTÃO 1\nAnalise a figura e calcule $x = 2 + 2$:\nA) 3\nB) 4\nC) 5",
        fontsize=10,
    )
    page.insert_image(pymupdf.Rect(40, 330, 140, 405), stream=_make_png_bytes())
    # Right column: Question 2
    page.insert_textbox(
        pymupdf.Rect(310, 130, 555, 320),
        "QUESTÃO 2\nO valor R$ 1.500,00 é protegido pela fiscalização.\nA) Correto\nB) Incorreto",
        fontsize=10,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return bytes(pdf_bytes)


def _build_answer_key_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 60), "01 B\n02 ANULADA\n", fontsize=11)
    data = doc.tobytes()
    doc.close()
    return bytes(data)


def test_pdf_extraction_endpoint_crops_image_saves_sqlite_and_serves_asset(tmp_path: Path) -> None:
    db_path = tmp_path / "exam.db"
    assets_dir = tmp_path / "assets"
    container = build_container(db_path=db_path, assets_dir=assets_dir)
    client = TestClient(create_app(container))

    resp = client.post(
        "/api/v1/extractions/pdf",
        files={
            "exam_pdf": ("prova.pdf", _build_two_column_exam_pdf(), "application/pdf"),
            "answer_key_pdf": ("gabarito.pdf", _build_answer_key_pdf(), "application/pdf"),
        },
        data={
            "board": "FGV",
            "year": "2025",
            "two_column": "true",
            "enrich_images_with_llm": "false",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["question_count"] == 2

    q1, q2 = body["questions"]
    assert q1["original_number"] == 1
    assert q1["answer"] == "B"
    assert q1["status"] == "valida"
    assert "Tribunal de Contas" in (q1["associated_text"] or "")
    assert len(q1["assets"]) == 1

    asset_url = q1["assets"][0]["url"]
    asset_resp = client.get(asset_url)
    assert asset_resp.status_code == 200
    assert asset_resp.content[:8] == b"\x89PNG\r\n\x1a\n"

    assert q2["original_number"] == 2
    assert q2["status"] == "anulada"
    assert q2["answer"] is None

    # Verify SQLite persistence
    listed = client.get("/api/v1/questions", params={"board": "fgv"}).json()
    assert len(listed) == 2


def test_pdf_without_answer_key_can_be_patched_later(tmp_path: Path) -> None:
    container = build_container(db_path=tmp_path / "exam.db", assets_dir=tmp_path / "assets")
    client = TestClient(create_app(container))

    resp = client.post(
        "/api/v1/extractions/pdf",
        files={"exam_pdf": ("prova.pdf", _build_two_column_exam_pdf(), "application/pdf")},
        data={"board": "FCC", "year": "2024"},
    )
    assert resp.status_code == 200
    q1 = resp.json()["questions"][0]
    assert q1["status"] == "pendente_gabarito"

    patched = client.patch(
        f"/api/v1/questions/{q1['uid']}/answer-key",
        json={"answer": "B", "status": "valida"},
    )
    assert patched.status_code == 200
    assert patched.json()["answer"] == "B"
    assert patched.json()["status"] == "valida"


def test_url_extraction_and_provider_endpoints(tmp_path: Path) -> None:
    html = """
    <html><body>
      <nav>Menu Ignorado</nav>
      <main>
        <p>QUESTÃO 1</p>
        <p>Qual protocolo padroniza ferramentas para agentes de IA?</p>
        <p>A) FTP</p>
        <p>B) MCP</p>
      </main>
    </body></html>
    """
    transport = httpx.MockTransport(lambda req: httpx.Response(200, text=html))
    container = build_container(db_path=tmp_path / "exam.db", assets_dir=tmp_path / "assets")
    container.extract_url._web_parser = BeautifulSoupWebParser(  # noqa: SLF001
        client=httpx.Client(transport=transport)
    )
    client = TestClient(create_app(container))

    resp = client.post(
        "/api/v1/extractions/url",
        json={
            "url": "https://example.com/prova",
            "board": "FGV",
            "year": 2025,
            "answer_key_text": "1 B",
        },
    )
    assert resp.status_code == 200
    q = resp.json()["questions"][0]
    assert q["answer"] == "B"
    assert "Menu Ignorado" not in q["statement"]

    # Providers CRUD
    created = client.post(
        "/api/v1/providers",
        json={
            "name": "Local Ollama",
            "kind": "ollama",
            "base_url": "http://localhost:11434/v1",
            "api_key": "",
            "model_id": "llava:7b",
            "is_active": True,
        },
    )
    assert created.status_code == 201
    assert created.json()["is_active"] is True


def test_openai_compatible_factory_and_optional_vision_enricher(tmp_path: Path) -> None:
    profile = LlmProfile(
        id="p-test",
        name="OR",
        kind="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key="sk-test",
        model_id="meta-llama/vision:free",
        is_active=True,
    )
    sdk_client = OpenAiCompatibleClientFactory().create(profile)
    assert str(sdk_client.base_url).startswith("https://openrouter.ai/api/v1")

    # Test vision enricher via container override
    container = build_container(db_path=tmp_path / "exam.db", assets_dir=tmp_path / "assets")
    container.extract_pdf._vision = SimpleNamespace(  # type: ignore[assignment]
        describe_image=lambda path, prof: f"Gráfico em {path.name} via {prof.model_id}"
    )
    container.providers.save(profile)
    client = TestClient(create_app(container))

    resp = client.post(
        "/api/v1/extractions/pdf",
        files={"exam_pdf": ("prova.pdf", _build_two_column_exam_pdf(), "application/pdf")},
        data={"board": "FGV", "enrich_images_with_llm": "true"},
    )
    assert resp.status_code == 200
    q1 = resp.json()["questions"][0]
    assert q1["visual_description"] is not None
    assert "meta-llama/vision:free" in q1["visual_description"]
    assert PdfAnswerKeyParser().parse("1 A")[1].answer == "A"
