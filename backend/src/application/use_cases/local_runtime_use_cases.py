# SPDX-License-Identifier: AGPL-3.0-only
"""Pure HTTP use cases for inspecting local Ollama models."""

from __future__ import annotations

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    LocalRuntimeStatus,
)


class InspectLocalRuntimeUseCase:
    def __init__(self, runtime: ILocalLlmRuntimePort) -> None:
        self._runtime = runtime

    def execute(self) -> tuple[LocalRuntimeStatus, list[HardwarePreset]]:
        return self._runtime.get_status(), self._runtime.get_hardware_presets()
