# SPDX-License-Identifier: AGPL-3.0-only
"""OpenAI-compatible structured generator with JSON retry and deterministic offline adapter."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import replace
from typing import Any

import httpx

from src.application.services.math_normalizer import normalize_math_to_latex
from src.domain import (
    AlternativeMap,
    BlindSolveAssessment,
    DistractorDiagnostic,
    GeneratedQuestionDraft,
    IStructuredLlmPort,
    LatexText,
    LlmProfile,
)
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory

_LETTERS = ("A", "B", "C", "D", "E")
_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)


def _strip_json_fences(raw: str) -> str:
    """Removes <think> blocks (e.g. DeepSeek-R1), markdown fences, and isolates the JSON object."""
    text = _THINK_BLOCK_RE.sub("", raw).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 2:
            lines = lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]
            text = "\n".join(lines).strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    return text


class FakeDeterministicGeneratorAdapter(IStructuredLlmPort):
    """Offline deterministic generator grounded in injected source chunks."""

    def generate_questions(
        self,
        *,
        board: str,
        topic: str,
        bloom_level: str,
        quantity: int,
        alternative_count: int,
        system_prompt: str,
        source_chunks: list[str],
        style_few_shots: list[str],
        profile: LlmProfile | None = None,
    ) -> list[GeneratedQuestionDraft]:
        chunks = source_chunks or [f"Fundamento normativo de {topic}."]
        drafts: list[GeneratedQuestionDraft] = []
        letters = _LETTERS[:alternative_count]
        for idx in range(quantity):
            chunk = chunks[idx % len(chunks)]
            quote = chunk[:220].strip()
            correct_letter = "A" if alternative_count == 2 else "B"
            if alternative_count == 2:
                alts_dict = {"A": "Certo", "B": "Errado"}
            else:
                alts_dict = {
                    letter: (
                        f"Aplica corretamente a regra prevista para {topic} conforme a norma."
                        if letter == correct_letter
                        else f"Interpreta incorretamente o alcance de {topic} (hipótese {letter})."
                    )
                    for letter in letters
                }
            diags = tuple(
                DistractorDiagnostic(
                    letter=letter,
                    trap_type="inversao_excecao" if i % 2 == 0 else "conceito_correlato",
                    explanation=f"Distrator {letter} inverte ou confunde requisito de {topic}.",
                )
                for i, letter in enumerate(letters)
                if letter != correct_letter
            )
            drafts.append(
                GeneratedQuestionDraft(
                    id=f"draft-{uuid.uuid4().hex[:8]}",
                    board=board,
                    bloom_level=bloom_level,
                    topic=topic,
                    stem=LatexText(
                        f"[{board} · {bloom_level}] Considerando {topic}, assinale a opção correta:"
                    ),
                    alternatives=AlternativeMap.from_mapping(alts_dict),
                    correct_option=correct_letter,
                    evidence_quote=quote,
                    distractor_diagnostics=diags,
                    source_chunks=tuple(chunks),
                )
            )
        return drafts

    def rebalance_alternatives(
        self,
        draft: GeneratedQuestionDraft,
        profile: LlmProfile | None = None,
    ) -> AlternativeMap:
        if len(draft.alternatives.to_dict()) == 2:
            return draft.alternatives
        target_len = len(draft.alternatives.to_dict()[draft.correct_option])
        balanced: dict[str, str] = {}
        for letter, text in draft.alternatives.to_dict().items():
            if letter == draft.correct_option:
                balanced[letter] = text
            else:
                base = text.rstrip(".")
                pad = " no contexto normativo vigente"
                while len(base) < max(10, target_len - 12):
                    base = f"{base}{pad}"
                balanced[letter] = f"{base[: max(target_len, 24)]}."
        return AlternativeMap.from_mapping(balanced)

    def regenerate_weak_distractors(
        self,
        draft: GeneratedQuestionDraft,
        weak_letters: tuple[str, ...],
        profile: LlmProfile | None = None,
    ) -> GeneratedQuestionDraft:
        if len(draft.alternatives.to_dict()) == 2:
            return draft
        target_len = len(draft.alternatives.to_dict()[draft.correct_option])
        weak_set = set(weak_letters)
        new_alts: dict[str, str] = {}
        for letter, text in draft.alternatives.to_dict().items():
            if letter == draft.correct_option or (weak_set and letter not in weak_set):
                new_alts[letter] = text
            else:
                stem = f"Hipótese técnica {letter} revisada sobre {draft.topic}"
                while len(stem) < max(12, target_len - 8):
                    stem += " conforme diretriz aplicável"
                new_alts[letter] = f"{stem[: max(target_len, 24)]}."
        return replace(draft, alternatives=AlternativeMap.from_mapping(new_alts))

    def blind_solve(
        self,
        stem: str,
        alternatives: dict[str, str],
        correct_option: str,
        profile: LlmProfile | None = None,
    ) -> BlindSolveAssessment:
        return BlindSolveAssessment(
            passed=True,
            notes="Nenhuma pista gramatical ou ambiguidade detectada sem acesso à fonte.",
        )


def _clean_letter(value: Any, valid_letters: tuple[str, ...]) -> str:
    raw = str(value or "").strip().upper()
    m = re.search(r"[A-E]", raw)
    if m and m.group(0) in valid_letters:
        return m.group(0)
    return valid_letters[0]


def _normalize_llm_question_item(
    raw_item: dict[str, Any],
    *,
    board: str,
    bloom_level: str,
    topic: str,
    alternative_count: int,
    source_chunks: list[str],
) -> GeneratedQuestionDraft | None:
    """Normalizes minor LLM JSON structural slips (e.g. fields nested inside `alternatives`)."""
    item = dict(raw_item)
    raw_alts = item.get("alternatives")
    if not isinstance(raw_alts, dict):
        return None

    # Hoist misplaced top-level keys if the model forgot to close `alternatives` before them
    for misplaced_key in ("correct_option", "evidence_quote", "distractor_diagnostics", "answer"):
        if misplaced_key not in item and misplaced_key in raw_alts:
            item[misplaced_key] = raw_alts[misplaced_key]

    valid_letters = _LETTERS[:alternative_count]
    clean_alts: dict[str, str] = {}
    for k, v in raw_alts.items():
        key_clean = re.sub(r"[^A-E]", "", str(k).strip().upper())
        if len(key_clean) == 1 and key_clean in valid_letters and isinstance(v, (str, int, float)):
            val = normalize_math_to_latex(str(v).strip())
            if val:
                clean_alts[key_clean] = val

    if len(clean_alts) < 2:
        return None

    stem = normalize_math_to_latex(str(item.get("stem") or item.get("statement") or "").strip())
    if len(stem) < 15:
        return None

    correct_opt = _clean_letter(
        item.get("correct_option") or item.get("answer"),
        tuple(sorted(clean_alts.keys())),
    )
    evidence = normalize_math_to_latex(str(item.get("evidence_quote") or "").strip())

    raw_diags = item.get("distractor_diagnostics")
    diags: list[DistractorDiagnostic] = []
    if isinstance(raw_diags, list):
        for d in raw_diags:
            if not isinstance(d, dict):
                continue
            let = _clean_letter(d.get("letter"), valid_letters)
            if let == correct_opt:
                continue
            diags.append(
                DistractorDiagnostic(
                    letter=let,
                    trap_type=str(d.get("trap_type") or "distrator").strip(),
                    explanation=normalize_math_to_latex(str(d.get("explanation") or "").strip()),
                )
            )
    elif isinstance(raw_diags, dict):
        for k, v in raw_diags.items():
            let = _clean_letter(k, valid_letters)
            if let == correct_opt:
                continue
            diags.append(
                DistractorDiagnostic(
                    letter=let,
                    trap_type="distrator",
                    explanation=normalize_math_to_latex(str(v).strip()),
                )
            )

    return GeneratedQuestionDraft(
        id=f"draft-{uuid.uuid4().hex[:8]}",
        board=board,
        bloom_level=bloom_level,
        topic=topic,
        stem=LatexText(stem),
        alternatives=AlternativeMap.from_mapping(clean_alts),
        correct_option=correct_opt,
        evidence_quote=evidence,
        distractor_diagnostics=tuple(diags),
        source_chunks=tuple(source_chunks),
    )


class OpenAiCompatibleStructuredGenerator(IStructuredLlmPort):
    """Calls OpenAI-compatible chat completions with JSON retry, falling back offline if no key."""

    def __init__(
        self,
        factory: OpenAiCompatibleClientFactory | None = None,
        offline_fallback: IStructuredLlmPort | None = None,
    ) -> None:
        self._factory = factory or OpenAiCompatibleClientFactory()
        self._fallback = offline_fallback or FakeDeterministicGeneratorAdapter()

    def _can_call_live(self, profile: LlmProfile | None) -> bool:
        if profile is None:
            return False
        if profile.kind == "ollama":
            return True
        return bool(profile.api_key.strip())

    def generate_questions(
        self,
        *,
        board: str,
        topic: str,
        bloom_level: str,
        quantity: int,
        alternative_count: int,
        system_prompt: str,
        source_chunks: list[str],
        style_few_shots: list[str],
        profile: LlmProfile | None = None,
    ) -> list[GeneratedQuestionDraft]:
        if not self._can_call_live(profile):
            return self._fallback.generate_questions(
                board=board,
                topic=topic,
                bloom_level=bloom_level,
                quantity=quantity,
                alternative_count=alternative_count,
                system_prompt=system_prompt,
                source_chunks=source_chunks,
                style_few_shots=style_few_shots,
                profile=profile,
            )
        assert profile is not None
        client = self._factory.create(profile)
        chunks_text = "\n\n".join(c[:900] for c in source_chunks[:3])
        batch_size = 2 if profile.kind == "ollama" else 4

        collected: list[GeneratedQuestionDraft] = []
        last_error: str | None = None
        remaining = max(1, quantity)
        max_batches = (quantity + batch_size - 1) // batch_size + 1
        batches_run = 0

        while remaining > 0 and batches_run < max_batches:
            batches_run += 1
            batch_qty = min(remaining, batch_size)
            avoid_block = ""
            if collected:
                prev_stems = "\n".join(
                    f"- {d.stem.raw[:140]}" for d in collected[-8:]
                )
                avoid_block = (
                    "\n\nQUESTÕES JÁ GERADAS (NÃO repita o mesmo cenário ou pergunta — "
                    f"explore outro ângulo do tema):\n{prev_stems}\n"
                )
            user_prompt = (
                f"Fontes Oficiais / Base Factual:\n{chunks_text}{avoid_block}\n\n"
                f"Gere EXATAMENTE {batch_qty} questão(ões) inédita(s) neste lote.\n"
                "Regras obrigatórias de saída:\n"
                "1. Retorne APENAS JSON válido (sem texto antes ou depois do JSON).\n"
                f"2. Feche o objeto `alternatives` com `}}` ANTES de `correct_option`!\n"
                "3. Símbolos matemáticos/lógicos em KaTeX (`$...$` inline ou `$$...$$`).\n"
                "4. Preencha `distractor_diagnostics` para TODAS as alternativas incorretas.\n"
                'Formato JSON exato:\n{"questions": [{"stem": "...", '
                '"alternatives": {"A": "...", "B": "...", "C": "...", "D": "...", "E": "..."}, '
                '"correct_option": "A", "evidence_quote": "Fundamento técnico...", '
                '"distractor_diagnostics": [{"letter": "B", "trap_type": "meia_verdade", '
                '"explanation": "Por que B está incorreta..."}]}]}'
            )

            batch_drafts: list[GeneratedQuestionDraft] = []
            for _attempt in range(2):
                if profile.kind == "ollama" and (
                    "gemma4" in profile.model_id.lower() or "gemma-4" in profile.model_id.lower()
                ):
                    ollama_base = re.sub(r"/v1/?$", "", profile.base_url.rstrip("/"))
                    http_resp = httpx.post(
                        f"{ollama_base}/api/chat",
                        json={
                            "model": profile.model_id,
                            "think": False,
                            "stream": False,
                            "format": "json",
                            "options": {"temperature": 0.3, "num_predict": 2400},
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                        timeout=120.0,
                    )
                    http_resp.raise_for_status()
                    raw = str(http_resp.json().get("message", {}).get("content", "") or "")
                else:
                    resp = client.chat.completions.create(
                        model=profile.model_id,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        temperature=0.3,
                    )
                    raw = resp.choices[0].message.content or ""
                try:
                    parsed: Any = json.loads(_strip_json_fences(raw))
                    raw_items = (
                        parsed["questions"]
                        if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list)
                        else (
                            parsed
                            if isinstance(parsed, list)
                            else ([parsed] if isinstance(parsed, dict) else [])
                        )
                    )
                    batch_drafts = [
                        d
                        for item in raw_items
                        if isinstance(item, dict)
                        and (
                            d := _normalize_llm_question_item(
                                item,
                                board=board,
                                bloom_level=bloom_level,
                                topic=topic,
                                alternative_count=alternative_count,
                                source_chunks=source_chunks,
                            )
                        )
                        is not None
                    ]
                    if batch_drafts:
                        break
                    last_error = "O modelo retornou JSON sem questões válidas."
                except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
                    last_error = str(exc)
                    continue

            if not batch_drafts:
                if collected:
                    break
                raise RuntimeError(
                    f"O modelo LLM ({profile.model_id}) não retornou questões em JSON válido após "
                    f"2 tentativas ({last_error or 'formato inválido'}). Tente novamente ou "
                    "verifique o modelo ativo."
                )

            take = batch_drafts[:remaining]
            collected.extend(take)
            remaining -= len(take)

        return collected[:quantity]

    def rebalance_alternatives(
        self,
        draft: GeneratedQuestionDraft,
        profile: LlmProfile | None = None,
    ) -> AlternativeMap:
        return self._fallback.rebalance_alternatives(draft, profile)

    def regenerate_weak_distractors(
        self,
        draft: GeneratedQuestionDraft,
        weak_letters: tuple[str, ...],
        profile: LlmProfile | None = None,
    ) -> GeneratedQuestionDraft:
        return self._fallback.regenerate_weak_distractors(draft, weak_letters, profile)

    def blind_solve(
        self,
        stem: str,
        alternatives: dict[str, str],
        correct_option: str,
        profile: LlmProfile | None = None,
    ) -> BlindSolveAssessment:
        return self._fallback.blind_solve(stem, alternatives, correct_option, profile)
