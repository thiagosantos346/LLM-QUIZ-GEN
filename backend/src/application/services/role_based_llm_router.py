# SPDX-License-Identifier: AGPL-3.0-only
"""Facade/Router for per-role LLM profile selection without cross-role conflicts."""

from __future__ import annotations

from src.domain import (
    ILlmProfileRepository,
    ILocalLlmRuntimePort,
    IRoleRoutingRepository,
    LlmProfile,
    PipelineRole,
)


class RoleBasedLlmRouter:
    """Resolves independent LLM profiles per PipelineRole without cross-role conflicts."""

    def __init__(
        self,
        *,
        profiles: ILlmProfileRepository,
        routing: IRoleRoutingRepository,
        runtime: ILocalLlmRuntimePort | None = None,
    ) -> None:
        self._profiles = profiles
        self._routing = routing
        self._runtime = runtime

    def get_bindings(self) -> dict[PipelineRole, str]:
        saved = self._routing.get_role_bindings()
        all_profiles = self._profiles.list_all()
        active = self._profiles.get_active()
        fallback_id = active.id if active else (all_profiles[0].id if all_profiles else "")

        resolved: dict[PipelineRole, str] = {}
        for role in PipelineRole:
            if role in saved:
                resolved[role] = saved[role]
            elif role == PipelineRole.EMBEDDINGS and self._is_local_ollama_ready():
                local_profile = next((p for p in all_profiles if p.kind == "ollama"), None)
                resolved[role] = local_profile.id if local_profile else fallback_id
            elif fallback_id:
                resolved[role] = fallback_id
        return resolved

    def set_binding(self, role: PipelineRole, profile_id: str) -> dict[PipelineRole, str]:
        self._routing.set_role_binding(role, profile_id)
        return self.get_bindings()

    def resolve_profile(self, role: PipelineRole) -> LlmProfile | None:
        bindings = self.get_bindings()
        target_id = bindings.get(role)
        all_profiles = self._profiles.list_all()
        if target_id:
            for p in all_profiles:
                if p.id == target_id:
                    return p
        return self._profiles.get_active()

    def _is_local_ollama_ready(self) -> bool:
        if self._runtime is None:
            return False
        try:
            return self._runtime.get_status().running
        except Exception:
            return False
