# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for PdfRoleClassifierService, ExamAnswerKeyMatcherService and workspace SQLite."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.application.services.batch_ingestion_services import (
    ExamAnswerKeyMatcherService,
    PdfRoleClassifierService,
)
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def test_role_classifier_distinguishes_exam_key_and_material() -> None:
    clf = PdfRoleClassifierService()
    exam_text = "QUESTÃO 01\nAssinale a correta:\n(A) Opção A\n(B) Opção B\n(C) Opção C"
    key_text = "Gabarito Oficial Definitivo\n01 A\n02 B\n03 ANULADA\n04 C"
    law_text = "Lei Complementar nº 205, de 19 de maio de 2025. Dispõe sobre o controle interno."

    assert clf.classify("prova-fcc.pdf", exam_text) == "EXAM_BOOKLET"
    assert clf.classify("gab-fcc.pdf", key_text) == "ANSWER_KEY"
    assert clf.classify("lei-205.pdf", law_text) == "KNOWLEDGE_MATERIAL"


def test_matcher_prioritizes_definitive_over_preliminar() -> None:
    clf = PdfRoleClassifierService()
    matcher = ExamAnswerKeyMatcherService()
    exam = clf.extract_signature("prova_fgv_2025_tce_go_tipo1.pdf", "FGV 2025 TCE-GO Tipo 1")
    prelim = clf.extract_signature(
        "gabarito_preliminar_fgv_2025_tce_go_tipo1.pdf", "Gabarito Preliminar"
    )
    defin = clf.extract_signature(
        "gabarito_definitivo_fgv_2025_tce_go_tipo1.pdf", "Gabarito Definitivo Pós-Recurso"
    )
    other = clf.extract_signature("gabarito_fcc_2024_tipo2.pdf", "FCC 2024 Tipo 2")

    matched = matcher.match_batch([exam], [prelim, defin, other])
    assert matched[exam.filename][0].filename == defin.filename


def test_role_classifier_handles_fcc_gabaritos_and_cebraspe_booklets() -> None:
    clf = PdfRoleClassifierService()

    # FCC answer key containing "C. Gerais / C. Específicos" must NEVER be misclassified as EXAM
    fcc_key = (
        "Tribunal Regional do Trabalho da 14ª Região\n"
        "Relação dos gabaritos\n"
        "C. Gerais / C. Específicos / Discursiva-Redação\n"
        "Cargo ou opção A01 - ANALISTA JUDICIÁRIO\n"
        "C. Gerais / C. Específicos / Discursiva-Redação\n"
        "C. Gerais / C. Específicos / Discursiva-Redação\n"
    )
    assert (
        clf.classify(
            "analista-judiciario-trt-14-fcc-2016___gabarito.pdf",
            fcc_key,
        )
        == "ANSWER_KEY"
    )

    # CEBRASPE gab_preliminar with vertical table layout
    cebraspe_key = "PODER JUDICIÁRIO\nSUPERIOR TRIBUNAL DE JUSTIÇA\n1\n2\n3\n4\n5"
    assert (
        clf.classify(
            "analista-stj-cespe-2015___gab_preliminar_conhec_basic_todos_cargos.pdf",
            cebraspe_key,
        )
        == "ANSWER_KEY"
    )

    # CEBRASPE booklet with barcode and "julgue os itens"
    cebraspe_exam = (
        "||STF13_009_19N394849||\n"
        "CESPE/UnB – STF/2013\n"
        "CONHECIMENTOS ESPECÍFICOS\n"
        "Com relação à ISO 38500, julgue os itens seguintes."
    )
    assert (
        clf.classify(
            "analista-suporte-ti-stf-cespe-2013___stf13_009_19.pdf",
            cebraspe_exam,
        )
        == "EXAM_BOOKLET"
    )

    # CEBRASPE combined cover page (TRF-6)
    cebraspe_cover = (
        "CEBRASPE – TRF DA 6.ª REGIÃO – Edital: 2024\n"
        "Nesta prova, faça o que se pede, usando o espaço para rascunho."
    )
    assert clf.classify("AN5010~1.PDF", cebraspe_cover) == "EXAM_BOOKLET"


def test_matcher_enforces_pci_slug_and_organ_isolation_and_8dot3_headers() -> None:
    clf = PdfRoleClassifierService()
    matcher = ExamAnswerKeyMatcherService()

    # Two contests from the same board/year/organ but different specialties (different PCI slugs)
    ex_adm = clf.extract_signature(
        "auditor-tce-pa-administracao-fgv-2024___auditor_administracao.pdf",
        "FGV TCE-PA 2024 Administração",
    )
    ex_dados = clf.extract_signature(
        "auditor-tce-pa-ciencia-de-dados-fgv-2024___auditor_ciencia_de_dados.pdf",
        "FGV TCE-PA 2024 Ciência de Dados",
    )
    key_adm = clf.extract_signature(
        "auditor-tce-pa-administracao-fgv-2024___gabarito.pdf",
        "FGV TCE-PA 2024 Gabarito",
    )
    key_dados = clf.extract_signature(
        "auditor-tce-pa-ciencia-de-dados-fgv-2024___gabarito.pdf",
        "FGV TCE-PA 2024 Gabarito",
    )

    # Different slugs must NEVER cross-pair
    assert matcher.score_affinity(ex_adm, key_dados) < 0
    assert matcher.score_affinity(ex_dados, key_adm) < 0
    matched = matcher.match_batch([ex_adm, ex_dados], [key_dados, key_adm])
    assert matched[ex_adm.filename][0].filename == key_adm.filename
    assert matched[ex_dados.filename][0].filename == key_dados.filename

    # Windows 8.3 short filename matched via header organ (TRF-1) + normalized "tipo  1"
    short_exam = clf.extract_signature(
        "AN6289~1.PDF",
        "TRIBUNAL REGIONAL\nFEDERAL DA 1ª REGIÃO\nANALISTA JUDICIÁRIO\n"
        "ESPECIALIDADE: SUPORTE EM TECNOLOGIA DA INFORMAÇÃO\n"
        "PROVA OBJETIVA E PROVA DISCURSIVA\nTIPO 1 – BRANCA",
    )
    trf1_key = clf.extract_signature(
        "analista-suporte-em-tecnologia-da-informacao-trf-1-fgv-2024___gabarito_preliminar.pdf",
        "FGV TRF 1ª REGIÃO 2024 TIPO  1",
    )
    tjm_key = clf.extract_signature(
        "analista-ti-tjm-mg-instituto-consulplan-2021___gabaritos_oficiais.pdf",
        "CONSULPLAN TJM-MG 2021",
    )
    assert short_exam.organ == "TRF-1"
    assert trf1_key.organ == "TRF-1"
    assert matcher.score_affinity(short_exam, tjm_key) < 0
    assert matcher.score_affinity(short_exam, trf1_key) > 10.0


def test_workspace_public_notices_and_attempts_sqlite_endpoints(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "ws.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
    )
    client = TestClient(create_app(container))

    assert client.get("/api/v1/public-notices").json() == []
    assert client.get("/api/v1/attempts").json() == []

    notice = client.post(
        "/api/v1/public-notices",
        json={
            "id": "ed-1",
            "title": "TCE GO - TI",
            "raw_text": "Banco de Dados\nSQL; ACID.",
            "extracted_nodes": [{"id": "n1", "title": "Banco de Dados", "children": []}],
            "created_at": "2026-11-29T10:00:00Z",
        },
    )
    assert notice.status_code == 201
    assert len(client.get("/api/v1/public-notices").json()) == 1

    attempt = client.post(
        "/api/v1/attempts",
        json={
            "id": "att-1",
            "edital_id": "ed-1",
            "edital_title": "TCE GO - TI",
            "board": "FGV",
            "finished_at": "2026-11-29T11:00:00Z",
            "duration_seconds": 120,
            "question_results": [],
            "breakdown_by_topic": [],
            "distractor_errors": [],
        },
    )
    assert attempt.status_code == 201
    assert len(client.get("/api/v1/attempts", params={"edital_id": "ed-1"}).json()) == 1
