# SPDX-License-Identifier: AGPL-3.0-only
"""Pure HTTP adapter for Ollama local server (ZERO subprocess/process management)."""

from __future__ import annotations

import json
import os
import threading

import httpx

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
    InstalledModelInfo,
    LoadedModelInfo,
    LocalRuntimeStatus,
    ModelPullProgress,
    PipelineRole,
)

GTX_1650_PRESETS: tuple[HardwarePreset, ...] = (
    HardwarePreset(
        model_name="nomic-embed-text",
        label="Nomic Embed Text (RAG Local)",
        role=PipelineRole.EMBEDDINGS,
        vram_estimate_mb=320,
        size_gb=0.3,
        speed_hint="Ultra rápido (~15 ms/chunk)",
        description="Embeddings vetoriais locais com custo zero e ~320 MB de VRAM.",
    ),
    HardwarePreset(
        model_name="qwen3:4b",
        label="Qwen 3 4B (Blind Solver / Raciocínio)",
        role=PipelineRole.BLIND_SOLVER,
        vram_estimate_mb=2800,
        size_gb=2.5,
        speed_hint="Rápido (~35 tok/s na GTX 1650)",
        description="100% residente nos 4 GB de VRAM com KV Cache q8_0 para auditoria cega.",
    ),
    HardwarePreset(
        model_name="qwen2.5vl:3b",
        label="Qwen 2.5 VL 3B (Visão / Diagramas)",
        role=PipelineRole.VISION_ENRICHER,
        vram_estimate_mb=2600,
        size_gb=2.3,
        speed_hint="Rápido (~30 tok/s)",
        description="Extração e descrição multimodal de gráficos, tabelas e diagramas.",
    ),
    HardwarePreset(
        model_name="qwen2.5:7b",
        label="Qwen 2.5 7B (Híbrido GPU + RAM)",
        role=PipelineRole.GENERATION,
        vram_estimate_mb=3700,
        size_gb=4.7,
        speed_hint="Moderado (22 camadas GPU + 16 GB RAM)",
        description="Maior capacidade para geração usando offloading parcial seguro (sem OOM).",
    ),
)


class OllamaRuntimeAdapter(ILocalLlmRuntimePort):
    """Pure HTTP client communicating with external Ollama server via httpx."""

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        timeout_seconds: float = 2.0,
    ) -> None:
        raw_url = endpoint or os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434"
        self._endpoint = raw_url.rstrip("/")
        self._timeout = timeout_seconds
        self._lock = threading.Lock()
        self._updates: dict[str, ModelPullProgress] = {}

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

    def update_model(self, model_name: str) -> ModelPullProgress:
        initial = ModelPullProgress(
            model_name=model_name,
            status="updating",
            completed_bytes=0,
            total_bytes=0,
            percent=0,
        )
        with self._lock:
            self._updates[model_name] = initial

        def _worker() -> None:
            try:
                with (
                    httpx.Client(timeout=None) as client,
                    client.stream(
                        "POST",
                        f"{self._endpoint}/api/pull",
                        json={"name": model_name, "stream": True},
                    ) as resp,
                ):
                    if resp.status_code != 200:
                        with self._lock:
                            self._updates[model_name] = ModelPullProgress(
                                model_name=model_name,
                                status="failed",
                                completed_bytes=0,
                                total_bytes=0,
                                percent=0,
                                error=f"HTTP {resp.status_code}",
                            )
                        return
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        chunk = json.loads(line)
                        total = int(chunk.get("total", 0) or 0)
                        completed = int(chunk.get("completed", 0) or 0)
                        pct = int((completed / total) * 100) if total > 0 else 0
                        st = str(chunk.get("status", "downloading"))
                        with self._lock:
                            self._updates[model_name] = ModelPullProgress(
                                model_name=model_name,
                                status=st,
                                completed_bytes=completed,
                                total_bytes=total,
                                percent=pct,
                            )
                with self._lock:
                    self._updates[model_name] = ModelPullProgress(
                        model_name=model_name,
                        status="completed",
                        completed_bytes=1,
                        total_bytes=1,
                        percent=100,
                    )
            except Exception as exc:
                with self._lock:
                    self._updates[model_name] = ModelPullProgress(
                        model_name=model_name,
                        status="failed",
                        completed_bytes=0,
                        total_bytes=0,
                        percent=0,
                        error=str(exc),
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return initial

    def get_update_progress(self, model_name: str) -> ModelPullProgress:
        with self._lock:
            existing = self._updates.get(model_name)
        if existing is not None:
            return existing
        return ModelPullProgress(
            model_name=model_name,
            status="idle",
            completed_bytes=0,
            total_bytes=0,
            percent=0,
        )
