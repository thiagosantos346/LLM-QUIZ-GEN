# SPDX-License-Identifier: AGPL-3.0-only
"""Pure HTTP adapter for Ollama local server (ZERO subprocess/process management or pull)."""

from __future__ import annotations

import os

import httpx

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    InstalledModelInfo,
    LoadedModelInfo,
    LocalRuntimeStatus,
    PipelineRole,
)

GTX_1650_PRESETS: tuple[HardwarePreset, ...] = (
    HardwarePreset(
        model_name="gemma4:e2b",
        label="Gemma 4 E2B • Q4_K_M (PT-BR)",
        role=PipelineRole.BLIND_SOLVER,
        vram_estimate_mb=3200,
        size_gb=3.2,
        speed_hint="Rápido (~40 tok/s na GTX 1650)",
        description=(
            "Suporte nativo a português brasileiro (~3.2 GB Q4_K_M) para classificação "
            "de editais, Blind Solver e geração local fiel às bancas."
        ),
    ),
    HardwarePreset(
        model_name="nomic-embed-text",
        label="Nomic Embed Text • RAG Local",
        role=PipelineRole.EMBEDDINGS,
        vram_estimate_mb=275,
        size_gb=0.27,
        speed_hint="Ultra rápido (~15 ms/chunk)",
        description="Embeddings vetoriais locais com custo zero e ~275 MB de VRAM.",
    ),
)


class OllamaRuntimeAdapter(ILocalLlmRuntimePort):
    """Pure passive HTTP client communicating with external Ollama server via httpx."""

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        timeout_seconds: float = 2.0,
    ) -> None:
        raw_url = endpoint or os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"
        self._endpoint = raw_url.rstrip("/")
        self._timeout = timeout_seconds

    def _query_http(
        self,
    ) -> tuple[bool, tuple[InstalledModelInfo, ...], tuple[LoadedModelInfo, ...]]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                tags_resp = client.get(f"{self._endpoint}/api/tags")
                if tags_resp.status_code != 200:
                    return False, (), ()
                tags_data = tags_resp.json()
                installed: list[InstalledModelInfo] = []
                for m in tags_data.get("models", []):
                    name = str(m.get("name", ""))
                    if not name:
                        continue
                    size_mb = int(int(m.get("size", 0) or 0) / (1024 * 1024))
                    modified_at = str(m.get("modified_at", ""))
                    installed.append(
                        InstalledModelInfo(name=name, size_mb=size_mb, modified_at=modified_at)
                    )

                loaded: list[LoadedModelInfo] = []
                ps_resp = client.get(f"{self._endpoint}/api/ps")
                if ps_resp.status_code == 200:
                    ps_data = ps_resp.json()
                    for m in ps_data.get("models", []):
                        vram_mb = int(int(m.get("size_vram", 0) or 0) / (1024 * 1024))
                        total_mb = int(int(m.get("size", 0) or 0) / (1024 * 1024))
                        loaded.append(
                            LoadedModelInfo(
                                name=str(m.get("name", "")),
                                size_vram_mb=vram_mb,
                                size_total_mb=total_mb,
                            )
                        )
                return True, tuple(installed), tuple(loaded)
        except Exception:
            return False, (), ()

    def get_status(self) -> LocalRuntimeStatus:
        online, installed, loaded = self._query_http()
        vram_used = sum(m.size_vram_mb for m in loaded)
        return LocalRuntimeStatus(
            online=online,
            endpoint=self._endpoint,
            vram_total_mb=4096,
            vram_used_mb=vram_used,
            loaded_models=loaded,
            installed_models=installed,
        )

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)
