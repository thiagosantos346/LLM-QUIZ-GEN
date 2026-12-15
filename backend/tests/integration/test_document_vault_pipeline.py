# SPDX-License-Identifier: AGPL-3.0-only
"""Integration tests for Phases 1, 2 & 3: PDF Vault, LLM Auto-Match & Selective RAG Extraction."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient

from src.domain import IDocumentPairingLlmPort, LlmPairSuggestion, StoredPdfDocument
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _make_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(pymupdf.Rect(50, 70, 540, 760), text, fontsize=10)
    data = bytes(doc.tobytes())
    doc.close()
    return data


def _sample_categorized_exam_pdf() -> bytes:
    page1 = "\n".join(
        [
            "FUNDAÇÃO CARLOS CHAGAS - FCC - TCE-GO 2024 - Caderno Tipo 001",
            "LÍNGUA PORTUGUESA",
            "1. Assinale a frase correta quanto à concordância verbal:",
            "(A) Fazem dois anos que estudo auditoria.",
            "(B) Houveram muitos candidatos aprovados.",
            "(C) Trata-se de questões relevantes para o controle externo.",
            "(D) Aluga-se salas no tribunal.",
            "(E) Existe normas antigas.",
            "2. Sobre a crase, está correto:",
            "(A) Entregou à ele o relatório.",
            "(B) Refiro-me à auditoria governamental realizada.",
            "(C) Foi à pé ao tribunal.",
            "(D) Chegou à uma hora qualquer.",
            "(E) Começou à analisar os dados.",
            "TECNOLOGIA DA INFORMAÇÃO",
            "3. Em bancos de dados relacionais, a 3ª Forma Normal elimina:",
            "(A) chaves primárias simples.",
            "(B) dependências transitivas entre atributos não chave.",
            "(C) índices B-Tree.",
            "(D) transações ACID.",
            "(E) junções externas.",
            "4. Em Engenharia de Software, o princípio da Inversão de Dependência afirma que:",
            "(A) módulos de alto nível devem depender de abstrações.",
            "(B) classes concretas não podem usar interfaces.",
            "(C) o domínio deve importar o framework HTTP.",
            "(D) bancos relacionais substituem testes unitários.",
            "(E) toda função deve ser global.",
        ]
    )
    return _make_pdf([page1])


def _sample_answer_key_pdf() -> bytes:
    return _make_pdf(
        [
            "GABARITO DEFINITIVO - FCC - TCE-GO 2024 - Caderno Tipo 001\n"
            "01 - C\n02 - B\n03 - B\n04 - A\n"
        ]
    )


class _MockPairingLlm(IDocumentPairingLlmPort):
    def __init__(self) -> None:
        self.called = False

    def suggest_pairs(
        self,
        exams: list[StoredPdfDocument],
        answer_keys: list[StoredPdfDocument],
    ) -> list[LlmPairSuggestion]:
        self.called = True
        if not exams or not answer_keys:
            return []
        return [
            LlmPairSuggestion(
                exam_doc_id=exams[0].id,
                answer_key_doc_id=answer_keys[0].id,
                confidence_score=0.94,
                match_reason="Mesma banca FCC, órgão TCE-GO 2024 e Caderno Tipo 001",
            )
        ]


def test_phase1_2_3_vault_upload_llm_automatch_selective_extract_and_rag_labeling(
    tmp_path: Path,
) -> None:
    mock_llm = _MockPairingLlm()
    container = build_container(
        db_path=tmp_path / "vault.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
        pairing_llm=mock_llm,
    )
    client = TestClient(create_app(container))

    # Register a PublicNotice with IT topics for RAG labeling
    notice_resp = client.post(
        "/api/v1/public-notices",
        json={
            "id": "edital-tce-go-ti",
            "title": "TCE-GO TI 2027",
            "raw_text": "1. Banco de Dados\n2. Engenharia de Software",
            "extracted_nodes": [
                {
                    "id": "t-bd",
                    "title": "Banco de Dados Relacionais e Normalização",
                    "children": [],
                },
                {
                    "id": "t-es",
                    "title": "Engenharia de Software e Princípios SOLID",
                    "children": [],
                },
            ],
            "created_at": "2026-12-01T10:00:00Z",
        },
    )
    assert notice_resp.status_code == 201

    # PHASE 1: Pure upload (NO questions extracted yet)
    exam_pdf = _sample_categorized_exam_pdf()
    key_pdf = _sample_answer_key_pdf()
    up_resp = client.post(
        "/api/v1/documents/upload",
        files=[
            ("files", ("prova_tce_go_fcc_2024.pdf", exam_pdf, "application/pdf")),
            ("files", ("gabarito_tce_go_fcc_2024.pdf", key_pdf, "application/pdf")),
        ],
    )
    assert up_resp.status_code == 201
    uploaded = up_resp.json()
    assert len(uploaded) == 2
    assert {d["detected_kind"] for d in uploaded} == {"EXAM", "ANSWER_KEY"}
    assert all(d["status"] == "UPLOADED" for d in uploaded)
    assert client.get("/api/v1/questions").json() == []

    # PHASE 2: Auto-match with LLM support
    match_resp = client.post("/api/v1/documents/auto-match")
    assert match_resp.status_code == 200
    match_body = match_resp.json()
    assert mock_llm.called is True
    assert len(match_body["created_pairs"]) == 1
    assert match_body["remaining_orphan_exams"] == 0
    assert match_body["remaining_orphan_keys"] == 0
    pair_id = match_body["created_pairs"][0]["id"]

    # PHASE 3A: Inspect internal categories before extracting
    cats_resp = client.get(f"/api/v1/documents/pairs/{pair_id}/categories")
    assert cats_resp.status_code == 200
    cats = cats_resp.json()
    cat_names = [c["name"] for c in cats]
    assert any("Portuguesa" in n for n in cat_names)
    assert any("Tecnologia" in n for n in cat_names)

    ti_cat = next(c["name"] for c in cats if "Tecnologia" in c["name"])

    # PHASE 3B: Selective extraction ONLY of "Tecnologia da Informação" + RAG labeling
    ext_resp = client.post(
        f"/api/v1/documents/pairs/{pair_id}/extract",
        json={
            "selected_categories": [ti_cat],
            "public_notice_id": "edital-tce-go-ti",
        },
    )
    assert ext_resp.status_code == 200
    ext_body = ext_resp.json()
    assert ext_body["extracted_count"] == 2
    nums = [q["original_number"] for q in ext_body["questions"]]
    assert nums == [3, 4]
    by_num = {q["original_number"]: q for q in ext_body["questions"]}
    assert by_num[3]["answer"] == "B"
    assert by_num[4]["answer"] == "A"
    # Topic labeling is performed exclusively by LlmQuestionTopicClassifier (never BM25 heuristics)
    assert ext_body["labeled_count"] == 0
    assert all(q["edital_topic_id"] is None for q in ext_body["questions"])


def test_phase1_and_2_manual_pairing_replace_and_delete_document(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "vault_manual.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    up = client.post(
        "/api/v1/documents/upload",
        files=[
            ("files", ("caderno_a.pdf", _sample_categorized_exam_pdf(), "application/pdf")),
            ("files", ("gabarito_oficial.pdf", _sample_answer_key_pdf(), "application/pdf")),
        ],
    )
    assert up.status_code == 201
    docs = up.json()
    exam_doc = next(d for d in docs if d["detected_kind"] == "EXAM")
    key_doc = next(d for d in docs if d["detected_kind"] == "ANSWER_KEY")

    # Manual pairing
    pair_resp = client.post(
        "/api/v1/documents/pairs",
        json={"exam_doc_id": exam_doc["id"], "answer_key_doc_id": key_doc["id"]},
    )
    assert pair_resp.status_code == 201
    pair_id = pair_resp.json()["id"]

    # Replace exam document preserving pair_id
    rep_pdf = _sample_categorized_exam_pdf()
    rep_resp = client.post(
        f"/api/v1/documents/{exam_doc['id']}/replace",
        files={"file": ("caderno_a_corrigido.pdf", rep_pdf, "application/pdf")},
    )
    assert rep_resp.status_code == 200
    assert rep_resp.json()["filename"] == "caderno_a_corrigido.pdf"
    assert rep_resp.json()["pair_id"] == pair_id

    # Delete answer key dissolves pair and returns exam to orphan_exams
    del_resp = client.delete(f"/api/v1/documents/{key_doc['id']}")
    assert del_resp.status_code == 200

    listing = client.get("/api/v1/documents").json()
    assert len(listing["pairs"]) == 0
    assert len(listing["orphan_exams"]) == 1
    assert listing["orphan_exams"][0]["id"] == exam_doc["id"]
    assert listing["orphan_exams"][0]["status"] == "UPLOADED"


def test_automatch_matches_same_organ_pci_slugs_without_cross_pairing(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "vault_slugs.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    exam_pdf = _sample_categorized_exam_pdf()
    key_pdf = _sample_answer_key_pdf()
    files = [
        (
            "files",
            (
                "auditor-tce-pa-administracao-fgv-2024___auditor_administracao.pdf",
                exam_pdf,
                "application/pdf",
            ),
        ),
        (
            "files",
            (
                "auditor-tce-pa-ciencia-de-dados-fgv-2024___auditor_ciencia_de_dados.pdf",
                exam_pdf,
                "application/pdf",
            ),
        ),
        (
            "files",
            (
                "auditor-tce-pa-ciencia-de-dados-fgv-2024___gabarito.pdf",
                key_pdf,
                "application/pdf",
            ),
        ),
        (
            "files",
            (
                "auditor-tce-pa-administracao-fgv-2024___gabarito.pdf",
                key_pdf,
                "application/pdf",
            ),
        ),
    ]
    up = client.post("/api/v1/documents/upload", files=files)
    assert up.status_code == 201

    match_resp = client.post("/api/v1/documents/auto-match")
    assert match_resp.status_code == 200
    body = match_resp.json()
    assert len(body["created_pairs"]) == 2
    assert body["remaining_orphan_exams"] == 0
    assert body["remaining_orphan_keys"] == 0

    listing = client.get("/api/v1/documents").json()
    for pair in listing["pairs"]:
        e_slug = pair["exam_document"]["filename"].split("___")[0]
        k_slug = pair["answer_key_document"]["filename"].split("___")[0]
        assert e_slug == k_slug


def test_category_inspection_persists_supports_batch_pending_and_force_redo(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "vault_inspect.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    exam_pdf = _sample_categorized_exam_pdf()
    key_pdf = _sample_answer_key_pdf()
    up = client.post(
        "/api/v1/documents/upload",
        files=[
            ("files", ("conc-a-fgv-2024___prova.pdf", exam_pdf, "application/pdf")),
            ("files", ("conc-a-fgv-2024___gabarito.pdf", key_pdf, "application/pdf")),
            ("files", ("conc-b-fgv-2024___prova.pdf", exam_pdf, "application/pdf")),
            ("files", ("conc-b-fgv-2024___gabarito.pdf", key_pdf, "application/pdf")),
        ],
    )
    assert up.status_code == 201
    match = client.post("/api/v1/documents/auto-match")
    assert match.status_code == 200
    pair_ids = [p["id"] for p in match.json()["created_pairs"]]
    assert len(pair_ids) == 2

    # Initially neither pair is inspected
    listing0 = client.get("/api/v1/documents").json()
    assert all(p["categories_inspected_at"] is None for p in listing0["pairs"])

    # Inspect only the first pair
    first_cats = client.get(f"/api/v1/documents/pairs/{pair_ids[0]}/categories")
    assert first_cats.status_code == 200
    assert len(first_cats.json()) >= 2

    listing1 = client.get("/api/v1/documents").json()
    by_id1 = {p["id"]: p for p in listing1["pairs"]}
    assert by_id1[pair_ids[0]]["categories_inspected_at"] is not None
    assert len(by_id1[pair_ids[0]]["inspected_categories"]) >= 2
    assert by_id1[pair_ids[1]]["categories_inspected_at"] is None

    # Batch inspect pending should inspect ONLY the second pair
    batch = client.post("/api/v1/documents/pairs/inspect-pending")
    assert batch.status_code == 200
    assert batch.json()["inspected_count"] == 1
    assert pair_ids[1] in batch.json()["results"]

    # Force redo on the first pair succeeds and keeps persisted categories
    redo = client.get(f"/api/v1/documents/pairs/{pair_ids[0]}/categories", params={"force": "true"})
    assert redo.status_code == 200
    assert len(redo.json()) >= 2
