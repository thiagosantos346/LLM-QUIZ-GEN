# SPDX-License-Identifier: AGPL-3.0-only
"""OpenAI-compatible client factory and optional multimodal vision enricher."""

from __future__ import annotations

import base64
from pathlib import Path

from openai import OpenAI

from src.domain import IVisionEnricherPort, LlmProfile


class OpenAiCompatibleClientFactory:
    """Factory Pattern: instantiates an OpenAI SDK client for any OpenAI-compatible endpoint."""

    def create(self, profile: LlmProfile) -> OpenAI:
        api_key = profile.api_key.strip() or ("ollama" if profile.kind == "ollama" else "no-key")
        return OpenAI(base_url=profile.base_url.rstrip("/"), api_key=api_key)


class OpenAiCompatibleVisionEnricher(IVisionEnricherPort):
    """Generates technical alt-text/visual descriptions for cropped question figures."""

    def __init__(self, factory: OpenAiCompatibleClientFactory | None = None) -> None:
        self._factory = factory or OpenAiCompatibleClientFactory()

    def describe_image(self, image_path: Path, profile: LlmProfile) -> str:
        raw_bytes = image_path.read_bytes()
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        client = self._factory.create(profile)
        completion = client.chat.completions.create(
            model=profile.model_id,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Descreva de forma técnica e objetiva esta figura, gráfico ou "
                                "diagrama de questão de concurso, sem tentar resolver a questão."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ],
            max_tokens=220,
        )
        content = completion.choices[0].message.content
        return str(content).strip() if content else ""
