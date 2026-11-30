# SPDX-License-Identifier: AGPL-3.0-only
"""Domain entities & value objects for passive local LLM inspection & hardware presets."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PipelineRole(StrEnum):
    EMBEDDINGS = "embeddings"
    GENERATION = "generation"
    BLIND_SOLVER = "blind_solver"
    VISION_ENRICHER = "vision_enricher"


@dataclass(frozen=True)
class HardwareProfile:
    """Safe resource limits for Intel i5-11300H + 16GB RAM + GTX 1650 4GB VRAM."""

    vram_mb: int = 4096
    ram_mb: int = 16384
    physical_cores: int = 4
    recommended_ctx: int = 4096
    kv_cache_type: str = "q8_0"
    flash_attention: bool = True
    max_loaded_models: int = 1
    num_parallel: int = 1


@dataclass(frozen=True)
class LoadedModelInfo:
    name: str
    size_vram_mb: int
    size_total_mb: int


@dataclass(frozen=True)
class InstalledModelInfo:
    name: str
    size_mb: int
    modified_at: str


@dataclass(frozen=True)
class HardwarePreset:
    model_name: str
    label: str
    role: PipelineRole
    vram_estimate_mb: int
    size_gb: float
    speed_hint: str
    description: str


@dataclass(frozen=True)
class LocalRuntimeStatus:
    online: bool
    endpoint: str
    vram_total_mb: int
    vram_used_mb: int
    loaded_models: tuple[LoadedModelInfo, ...]
    installed_models: tuple[InstalledModelInfo, ...]


@dataclass(frozen=True)
class ModelPullProgress:
    model_name: str
    status: str
    completed_bytes: int
    total_bytes: int
    percent: int
    error: str | None = None
