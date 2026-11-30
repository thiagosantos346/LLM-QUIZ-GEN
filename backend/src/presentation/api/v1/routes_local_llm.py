# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI routes for local Ollama runtime management & per-role LLM routing."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.domain import HardwarePreset, LocalRuntimeStatus, ModelPullProgress, PipelineRole
from src.presentation.dependencies import ServiceContainer, get_container

router = APIRouter(prefix="/api/v1/local-llm", tags=["local-llm"])


class LoadedModelOut(BaseModel):
    name: str
    size_vram_mb: int
    size_total_mb: int


class HardwarePresetOut(BaseModel):
    model_name: str
    label: str
    role: str
    vram_estimate_mb: int
    size_gb: float
    speed_hint: str
    description: str

    @classmethod
    def from_domain(cls, p: HardwarePreset) -> HardwarePresetOut:
        return cls(
            model_name=p.model_name,
            label=p.label,
            role=p.role.value,
            vram_estimate_mb=p.vram_estimate_mb,
            size_gb=p.size_gb,
            speed_hint=p.speed_hint,
            description=p.description,
        )


class LocalRuntimeStatusOut(BaseModel):
    installed: bool
    running: bool
    endpoint: str
    gpu_detected: str
    vram_total_mb: int
    vram_used_mb: int
    loaded_models: list[LoadedModelOut]
    available_models: list[str]
    presets: list[HardwarePresetOut]

    @classmethod
    def from_domain(
        cls, s: LocalRuntimeStatus, presets: list[HardwarePreset]
    ) -> LocalRuntimeStatusOut:
        return cls(
            installed=s.installed,
            running=s.running,
            endpoint=s.endpoint,
            gpu_detected=s.gpu_detected,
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
            available_models=list(s.available_models),
            presets=[HardwarePresetOut.from_domain(p) for p in presets],
        )


class PullModelRequest(BaseModel):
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


@router.post("/start", response_model=LocalRuntimeStatusOut)
def start_local_llm(
    container: ServiceContainer = Depends(get_container),
) -> LocalRuntimeStatusOut:
    status = container.start_local_llm.execute()
    _, presets = container.inspect_local_llm.execute()
    return LocalRuntimeStatusOut.from_domain(status, presets)


@router.post("/stop", response_model=LocalRuntimeStatusOut)
def stop_local_llm(
    container: ServiceContainer = Depends(get_container),
) -> LocalRuntimeStatusOut:
    status = container.stop_local_llm.execute()
    _, presets = container.inspect_local_llm.execute()
    return LocalRuntimeStatusOut.from_domain(status, presets)


@router.post("/models/pull", response_model=ModelPullProgressOut)
def pull_local_model(
    payload: PullModelRequest,
    container: ServiceContainer = Depends(get_container),
) -> ModelPullProgressOut:
    progress = container.provision_local_model.execute(payload.model_name)
    return ModelPullProgressOut.from_domain(progress)


@router.get("/models/pull/{model_name:path}", response_model=ModelPullProgressOut)
def get_pull_progress(
    model_name: str,
    container: ServiceContainer = Depends(get_container),
) -> ModelPullProgressOut:
    progress = container.provision_local_model.get_progress(model_name)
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
