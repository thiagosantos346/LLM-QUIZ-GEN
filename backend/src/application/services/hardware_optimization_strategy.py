# SPDX-License-Identifier: AGPL-3.0-only
"""Strategy Pattern for local LLM hardware optimization (GTX 1650 4GB VRAM vs CPU)."""

from __future__ import annotations

from abc import ABC, abstractmethod

from src.domain import HardwareProfile


class IHardwareOptimizationStrategy(ABC):
    """Generates Ollama environment variables and inference options for target hardware."""

    @abstractmethod
    def build_env(self, profile: HardwareProfile) -> dict[str, str]: ...

    @abstractmethod
    def build_inference_options(
        self, model_size_gb: float, profile: HardwareProfile
    ) -> dict[str, int | str | bool]: ...


class Nvidia4GbVramStrategy(IHardwareOptimizationStrategy):
    """Optimized for GTX 1650 (4 GB VRAM) + Intel i5-11300H (4 physical cores) + 16 GB RAM."""

    def build_env(self, profile: HardwareProfile) -> dict[str, str]:
        return {
            "OLLAMA_FLASH_ATTENTION": "1" if profile.flash_attention else "0",
            "OLLAMA_KV_CACHE_TYPE": profile.kv_cache_type,
            "OLLAMA_MAX_LOADED_MODELS": str(profile.max_loaded_models),
            "OLLAMA_NUM_PARALLEL": str(profile.num_parallel),
            "OLLAMA_HOST": "127.0.0.1:11434",
        }

    def build_inference_options(
        self, model_size_gb: float, profile: HardwareProfile
    ) -> dict[str, int | str | bool]:
        # Models <= 3.5 GB fit completely in 4 GB VRAM alongside q8_0 KV cache;
        # 7B (~4.5+ GB) models offload 22 layers to GPU and spill remainder to 16 GB DDR4 RAM.
        num_gpu = -1 if model_size_gb <= 3.5 else 22
        return {
            "num_ctx": profile.recommended_ctx,
            "num_thread": profile.physical_cores,
            "num_gpu": num_gpu,
        }


class CpuOnlyFallbackStrategy(IHardwareOptimizationStrategy):
    """Safe fallback when CUDA/NVIDIA GPU is unavailable."""

    def build_env(self, profile: HardwareProfile) -> dict[str, str]:
        return {
            "OLLAMA_MAX_LOADED_MODELS": str(profile.max_loaded_models),
            "OLLAMA_NUM_PARALLEL": str(profile.num_parallel),
            "OLLAMA_HOST": "127.0.0.1:11434",
        }

    def build_inference_options(
        self, model_size_gb: float, profile: HardwareProfile
    ) -> dict[str, int | str | bool]:
        _ = model_size_gb
        return {
            "num_ctx": profile.recommended_ctx,
            "num_thread": profile.physical_cores,
            "num_gpu": 0,
        }
