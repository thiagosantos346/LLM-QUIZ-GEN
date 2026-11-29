# SPDX-License-Identifier: AGPL-3.0-only
"""LLM provider profiles endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException

from src.domain import LlmProfile
from src.presentation.dependencies import ServiceContainer, get_container
from src.presentation.schemas import LlmProfileIn, LlmProfileOut

router = APIRouter(prefix="/api/v1/providers", tags=["providers"])


@router.get("", response_model=list[LlmProfileOut])
def list_providers(
    container: ServiceContainer = Depends(get_container),
) -> list[LlmProfileOut]:
    return [LlmProfileOut.from_domain(p) for p in container.providers.list_all()]


@router.post("", response_model=LlmProfileOut, status_code=201)
def save_provider(
    payload: LlmProfileIn,
    container: ServiceContainer = Depends(get_container),
) -> LlmProfileOut:
    try:
        profile = LlmProfile(
            id=payload.id or f"prof-{uuid.uuid4().hex[:8]}",
            name=payload.name,
            kind=payload.kind,
            base_url=payload.base_url,
            api_key=payload.api_key,
            model_id=payload.model_id,
            role=payload.role,
            is_active=payload.is_active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    saved = container.providers.save(profile)
    return LlmProfileOut.from_domain(saved)


@router.post("/{profile_id}/activate", response_model=dict[str, str])
def activate_provider(
    profile_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, str]:
    container.providers.set_active(profile_id)
    return {"active_id": profile_id}


@router.delete("/{profile_id}", status_code=204)
def delete_provider(
    profile_id: str,
    container: ServiceContainer = Depends(get_container),
) -> None:
    container.providers.delete(profile_id)
