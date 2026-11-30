# SPDX-License-Identifier: AGPL-3.0-only
"""Use cases for inspecting, starting, stopping, and provisioning local Ollama runtime."""

from __future__ import annotations

from src.application.services.hardware_optimization_strategy import (
    CpuOnlyFallbackStrategy,
    IHardwareOptimizationStrategy,
    Nvidia4GbVramStrategy,
)
from src.domain import (
    HardwarePreset,
    HardwareProfile,
    ILocalLlmRuntimePort,
    LocalRuntimeStatus,
    ModelPullProgress,
)


class InspectLocalRuntimeUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self) -> tuple[LocalRuntimeStatus, list[HardwarePreset]]:
        return self._runtime.get_status(), self._runtime.get_hardware_presets()


class StartLocalRuntimeUseCase:
    def __init__(
        self,
        runtime: ILocalLlmRuntimePort,
        strategy: IHardwareOptimizationStrategy | None = None,
        profile: HardwareProfile | None = None,
    ) -> None:
        self._runtime = runtime
        self._strategy = strategy
        self._profile = profile or HardwareProfile()

    def execute(self) -> LocalRuntimeStatus:
        status = self._runtime.get_status()
        strategy = self._strategy
        if strategy is None:
            has_gpu = bool(status.gpu_detected and "cpu" not in status.gpu_detected.lower())
            strategy = Nvidia4GbVramStrategy() if has_gpu else CpuOnlyFallbackStrategy()
        env_overrides = strategy.build_env(self._profile)
        return self._runtime.start_service(env_overrides)


class StopLocalRuntimeUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self) -> LocalRuntimeStatus:
        return self._runtime.stop_service()


class ProvisionRecommendedModelUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self, model_name: str) -> ModelPullProgress:
        return self._runtime.pull_model(model_name)

    def get_progress(self, model_name: str) -> ModelPullProgress:
        return self._runtime.get_pull_progress(model_name)
