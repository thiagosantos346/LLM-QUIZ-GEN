# SPDX-License-Identifier: AGPL-3.0-only
"""Boot & startup contract smoke tests (clean DB, legacy DB, offline Ollama, real Uvicorn port)."""

from __future__ import annotations

import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    LocalRuntimeStatus,
    ModelPullProgress,
)
from src.infrastructure.llm.ollama_runtime_adapter import GTX_1650_PRESETS
from src.infrastructure.persistence.sqlite_repositories import SqliteQuestionRepository
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


class _OfflineOllamaStub(ILocalLlmRuntimePort):
    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            online=False,
            endpoint="http://127.0.0.1:11434",
            vram_total_mb=4096,
            vram_used_mb=0,
            loaded_models=(),
            installed_models=(),
        )

    def update_model(self, model_name: str) -> ModelPullProgress:
        return ModelPullProgress(
            model_name=model_name, status="idle", completed_bytes=0, total_bytes=0, percent=0
        )

    def get_update_progress(self, model_name: str) -> ModelPullProgress:
        return self.update_model(model_name)

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)


def _assert_all_startup_routes_200(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "ok", "version": "1.0.0"}

    api_health = client.get("/api/v1/health")
    assert api_health.status_code == 200
    assert api_health.json()["status"] == "ok"

    for path in (
        "/api/v1/questions",
        "/api/v1/public-notices",
        "/api/v1/attempts",
        "/api/v1/providers",
        "/api/v1/local-llm/status",
        "/api/v1/local-llm/roles",
        "/api/v1/rag/status",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}: {resp.text}"


def test_clean_boot_all_startup_routes_return_200_with_ollama_offline(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "clean.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        local_runtime=_OfflineOllamaStub(),
    )
    client = TestClient(create_app(container))
    _assert_all_startup_routes_200(client)


def test_populated_legacy_boot_survives_incomplete_and_corrupt_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_boot.db"
    SqliteQuestionRepository(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO extracted_questions (
              uid, exam_uid, original_number, board, statement, alternatives_json,
              status, assets_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("leg-0", "leg", 1, "FCC", "Questao legada", "{}", "pendente_gabarito", "[]"),
        )
        conn.execute(
            """
            INSERT INTO extracted_questions (
              uid, exam_uid, original_number, board, statement, alternatives_json,
              status, assets_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("bad-row", "leg", 2, "FCC", "Corrupt", "{broken", "pendente_gabarito", "[]"),
        )

    container = build_container(
        db_path=db_path,
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        local_runtime=_OfflineOllamaStub(),
    )
    client = TestClient(create_app(container))
    _assert_all_startup_routes_200(client)
    assert len(client.get("/api/v1/questions").json()) == 1


def test_real_uvicorn_port_serves_health_200(tmp_path: Path) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    env_overrides = {
        "EXAM_ENGINE_DB": str(tmp_path / "live.db"),
        "EXAM_ENGINE_ASSETS_DIR": str(tmp_path / "assets"),
        "EXAM_ENGINE_CHROMA_DIR": str(tmp_path / "chroma"),
    }
    import os

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "src.presentation.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(Path(__file__).resolve().parents[2]),
        env={**os.environ, **env_overrides},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ok = False
        for _ in range(30):
            try:
                r = httpx.get(f"http://127.0.0.1:{port}/health", timeout=1.0)
                if r.status_code == 200 and r.json().get("status") == "ok":
                    ok = True
                    break
            except Exception:
                time.sleep(0.25)
        assert ok, f"Uvicorn failed to respond 200 on http://127.0.0.1:{port}/health"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
