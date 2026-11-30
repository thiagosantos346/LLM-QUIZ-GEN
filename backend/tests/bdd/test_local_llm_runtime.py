# SPDX-License-Identifier: AGPL-3.0-only
"""BDD steps for managed local LLM runtime & role routing (Stage 6)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest_bdd import given, scenarios, then, when

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    LoadedModelInfo,
    LocalRuntimeStatus,
    ModelPullProgress,
)
from src.infrastructure.llm.ollama_runtime_adapter import GTX_1650_PRESETS
from src.presentation.dependencies import build_container
from src.presentation.main import create_app

scenarios("local_llm_runtime.feature")


class _MockOllamaRuntime(ILocalLlmRuntimePort):
    def __init__(self) -> None:
        self.running = False
        self.injected_env: dict[str, str] = {}
        self.pulls: dict[str, ModelPullProgress] = {}

    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            installed=True,
            running=self.running,
            endpoint="http://127.0.0.1:11434",
            gpu_detected="NVIDIA GeForce GTX 1650",
            vram_total_mb=4096,
            vram_used_mb=2800 if self.running else 0,
            loaded_models=(
                (LoadedModelInfo(name="qwen3:4b", size_vram_mb=2800, size_total_mb=2800),)
                if self.running
                else ()
            ),
            available_models=("nomic-embed-text",),
        )

    def start_service(self, env_overrides: dict[str, str]) -> LocalRuntimeStatus:
        self.injected_env = dict(env_overrides)
        self.running = True
        return self.get_status()

    def stop_service(self) -> LocalRuntimeStatus:
        self.running = False
        return self.get_status()

    def pull_model(self, model_name: str) -> ModelPullProgress:
        prog = ModelPullProgress(
            model_name=model_name,
            status="completed",
            completed_bytes=2500,
            total_bytes=2500,
            percent=100,
        )
        self.pulls[model_name] = prog
        return prog

    def get_pull_progress(self, model_name: str) -> ModelPullProgress:
        return self.pulls.get(
            model_name,
            ModelPullProgress(
                model_name=model_name,
                status="idle",
                completed_bytes=0,
                total_bytes=0,
                percent=0,
            ),
        )

    def list_installed_models(self) -> list[str]:
        return ["nomic-embed-text"]

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)


@given(
    "uma API FastAPI com runtime Ollama simulado em GTX 1650 4 GB",
    target_fixture="ctx",
)
def setup_local_llm_api(tmp_path: Path) -> dict[str, Any]:
    runtime = _MockOllamaRuntime()
    container = build_container(
        db_path=tmp_path / "local_llm.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        local_runtime=runtime,
    )
    client = TestClient(create_app(container))
    return {"client": client, "runtime": runtime}


@when("inicio o motor local via POST /api/v1/local-llm/start", target_fixture="start_resp")
def start_local_engine(ctx: dict[str, Any]) -> Any:
    client: TestClient = ctx["client"]
    return client.post("/api/v1/local-llm/start")


@then(
    "as variáveis OLLAMA_FLASH_ATTENTION, OLLAMA_KV_CACHE_TYPE e "
    "OLLAMA_MAX_LOADED_MODELS devem ser injetadas"
)
def assert_env_injected(ctx: dict[str, Any], start_resp: Any) -> None:
    runtime: _MockOllamaRuntime = ctx["runtime"]
    assert start_resp.status_code == 200
    assert runtime.injected_env["OLLAMA_FLASH_ATTENTION"] == "1"
    assert runtime.injected_env["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert runtime.injected_env["OLLAMA_MAX_LOADED_MODELS"] == "1"


@then("o status deve retornar 4 presets otimizados e o serviço rodando")
def assert_status_presets(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    resp = client.get("/api/v1/local-llm/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["running"] is True
    assert body["vram_total_mb"] == 4096
    assert len(body["presets"]) == 4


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


@when("disparo o download de qwen3:4b e encerro o motor via POST /api/v1/local-llm/stop")
def pull_and_stop(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    pull_resp = client.post("/api/v1/local-llm/models/pull", json={"model_name": "qwen3:4b"})
    assert pull_resp.status_code == 200
    stop_resp = client.post("/api/v1/local-llm/stop")
    assert stop_resp.status_code == 200


@then("o progresso do download deve estar disponível e o serviço deve parar liberando a VRAM")
def assert_pull_and_stopped(ctx: dict[str, Any]) -> None:
    client: TestClient = ctx["client"]
    prog_resp = client.get("/api/v1/local-llm/models/pull/qwen3:4b")
    assert prog_resp.status_code == 200
    assert prog_resp.json()["percent"] == 100

    status_resp = client.get("/api/v1/local-llm/status").json()
    assert status_resp["running"] is False
    assert status_resp["vram_used_mb"] == 0
