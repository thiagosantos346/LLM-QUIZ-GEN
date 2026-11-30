# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for pure HTTP local LLM inspection, model update, and role routing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    InstalledModelInfo,
    LoadedModelInfo,
    LocalRuntimeStatus,
    ModelPullProgress,
)
from src.infrastructure.llm.ollama_runtime_adapter import GTX_1650_PRESETS
from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("local_llm_runtime.feature")


class _MockHttpOllamaRuntime(ILocalLlmRuntimePort):
    def __init__(self) -> None:
        self.updates: dict[str, ModelPullProgress] = {}

    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            online=True,
            endpoint="http://127.0.0.1:11434",
            vram_total_mb=4096,
            vram_used_mb=2800,
            loaded_models=(
                LoadedModelInfo(name="qwen3:4b", size_vram_mb=2800, size_total_mb=2800),
            ),
            installed_models=(
                InstalledModelInfo(
                    name="nomic-embed-text:latest",
                    size_mb=274,
                    modified_at="2026-11-30T10:00:00Z",
                ),
                InstalledModelInfo(
                    name="qwen3:4b",
                    size_mb=2560,
                    modified_at="2026-11-30T10:05:00Z",
                ),
            ),
        )

    def update_model(self, model_name: str) -> ModelPullProgress:
        prog = ModelPullProgress(
            model_name=model_name,
            status="completed",
            completed_bytes=2500,
            total_bytes=2500,
            percent=100,
        )
        self.updates[model_name] = prog
        return prog

    def get_update_progress(self, model_name: str) -> ModelPullProgress:
        return self.updates.get(
            model_name,
            ModelPullProgress(
                model_name=model_name,
                status="idle",
                completed_bytes=0,
                total_bytes=0,
                percent=0,
            ),
        )

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)


@given(
    "uma API FastAPI conectada a um servidor Ollama externo simulado via HTTP",
    target_fixture="ctx",
)
def setup_pure_http_local_llm_api(tmp_path: Path) -> dict[str, Any]:
    runtime = _MockHttpOllamaRuntime()
    container = build_container(
        db_path=tmp_path / "local_llm_http.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        local_runtime=runtime,
    )
    client = TestClient(create_app(container))
    return {"client": client, "runtime": runtime}


@when("consulto GET /api/v1/local-llm/status", target_fixture="status_resp")
def fetch_status(ctx: dict[str, Any]) -> Any:
    client: TestClient = ctx["client"]
    return client.get("/api/v1/local-llm/status")


@then("o status deve indicar online true, modelos instalados e is_installed nos presets")
def assert_status_and_presets(status_resp: Any) -> None:
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["online"] is True
    assert body["vram_total_mb"] == 4096
    assert len(body["installed_models"]) == 2
    by_name = {p["model_name"]: p["is_installed"] for p in body["presets"]}
    assert by_name["nomic-embed-text"] is True
    assert by_name["qwen3:4b"] is True
    assert by_name["qwen2.5vl:3b"] is False


@then("as rotas legadas /start e /stop não devem existir")
def assert_start_stop_removed(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    assert client.post("/api/v1/local-llm/start").status_code == 404
    assert client.post("/api/v1/local-llm/stop").status_code == 404


@when("configuro EMBEDDINGS para prof-ollama e GENERATION para prof-groq")
def configure_simultaneous_roles(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    r1 = client.put(
        "/api/v1/local-llm/roles",
        json={"role": "embeddings", "profile_id": "prof-ollama"},
    )
    r2 = client.put(
        "/api/v1/local-llm/roles",
        json={"role": "generation", "profile_id": "prof-groq"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200


@then("o roteamento simultâneo deve persistir ambos os papéis sem conflito")
def assert_simultaneous_roles(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    resp = client.get("/api/v1/local-llm/roles")
    assert resp.status_code == 200
    bindings = resp.json()["bindings"]
    assert bindings["embeddings"] == "prof-ollama"
    assert bindings["generation"] == "prof-groq"


@when("disparo POST /api/v1/local-llm/models/update para qwen3:4b")
def trigger_update(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    resp = client.post("/api/v1/local-llm/models/update", json={"model_name": "qwen3:4b"})
    assert resp.status_code == 200


@then(
    "o progresso da atualização deve estar disponível em "
    "GET /api/v1/local-llm/models/update/qwen3:4b"
)
def assert_update_progress(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    prog_resp = client.get("/api/v1/local-llm/models/update/qwen3:4b")
    assert prog_resp.status_code == 200
    assert prog_resp.json()["percent"] == 100
