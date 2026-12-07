# SPDX-License-Identifier: AGPL-3.0-only
"""Embedding adapters: OpenAI-compatible (Ollama/OpenRouter) and fast deterministic offline."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import time
import unicodedata

from src.domain import IEmbeddingGatewayPort, LlmProfile
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*")


def _normalize(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return stripped.lower()


class DeterministicHashEmbeddingAdapter(IEmbeddingGatewayPort):
    """Fast local deterministic feature-hashing embedder for offline TDD/BDD."""

    def __init__(self, dimensions: int = 128) -> None:
        self._dims = dimensions

    @property
    def model_name(self) -> str:
        return f"deterministic-hash-{self._dims}d"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dims
        tokens = _TOKEN_RE.findall(_normalize(text))
        for tok in tokens:
            if len(tok) < 2:
                continue
            self._add_feature(vec, tok, 1.0)
            if len(tok) >= 5:
                self._add_feature(vec, tok[:5], 0.5)
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    def _add_feature(self, vec: list[float], feature: str, weight: float) -> None:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % self._dims
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign * weight


class OpenAiCompatibleEmbeddingAdapter(IEmbeddingGatewayPort):
    """Embedding adapter calling `/v1/embeddings` on Ollama or any OpenAI-compatible endpoint."""

    def __init__(
        self,
        profile: LlmProfile,
        factory: OpenAiCompatibleClientFactory | None = None,
        timeout_seconds: float = 6.0,
        fallback: IEmbeddingGatewayPort | None = None,
        cooldown_seconds: float = 60.0,
    ) -> None:
        self._profile = profile
        self._factory = factory or OpenAiCompatibleClientFactory()
        self._timeout = timeout_seconds
        self._fallback = fallback or DeterministicHashEmbeddingAdapter()
        self._cooldown = cooldown_seconds
        self._circuit_open_until: float = 0.0

    @property
    def model_name(self) -> str:
        return self._profile.model_id

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if time.monotonic() < self._circuit_open_until:
            return self._fallback.embed_texts(texts)
        try:
            client = self._factory.create(self._profile).with_options(
                timeout=self._timeout,
                max_retries=0,
            )
            out: list[list[float]] = []
            batch_size = 32
            for start in range(0, len(texts), batch_size):
                batch = texts[start : start + batch_size]
                resp = client.embeddings.create(
                    model=self._profile.model_id,
                    input=batch,
                )
                out.extend(list(item.embedding) for item in resp.data)
            return out
        except Exception as exc:
            self._circuit_open_until = time.monotonic() + self._cooldown
            logger.warning(
                "External embedding endpoint (%s) failed or timed out (%s); "
                "using local deterministic embedder for %.0fs.",
                self._profile.base_url,
                exc,
                self._cooldown,
            )
            return self._fallback.embed_texts(texts)
