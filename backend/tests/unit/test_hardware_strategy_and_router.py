# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for GTX 1650 optimization strategies, role routing, and pure HTTP local runtime."""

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
    InstalledModelInfo,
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


class _FakeHttpLocalRuntime(ILocalLlmRuntimePort):
    def __init__(self, *, online: bool = True) -> None:
        self.online = online

    def get_status(self) -> LocalRuntimeStatus:
        return LocalRuntimeStatus(
            online=self.online,
            endpoint="http://127.0.0.1:11434",
            vram_total_mb=4096,
            vram_used_mb=320 if self.online else 0,
            loaded_models=(
                (LoadedModelInfo(name="nomic-embed-text", size_vram_mb=320, size_total_mb=320),)
                if self.online
                else ()
            ),
            installed_models=(
                (
                    InstalledModelInfo(
                        name="nomic-embed-text:latest",
                        size_mb=274,
                        modified_at="2026-11-30T10:00:00Z",
                    ),
                )
                if self.online
                else ()
            ),
        )

    def update_model(self, model_name: str) -> ModelPullProgress:
        return ModelPullProgress(
            model_name=model_name,
            status="completed",
            completed_bytes=100,
            total_bytes=100,
            percent=100,
        )

    def get_update_progress(self, model_name: str) -> ModelPullProgress:
        return self.update_model(model_name)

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
    runtime = _FakeHttpLocalRuntime(online=True)
    router = RoleBasedLlmRouter(profiles=profiles, routing=routing, runtime=runtime)

    bindings = router.get_bindings()
    assert bindings[PipelineRole.EMBEDDINGS] == "prof-ollama"
    assert bindings[PipelineRole.GENERATION] == "prof-openrouter"

    router.set_binding(PipelineRole.GENERATION, "prof-groq")
    updated = router.get_bindings()
    assert updated[PipelineRole.EMBEDDINGS] == "prof-ollama"
    assert updated[PipelineRole.GENERATION] == "prof-groq"


def test_backend_src_has_no_process_management_in_local_llm() -> None:
    root = Path(__file__).resolve().parents[2] / "src"
    for rel in (
        "infrastructure/llm/ollama_runtime_adapter.py",
        "application/use_cases/local_runtime_use_cases.py",
        "presentation/api/v1/routes_local_llm.py",
    ):
        text = (root / rel).read_text(encoding="utf-8")
        assert "import subprocess" not in text
        assert "subprocess." not in text
        assert "Popen" not in text
        assert "taskkill" not in text
