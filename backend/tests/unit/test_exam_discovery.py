# SPDX-License-Identifier: AGPL-3.0-only
"""Unit & API tests for AI-driven exam discovery via PCI Concursos MCP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.application.services.exam_discovery_service import ExamDiscoveryService
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.application.use_cases.document_vault_use_cases import UploadDocumentsUseCase
from src.domain import (
    DiscoveredExam,
    DownloadedExamFile,
    ExamDownloadResult,
    IExamDiscoveryMcpPort,
    ILlmJsonGatewayPort,
    LlmProfile,
)
from src.infrastructure.mcp.pci_concursos_mcp_client import PciConcursosMcpClient
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository
from src.infrastructure.persistence.sqlite_documents_repository import SqliteDocumentVaultRepository
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteRoleRoutingRepository,
)
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


class _FakeMcpPort(IExamDiscoveryMcpPort):
    def __init__(self, *, block_antibot: bool = False) -> None:
        self.queries_called: list[str] = []
        self._block_antibot = block_antibot

    def search_exams(self, query: str) -> list[DiscoveredExam]:
        self.queries_called.append(query)
        return [
            DiscoveredExam(
                external_id="34794448",
                title="Analista de Controle Externo - Tecnologia da Informação",
                organization="TCE/GO",
                year=2024,
                board="FGV",
                page_url="https://www.pciconcursos.com.br/provas/download/analista-ti-tce-go-fgv-2024",
                slug="analista-ti-tce-go-fgv-2024",
            ),
            DiscoveredExam(
                external_id="35465209",
                title="Analista de Controle Externo - Contas Públicas",
                organization="TCE/PE",
                year=2025,
                board="FGV",
                page_url="https://www.pciconcursos.com.br/provas/download/analista-contas-tce-pe-fgv-2025",
                slug="analista-contas-tce-pe-fgv-2025",
            ),
        ]

    def download_exam_pdfs(self, exam: DiscoveredExam) -> ExamDownloadResult:
        if self._block_antibot:
            return ExamDownloadResult(
                files=(),
                blocked_by_antibot=True,
                detail="Turnstile ativo",
            )
        # Minimal valid PDF bytes for UploadDocumentsUseCase
        minimal_pdf = (
            b"%PDF-1.4\n1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
            b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
            b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
            b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
            b"0000000058 00000 n \n0000000115 00000 n \n"
            b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n183\n%%EOF\n"
        )
        return ExamDownloadResult(
            files=(
                DownloadedExamFile(
                    filename=f"{exam.slug}___prova.pdf",
                    content=minimal_pdf,
                    url=f"{exam.page_url}/prova.pdf",
                ),
            ),
            blocked_by_antibot=False,
            detail="1 PDF baixado.",
        )


class _FakeLlmGateway(ILlmJsonGatewayPort):
    def complete_json(
        self,
        *,
        profile: LlmProfile,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
        timeout_seconds: float = 90.0,
    ) -> dict[str, Any] | list[Any] | None:
        if "pesquisar_provas" in system_prompt:
            return {"queries": ["FGV Analista Controle Externo TI", "FGV TCE GO"]}
        return {
            "rankings": [
                {
                    "slug": "analista-ti-tce-go-fgv-2024",
                    "relevance_score": 96,
                    "relevance_reason": (
                        "Prova oficial do TCE-GO pela FGV com foco em TI."
                    ),
                    "target_topics": ["Engenharia de Software", "Segurança da Informação"],
                }
            ]
        }


def _seed_notice(repo: SqlitePublicNoticeRepository) -> str:
    notice_id = "edital-tce-go-ti"
    repo.save(
        {
            "id": notice_id,
            "title": "TCE GO - TI",
            "raw_text": "Engenharia de Software; Segurança da Informação; Banco de Dados",
            "extracted_nodes": [
                {
                    "id": "axis-ti",
                    "title": "Tecnologia da Informação",
                    "children": [
                        {"id": "sub-eng", "title": "Engenharia de Software", "children": []},
                        {"id": "sub-sec", "title": "Segurança da Informação", "children": []},
                        {"id": "sub-db", "title": "Banco de Dados", "children": []},
                    ],
                }
            ],
            "created_at": "2026-12-15T10:00:00Z",
        }
    )
    # 0q for sub-eng (GAP), 2q for sub-sec (LOW), 6q for sub-db (COVERED)
    mapping: dict[str, str | None] = {
        "q-sec-1": "sub-sec",
        "q-sec-2": "sub-sec",
        **{f"q-db-{i}": "sub-db" for i in range(6)},
    }
    repo.save_classifications(notice_id, mapping, "gemma4:e2b", "2026-12-15T10:00:00Z")
    return notice_id


def test_pci_mcp_client_extracts_exams_from_rpc_payload() -> None:
    rpc_payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "data": [
                                {
                                    "id": 34794448,
                                    "descricao": "Analista de Controle Externo",
                                    "orgao": "TCE/GO",
                                    "ano": 2024,
                                    "organizadora": "FGV",
                                    "link": "https://www.pciconcursos.com.br/provas/download/analista-tce-go-fgv-2024",
                                }
                            ]
                        }
                    ),
                }
            ]
        },
    }
    exams = PciConcursosMcpClient._extract_exams_from_rpc(rpc_payload)
    assert len(exams) == 1
    assert exams[0].external_id == "34794448"
    assert exams[0].board == "FGV"
    assert exams[0].year == 2024
    assert exams[0].slug == "analista-tce-go-fgv-2024"


def test_discovery_service_analyzes_gaps_and_streams_ranked_exams(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()

    notices_repo = SqlitePublicNoticeRepository(db_path)
    notice_id = _seed_notice(notices_repo)

    p_repo = SqliteProviderRepository(db_path)
    p_repo.save(
        LlmProfile(
            id="local-ollama",
            name="Ollama",
            kind="ollama",
            base_url="http://127.0.0.1:11434/v1",
            api_key="",
            model_id="gemma4:e2b",
            role="generator",
        )
    )
    p_repo.set_active("local-ollama")
    router = RoleBasedLlmRouter(
        profiles=p_repo,
        routing=SqliteRoleRoutingRepository(db_path),
    )
    vault_repo = SqliteDocumentVaultRepository(db_path)
    upload_uc = UploadDocumentsUseCase(vault_repo, docs_dir)
    fake_mcp = _FakeMcpPort()

    svc = ExamDiscoveryService(
        mcp_port=fake_mcp,
        notices_repo=notices_repo,
        role_router=router,
        vault_repo=vault_repo,
        upload_documents=upload_uc,
        llm_gateway=_FakeLlmGateway(),
    )

    gaps = svc.analyze_notice_gaps(notice_id, min_questions_per_topic=5)
    assert gaps["gap_count"] == 1
    assert gaps["low_count"] == 1
    assert gaps["covered_count"] == 1
    assert gaps["topics"][0]["topic_id"] == "sub-eng"
    assert gaps["topics"][0]["status"] == "GAP"

    events = list(
        svc.iter_discover_exams(
            notice_id=notice_id,
            mode="fill_gaps",
            preferred_boards=["FGV"],
        )
    )
    progress_events = [e for e in events if e["event"] == "progress"]
    done_events = [e for e in events if e["event"] == "done"]
    assert len(progress_events) >= 3
    assert len(done_events) == 1

    done = done_events[0]
    assert done["percent"] == 100
    assert done["queries_executed"] == ["FGV Analista Controle Externo TI", "FGV TCE GO"]
    assert len(done["candidates"]) == 2
    assert done["candidates"][0]["slug"] == "analista-ti-tce-go-fgv-2024"
    assert done["candidates"][0]["relevance_score"] == 96
    assert done["candidates"][0]["already_in_vault"] is False


def test_discovery_api_endpoints_stream_and_import(tmp_path: Path) -> None:
    fake_mcp = _FakeMcpPort(block_antibot=True)
    container = build_container(
        db_path=tmp_path / "api.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
        exam_discovery_mcp=fake_mcp,
    )
    notice_id = _seed_notice(container.notices_repo)
    app = create_app(container)
    client = TestClient(app)

    r_gaps = client.get(f"/api/v1/discovery/notices/{notice_id}/gaps")
    assert r_gaps.status_code == 200
    assert r_gaps.json()["gap_count"] == 1

    r_stream = client.post(
        f"/api/v1/discovery/notices/{notice_id}/search?stream=true",
        json={"mode": "fill_gaps", "preferred_boards": ["FGV"]},
    )
    assert r_stream.status_code == 200
    lines = [json.loads(ln) for ln in r_stream.text.splitlines() if ln.strip()]
    assert lines[-1]["event"] == "done"
    assert len(lines[-1]["candidates"]) >= 1

    r_import = client.post(
        "/api/v1/discovery/import",
        json={
            "external_id": "34794448",
            "slug": "analista-ti-tce-go-fgv-2024",
            "title": "Analista TI",
            "organization": "TCE/GO",
            "year": 2024,
            "board": "FGV",
            "page_url": "https://www.pciconcursos.com.br/provas/download/analista-ti-tce-go-fgv-2024",
        },
    )
    assert r_import.status_code == 200
    body = r_import.json()
    assert body["status"] == "antibot_blocked"
    assert body["blocked_by_antibot"] is True
