# SPDX-License-Identifier: AGPL-3.0-only
"""Pure HTTP use cases for inspecting local Ollama models and triggering updates."""

from __future__ import annotations

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    LocalRuntimeStatus,
    ModelPullProgress,
)


class InspectLocalRuntimeUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self) -> tuple[LocalRuntimeStatus, list[HardwarePreset]]:
        return self._runtime.get_status(), self._runtime.get_hardware_presets()


class UpdateLocalModelUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self, model_name: str) -> ModelPullProgress:
        return self._runtime.update_model(model_name)

    def get_progress(self, model_name: str) -> ModelPullProgress:
        return self._runtime.get_update_progress(model_name)
