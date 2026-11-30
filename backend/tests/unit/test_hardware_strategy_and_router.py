# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for GTX 1650 optimization strategies, role routing, and Ollama adapter."""

from __future__ import annotations

from pathlib import Path

from src.application.services.hardware_optimization_strategy import (
    CpuOnlyFallbackStrategy,
    Nvidia4GbVramStrategy,
)
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import (
    HardwarePreset,
    HardwareProfile,
    ILocalLlmRuntimePort,
    LoadedModelInfo,
    LocalRuntimeStatus,
    ModelPullProgress,
    PipelineRole,
)
from src.infrastructure.llm.ollama_runtime_adapter import GTX_1650_PRESETS
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteRoleRoutingRepository,
)


class _FakeLocalRuntime(ILocalLlmRuntimePort):
    def __init__(self, *, running: bool = False) -> None:
        self.running = running
        self.last_env: dict[str, str] = {}

    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            installed=True,
            running=self.running,
            endpoint="http://127.0.0.1:11434",
            gpu_detected="NVIDIA GeForce GTX 1650",
            vram_total_mb=4096,
            vram_used_mb=320 if self.running else 0,
            loaded_models=(
                (LoadedModelInfo(name="nomic-embed-text", size_vram_mb=320, size_total_mb=320),)
                if self.running
                else ()
            ),
            available_models=("nomic-embed-text",),
        )

    def start_service(self, env_overrides: dict[str, str]) -> LocalRuntimeStatus:
        self.last_env = dict(env_overrides)
        self.running = True
        return self.get_status()

    def stop_service(self) -> LocalRuntimeStatus:
        self.running = False
        return self.get_status()

    def pull_model(self, model_name: str) -> ModelPullProgress:
        return ModelPullProgress(
            model_name=model_name,
            status="completed",
            completed_bytes=100,
            total_bytes=100,
            percent=100,
        )

    def get_pull_progress(self, model_name: str) -> ModelPullProgress:
        return self.pull_model(model_name)

    def list_installed_models(self) -> list[str]:
        return ["nomic-embed-text"]

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)


def test_nvidia_4gb_strategy_env_and_gpu_layers() -> None:
    profile = HardwareProfile()
    strategy = Nvidia4GbVramStrategy()

    env = strategy.build_env(profile)
    assert env["OLLAMA_FLASH_ATTENTION"] == "1"
    assert env["OLLAMA_KV_CACHE_TYPE"] == "q8_0"
    assert env["OLLAMA_MAX_LOADED_MODELS"] == "1"
    assert env["OLLAMA_NUM_PARALLEL"] == "1"
    assert env["OLLAMA_HOST"] == "127.0.0.1:11434"

    small_opts = strategy.build_inference_options(2.5, profile)
    assert small_opts["num_gpu"] == -1
    assert small_opts["num_ctx"] == 4096
    assert small_opts["num_thread"] == 4

    large_opts = strategy.build_inference_options(4.7, profile)
    assert large_opts["num_gpu"] == 22

    cpu_opts = CpuOnlyFallbackStrategy().build_inference_options(2.5, profile)
    assert cpu_opts["num_gpu"] == 0


def test_role_based_router_defaults_embeddings_to_local_without_overwriting_generation(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "router.db"
    profiles = SqliteProviderRepository(db_path)
    routing = SqliteRoleRoutingRepository(db_path)
    runtime = _FakeLocalRuntime(running=True)
    router = RoleBasedLlmRouter(profiles=profiles, routing=routing, runtime=runtime)

    bindings = router.get_bindings()
    assert bindings[PipelineRole.EMBEDDINGS] == "prof-ollama"
    assert bindings[PipelineRole.GENERATION] == "prof-openrouter"

    router.set_binding(PipelineRole.GENERATION, "prof-groq")
    updated = router.get_bindings()
    assert updated[PipelineRole.EMBEDDINGS] == "prof-ollama"
    assert updated[PipelineRole.GENERATION] == "prof-groq"
