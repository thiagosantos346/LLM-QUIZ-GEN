# SPDX-License-Identifier: AGPL-3.0-only
"""Infrastructure adapter for managing local Ollama daemon and GTX 1650 VRAM telemetry."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from src.domain import (
    HardwarePreset,
    ILocalLlmRuntimePort,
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
    """Controls local Ollama daemon via HTTP + subprocess + nvidia-smi."""

    def __init__(
        self,
        *,
        endpoint: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 2.0,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._timeout = timeout_seconds
        self._proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._pulls: dict[str, ModelPullProgress] = {}

    def _find_ollama_binary(self) -> str | None:
        found = shutil.which("ollama")
        if found:
            return found
        local_app_data = os.getenv("LOCALAPPDATA", "")
        if local_app_data:
            candidate = Path(local_app_data) / "Programs" / "Ollama" / "ollama.exe"
            if candidate.exists():
                return str(candidate)
        return None

    def _probe_gpu(self) -> tuple[str, int, int]:
        try:
            res = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.used",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                line = res.stdout.strip().splitlines()[0]
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 3:
                    return parts[0], int(float(parts[1])), int(float(parts[2]))
        except Exception:
            pass
        return "NVIDIA GeForce GTX 1650 (Fallback)", 4096, 0

    def _query_http(self) -> tuple[bool, tuple[str, ...], tuple[LoadedModelInfo, ...]]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                tags_resp = client.get(f"{self._endpoint}/api/tags")
                if tags_resp.status_code != 200:
                    return False, (), ()
                tags_data = tags_resp.json()
                available = tuple(
                    str(m.get("name", ""))
                    for m in tags_data.get("models", [])
                    if m.get("name")
                )
                loaded: list[LoadedModelInfo] = []
                ps_resp = client.get(f"{self._endpoint}/api/ps")
                if ps_resp.status_code == 200:
                    ps_data = ps_resp.json()
                    for m in ps_data.get("models", []):
                        vram_mb = int(int(m.get("size_vram", 0)) / (1024 * 1024))
                        total_mb = int(int(m.get("size", 0)) / (1024 * 1024))
                        loaded.append(
                            LoadedModelInfo(
                                name=str(m.get("name", "")),
                                size_vram_mb=vram_mb,
                                size_total_mb=total_mb,
                            )
                        )
                return True, available, tuple(loaded)
        except Exception:
            return False, (), ()

    def get_status(self) -> LocalRuntimeStatus:
        installed = self._find_ollama_binary() is not None
        running, available, loaded = self._query_http()
        gpu_name, vram_total, vram_used = self._probe_gpu()
        if vram_used == 0 and loaded:
            vram_used = sum(m.size_vram_mb for m in loaded)
        return LocalRuntimeStatus(
            installed=installed,
            running=running,
            endpoint=self._endpoint,
            gpu_detected=gpu_name,
            vram_total_mb=vram_total,
            vram_used_mb=vram_used,
            loaded_models=loaded,
            available_models=available,
        )

    def start_service(self, env_overrides: dict[str, str]) -> LocalRuntimeStatus:
        status = self.get_status()
        if status.running:
            return status
        binary = self._find_ollama_binary()
        if not binary:
            return status

        env = {**os.environ, **env_overrides}
        kwargs: dict[str, Any] = {
            "env": env,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        with self._lock:
            self._proc = subprocess.Popen([binary, "serve"], **kwargs)

        for _ in range(10):
            time.sleep(0.3)
            running, _, _ = self._query_http()
            if running:
                break
        return self.get_status()

    def stop_service(self) -> LocalRuntimeStatus:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None

        if os.name == "nt":
            with contextlib.suppress(Exception):
                subprocess.run(
                    ["taskkill", "/IM", "ollama.exe", "/F"],
                    capture_output=True,
                    timeout=3.0,
                    check=False,
                )
        return self.get_status()

    def list_installed_models(self) -> list[str]:
        return list(self.get_status().available_models)

    def get_hardware_presets(self) -> list[HardwarePreset]:
        return list(GTX_1650_PRESETS)

    def pull_model(self, model_name: str) -> ModelPullProgress:
        initial = ModelPullProgress(
            model_name=model_name,
            status="starting",
            completed_bytes=0,
            total_bytes=0,
            percent=0,
        )
        with self._lock:
            self._pulls[model_name] = initial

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
                            self._pulls[model_name] = ModelPullProgress(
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
                            self._pulls[model_name] = ModelPullProgress(
                                model_name=model_name,
                                status=st,
                                completed_bytes=completed,
                                total_bytes=total,
                                percent=pct,
                            )
                with self._lock:
                    self._pulls[model_name] = ModelPullProgress(
                        model_name=model_name,
                        status="completed",
                        completed_bytes=1,
                        total_bytes=1,
                        percent=100,
                    )
            except Exception as exc:
                with self._lock:
                    self._pulls[model_name] = ModelPullProgress(
                        model_name=model_name,
                        status="failed",
                        completed_bytes=0,
                        total_bytes=0,
                        percent=0,
                        error=str(exc),
                    )

        threading.Thread(target=_worker, daemon=True).start()
        return initial

    def get_pull_progress(self, model_name: str) -> ModelPullProgress:
        with self._lock:
            existing = self._pulls.get(model_name)
        if existing is not None:
            return existing
        if model_name in self.get_status().available_models:
            return ModelPullProgress(
                model_name=model_name,
                status="completed",
                completed_bytes=1,
                total_bytes=1,
                percent=100,
            )
        return ModelPullProgress(
            model_name=model_name,
            status="idle",
            completed_bytes=0,
            total_bytes=0,
            percent=0,
        )
