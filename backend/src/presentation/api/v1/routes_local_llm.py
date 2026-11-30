# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI routes for passive local Ollama inspection, model updates, and role routing."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.domain import (
    HardwarePreset,
    InstalledModelInfo,
    LocalRuntimeStatus,
    ModelPullProgress,
    PipelineRole,
)
from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(prefix="/api/v1/local-llm", tags=["local-llm"])


class LoadedModelOut(BaseModel):
    name: str
    size_vram_mb: int
    size_total_mb: int


class InstalledModelOut(BaseModel):
    name: str
    size_mb: int
    modified_at: str

    @classmethod
    def from_domain(cls, m: InstalledModelInfo) -> InstalledModelOut:
        return cls(name=m.name, size_mb=m.size_mb, modified_at=m.modified_at)


def _is_preset_installed(preset_name: str, installed_names: set[str]) -> bool:
    if preset_name in installed_names:
        return True
    if ":" not in preset_name and f"{preset_name}:latest" in installed_names:
        return True
    return any(n.split(":")[0] == preset_name and ":" not in preset_name for n in installed_names)


class HardwarePresetOut(BaseModel):
    model_name: str
    label: str
    role: str
    vram_estimate_mb: int
    size_gb: float
    speed_hint: str
    description: str
    is_installed: bool

    @classmethod
    def from_domain(cls, p: HardwarePreset, installed_names: set[str]) -> HardwarePresetOut:
        return cls(
            model_name=p.model_name,
            label=p.label,
            role=p.role.value,
            vram_estimate_mb=p.vram_estimate_mb,
            size_gb=p.size_gb,
            speed_hint=p.speed_hint,
            description=p.description,
            is_installed=_is_preset_installed(p.model_name, installed_names),
        )


class LocalRuntimeStatusOut(BaseModel):
    online: bool
    endpoint: str
    vram_total_mb: int
    vram_used_mb: int
    loaded_models: list[LoadedModelOut]
    installed_models: list[InstalledModelOut]
    presets: list[HardwarePresetOut]

    @classmethod
    def from_domain(
        cls, s: LocalRuntimeStatus, presets: list[HardwarePreset]
    ) -> LocalRuntimeStatusOut:
        installed_names = {m.name for m in s.installed_models}
        return cls(
            online=s.online,
            endpoint=s.endpoint,
            vram_total_mb=s.vram_total_mb,
            vram_used_mb=s.vram_used_mb,
            loaded_models=[
                LoadedModelOut(
                    name=m.name,
                    size_vram_mb=m.size_vram_mb,
                    size_total_mb=m.size_total_mb,
                )
                for m in s.loaded_models
            ],
            installed_models=[InstalledModelOut.from_domain(m) for m in s.installed_models],
            presets=[HardwarePresetOut.from_domain(p, installed_names) for p in presets],
        )


class UpdateModelRequest(BaseModel):
    model_name: str


class ModelPullProgressOut(BaseModel):
    model_name: str
    status: str
    completed_bytes: int
    total_bytes: int
    percent: int
    error: str | None = None

    @classmethod
    def from_domain(cls, p: ModelPullProgress) -> ModelPullProgressOut:
        return cls(
            model_name=p.model_name,
            status=p.status,
            completed_bytes=p.completed_bytes,
            total_bytes=p.total_bytes,
            percent=p.percent,
            error=p.error,
        )


class RoleBindingsOut(BaseModel):
    bindings: dict[str, str]


class UpdateRoleBindingRequest(BaseModel):
    role: PipelineRole
    profile_id: str


@router.get("/status", response_model=LocalRuntimeStatusOut)
def get_local_llm_status(
    container: ServiceContainer = Depends(get_container),
) -> LocalRuntimeStatusOut:
    status, presets = container.inspect_local_llm.execute()
    return LocalRuntimeStatusOut.from_domain(status, presets)


@router.post("/models/update", response_model=ModelPullProgressOut)
def update_local_model(
    payload: UpdateModelRequest,
    container: ServiceContainer = Depends(get_container),
) -> ModelPullProgressOut:
    progress = container.update_local_model.execute(payload.model_name)
    return ModelPullProgressOut.from_domain(progress)


@router.get("/models/update/{model_name:path}", response_model=ModelPullProgressOut)
def get_update_progress(
    model_name: str,
    container: ServiceContainer = Depends(get_container),
) -> ModelPullProgressOut:
    progress = container.update_local_model.get_progress(model_name)
    return ModelPullProgressOut.from_domain(progress)


@router.get("/roles", response_model=RoleBindingsOut)
def get_role_bindings(
    container: ServiceContainer = Depends(get_container),
) -> RoleBindingsOut:
    bindings = container.role_router.get_bindings()
    return RoleBindingsOut(bindings={k.value: v for k, v in bindings.items()})


@router.put("/roles", response_model=RoleBindingsOut)
def set_role_binding(
    payload: UpdateRoleBindingRequest,
    container: ServiceContainer = Depends(get_container),
) -> RoleBindingsOut:
    bindings = container.role_router.set_binding(payload.role, payload.profile_id)
    return RoleBindingsOut(bindings={k.value: v for k, v in bindings.items()})
