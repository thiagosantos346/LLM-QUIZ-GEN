# SPDX-License-Identifier: AGPL-3.0-only
"""Unified structured JSON LLM gateway for Ollama (/api/chat) and OpenAI-compatible endpoints."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from src.domain import ILlmJsonGatewayPort, LlmProfile
from src.infrastructure.llm.openai_structured_generator import _strip_json_fences
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory


class LlmJsonGateway(ILlmJsonGatewayPort):
    """Single-responsibility gateway for deterministic JSON chat completions across LLM backends."""

    def __init__(
        self,
        *,
        client_factory: OpenAiCompatibleClientFactory | None = None,
    ) -> None:
        self._factory = client_factory or OpenAiCompatibleClientFactory()

    def complete_json(
        self,
        *,
        profile: LlmProfile,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1200,
        timeout_seconds: float = 90.0,
    ) -> dict[str, Any] | list[Any] | None:
        raw_content = self._call_raw(
            profile=profile,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        parsed = self._parse_json(raw_content)
        if parsed is not None:
            return parsed

        # Single deterministic retry reminding the model to emit strict JSON only
        retry_content = self._call_raw(
            profile=profile,
            system_prompt=system_prompt,
            user_prompt=(
                f"{user_prompt}\n\nATENÇÃO: Responda EXCLUSIVAMENTE um objeto JSON válido, "
                "sem texto adicional ou blocos markdown."
            ),
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
        )
        return self._parse_json(retry_content)

    def _call_raw(
        self,
        *,
        profile: LlmProfile,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        timeout_seconds: float,
    ) -> str:
        if profile.kind == "ollama":
            ollama_base = re.sub(r"/v1/?$", "", profile.base_url.rstrip("/"))
            resp = httpx.post(
                f"{ollama_base}/api/chat",
                json={
                    "model": profile.model_id,
                    "think": False,
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0, "num_predict": max_tokens},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                timeout=timeout_seconds,
            )
            resp.raise_for_status()
            return str(resp.json().get("message", {}).get("content", "") or "")

        client = self._factory.create(profile)
        completion = client.chat.completions.create(
            model=profile.model_id,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.0,
            max_tokens=max_tokens,
        )
        return str(completion.choices[0].message.content or "")

    @staticmethod
    def _parse_json(raw_content: str) -> dict[str, Any] | list[Any] | None:
        cleaned = _strip_json_fences(raw_content)
        if not cleaned:
            return None
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            return None
        if isinstance(data, (dict, list)):
            return data
        return None
