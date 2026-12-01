# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for pure HTTP local LLM inspection and role routing."""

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
)
from src.infrastructure.llm.ollama_runtime_adapter import GTX_1650_PRESETS
from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("local_llm_runtime.feature")


class _MockHttpOllamaRuntime(ILocalLlmRuntimePort):
    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            online=True,
            endpoint="http://127.0.0.1:11434",
            vram_total_mb=4096,
            vram_used_mb=1100,
            loaded_models=(
                LoadedModelInfo(
                    name="deepseek-r1:1.5b", size_vram_mb=1100, size_total_mb=1120
                ),
            ),
            installed_models=(
                InstalledModelInfo(
                    name="deepseek-r1:1.5b",
                    size_mb=1120,
                    modified_at="2026-12-01T09:00:00Z",
                ),
                InstalledModelInfo(
                    name="nomic-embed-text:latest",
                    size_mb=274,
                    modified_at="2026-12-01T09:01:00Z",
                ),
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


@then("o status deve indicar online true, modelos instalados e apenas os 2 presets oficiais")
def assert_status_and_presets(status_resp: Any) -> None:
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["online"] is True
    assert body["vram_total_mb"] == 4096
    assert len(body["installed_models"]) == 2
    by_name = {p["model_name"]: p["is_installed"] for p in body["presets"]}
    assert set(by_name.keys()) == {"deepseek-r1:1.5b", "nomic-embed-text"}
    assert by_name["deepseek-r1:1.5b"] is True
    assert by_name["nomic-embed-text"] is True


@then("as rotas legadas /start, /stop e /models/update não devem existir")
def assert_legacy_routes_removed(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    assert client.post("/api/v1/local-llm/start").status_code == 404
    assert client.post("/api/v1/local-llm/stop").status_code == 404
    assert (
        client.post("/api/v1/local-llm/models/update", json={"model_name": "deepseek-r1:1.5b"})
        .status_code
        == 404
    )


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
