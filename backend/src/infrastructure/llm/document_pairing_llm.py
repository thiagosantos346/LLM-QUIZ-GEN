# SPDX-License-Identifier: AGPL-3.0-only
"""OpenAI-compatible LLM adapter for exam <-> answer-key header matching."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

import httpx

from src.domain import (
    IDocumentPairingLlmPort,
    LlmPairSuggestion,
    LlmProfile,
    StoredPdfDocument,
)

_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}")


class OpenAiCompatibleDocumentPairingLlm(IDocumentPairingLlmPort):
    """Queries the configured LLM to match orphan exam and answer-key headers."""

    def __init__(
        self,
        profile_resolver: Callable[[], LlmProfile | None],
        *,
        timeout_seconds: float = 8.0,
    ) -> None:
        self._resolve_profile = profile_resolver
        self._timeout = timeout_seconds

    def suggest_pairs(
        self,
        exams: list[StoredPdfDocument],
        answer_keys: list[StoredPdfDocument],
    ) -> list[LlmPairSuggestion]:
        if not exams or not answer_keys:
            return []
        profile = self._resolve_profile()
        if profile is None:
            return []

        exam_payload = [
            {
                "id": e.id,
                "filename": e.filename,
                "header": e.extracted_header_summary[:600],
            }
            for e in exams
        ]
        key_payload = [
            {
                "id": k.id,
                "filename": k.filename,
                "header": k.extracted_header_summary[:600],
            }
            for k in answer_keys
        ]
        prompt = (
            "Você é um classificador de provas e gabaritos de concursos públicos.\n"
            "Cruze as provas com seus respectivos gabaritos observando banca, órgão, ano, cargo "
            "e tipo de caderno (ex.: Tipo 001, H08, Caderno A).\n"
            'Retorne APENAS um JSON válido no formato: {"pairs": [{"exam_doc_id": "...", '
            '"answer_key_doc_id": "...", "confidence": 0.92, "reason": "..."}]}.\n'
            f"PROVAS: {json.dumps(exam_payload, ensure_ascii=False)}\n"
            f"GABARITOS: {json.dumps(key_payload, ensure_ascii=False)}"
        )

        headers = {"Content-Type": "application/json"}
        if profile.api_key:
            headers["Authorization"] = f"Bearer {profile.api_key}"

        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{profile.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": profile.model_id,
                        "temperature": 0.0,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
            if resp.status_code != 200:
                return []
            content = str(resp.json()["choices"][0]["message"]["content"])
            match = _JSON_BLOCK_RE.search(content)
            if not match:
                return []
            parsed = json.loads(match.group(0))
            valid_exams = {e.id for e in exams}
            valid_keys = {k.id for k in answer_keys}
            suggestions: list[LlmPairSuggestion] = []
            for item in parsed.get("pairs", []):
                ex_id = str(item.get("exam_doc_id", ""))
                ak_id = str(item.get("answer_key_doc_id", ""))
                if ex_id not in valid_exams or ak_id not in valid_keys:
                    continue
                conf = float(item.get("confidence", 0.0) or 0.0)
                reason = str(item.get("reason", "Pareamento sugerido via LLM")).strip()
                suggestions.append(
                    LlmPairSuggestion(
                        exam_doc_id=ex_id,
                        answer_key_doc_id=ak_id,
                        confidence_score=max(0.0, min(1.0, conf)),
                        match_reason=reason or "Pareamento sugerido via LLM",
                    )
                )
            return suggestions
        except Exception:
            return []
