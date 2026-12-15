# SPDX-License-Identifier: AGPL-3.0-only
"""Semantic LLM-driven syllabus structurer with parenthesis-safe deterministic fallback."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from typing import Any

from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import ILlmJsonGatewayPort, LlmProfile, PipelineRole
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory

_TRAILING_CONNECTOR_RE = re.compile(
    r"(?:,|\b(?:de|da|do|das|dos|e|ou|em|na|no|nas|nos|à|ao|aos|às|a|o|as|os|"
    r"que|sobre|para|com|por|pelo|pela|entre|nº|n\.º|art\.?))$",
    re.IGNORECASE,
)


def _slug(text: str) -> str:
    no_acc = "".join(
        ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn"
    )
    clean = re.sub(r"[^a-z0-9]+", "-", no_acc.lower()).strip("-")
    return clean[:48] or "topico"


def _is_all_upper(line: str) -> bool:
    return not bool(re.search(r"[a-záéíóúâêôãõç]", line))


def _is_heading_line(line: str, next_line: str | None = None) -> bool:
    if not line or _is_all_upper(line):
        return False
    if len(line) > 120:
        return False
    if re.search(r"[.;:]$", line) or ";" in line or ":" in line or ". " in line:
        return False
    if line.startswith("(") or (")" in line and "(" not in line):
        return False
    return not (next_line and bool(re.match(r"^[a-záéíóúâêôãõç(]", next_line)))


def _has_unclosed_parens(text: str) -> bool:
    return text.count("(") > text.count(")")


def _split_top_level(paragraph: str) -> list[str]:
    """Splits a paragraph on `;` or sentence-ending `.` ONLY outside parentheses `(...)`."""
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    n = len(paragraph)
    i = 0
    while i < n:
        ch = paragraph[i]
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch == ";":
            part = "".join(buf).strip().rstrip(".")
            if part:
                parts.append(part)
            buf = []
        elif depth == 0 and ch == ".":
            # Split only if end of string or followed by whitespace + uppercase letter
            rest = paragraph[i + 1 :]
            if not rest.strip() or re.match(r"^\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ(]", rest):
                part = "".join(buf).strip()
                if part:
                    parts.append(part)
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip().rstrip(".")
    if tail:
        parts.append(tail)
    return parts


def parse_raw_syllabus_blocks(raw_text: str) -> list[tuple[str, str]]:
    """
    Cleanly segments raw edital text into `[(discipline_title, unwrapped_body_text)]`,
    fixing all PDF mid-sentence line wraps and parenthetical continuations.
    """
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
    blocks: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_buf: list[str] = []

    for idx, line in enumerate(lines):
        next_line = lines[idx + 1] if idx + 1 < len(lines) else None
        prev = current_buf[-1] if current_buf else ""
        is_cont = bool(
            prev
            and (
                _has_unclosed_parens(prev)
                or (
                    not re.search(r"[.;:]$", prev)
                    and (
                        bool(_TRAILING_CONNECTOR_RE.search(prev))
                        or bool(re.match(r"^[a-záéíóúâêôãõç(]", line))
                    )
                )
            )
        )

        if is_cont and current_buf:
            current_buf[-1] = f"{prev} {line}"
        elif _is_heading_line(line, next_line):
            if current_title is not None and current_buf:
                blocks.append((current_title, current_buf))
            current_title = line
            current_buf = []
        elif not _is_all_upper(line):
            if current_title is None:
                current_title = "Conteúdo Geral"
            current_buf.append(line)

    if current_title is not None and current_buf:
        blocks.append((current_title, current_buf))

    return [(title, " ".join(body_lines)) for title, body_lines in blocks]


def build_deterministic_syllabus_nodes(raw_text: str, id_prefix: str) -> list[dict[str, Any]]:
    """Parenthesis-safe deterministic fallback when no LLM is reachable."""
    blocks = parse_raw_syllabus_blocks(raw_text)
    used_ids: dict[str, int] = {}
    result: list[dict[str, Any]] = []
    for title, body in blocks:
        base = f"{id_prefix}-{_slug(title)}"
        cnt = used_ids.get(base, 0)
        used_ids[base] = cnt + 1
        block_id = base if cnt == 0 else f"{base}-{cnt + 1}"
        items = _split_top_level(body)
        children = [
            {"id": f"{block_id}-{idx}", "title": item, "children": []}
            for idx, item in enumerate(items, start=1)
        ]
        result.append({"id": block_id, "title": title, "children": children})
    return result


class LlmSyllabusStructurerService:
    """
    Uses the active local/cloud LLM (e.g. gemma4:e2b via Ollama /api/chat) to transform
    raw edital text into clean, cohesive, study-ready thematic subtopics per discipline.
    """

    def __init__(
        self,
        *,
        role_router: RoleBasedLlmRouter,
        llm_gateway: ILlmJsonGatewayPort | None = None,
        client_factory: OpenAiCompatibleClientFactory | None = None,
    ) -> None:
        self._router = role_router
        self._gateway: ILlmJsonGatewayPort = llm_gateway or LlmJsonGateway(
            client_factory=client_factory
        )

    def _resolve_profile(self) -> LlmProfile | None:
        for role in (PipelineRole.BLIND_SOLVER, PipelineRole.GENERATION):
            profile = self._router.resolve_profile(role)
            if profile is not None:
                return profile
        return None

    def iter_structure_syllabus(
        self,
        *,
        notice_id: str,
        notice_title: str,
        raw_text: str,
    ) -> Iterator[dict[str, Any]]:
        """
        Yields live progress events (`event='progress'`) per discipline and a final
        `event='result'` event containing `(nodes, method_used)`.
        """
        blocks = parse_raw_syllabus_blocks(raw_text)
        total = len(blocks)
        if total == 0:
            yield {
                "event": "result",
                "current": 0,
                "total": 0,
                "percent": 100,
                "stage": "Concluído",
                "nodes": [],
                "method_used": "deterministic",
            }
            return

        profile = self._resolve_profile()
        if profile is None:
            nodes = build_deterministic_syllabus_nodes(raw_text, notice_id)
            yield {
                "event": "result",
                "current": total,
                "total": total,
                "percent": 100,
                "stage": "Concluído (modo offline)",
                "nodes": nodes,
                "method_used": "deterministic",
            }
            return

        yield {
            "event": "progress",
            "current": 0,
            "total": total,
            "percent": 0,
            "stage": f"Preparando estruturação com {profile.model_id} (0/{total})…",
        }

        used_ids: dict[str, int] = {}
        nodes_out: list[dict[str, Any]] = []
        used_llm = False

        for idx, (disc_title, body_text) in enumerate(blocks, start=1):
            start_pct = int(((idx - 1) / total) * 100)
            yield {
                "event": "progress",
                "current": idx - 1,
                "total": total,
                "percent": start_pct,
                "stage": f"Estruturando: {disc_title} ({idx}/{total})…",
            }
            base = f"{notice_id}-{_slug(disc_title)}"
            cnt = used_ids.get(base, 0)
            used_ids[base] = cnt + 1
            block_id = base if cnt == 0 else f"{base}-{cnt + 1}"

            try:
                subtopics = self._structure_discipline_with_llm(
                    profile=profile,
                    notice_title=notice_title,
                    discipline_title=disc_title,
                    body_text=body_text,
                )
                if subtopics:
                    used_llm = True
                else:
                    subtopics = _split_top_level(body_text)
            except Exception:
                subtopics = _split_top_level(body_text)

            children = [
                {"id": f"{block_id}-{sub_idx}", "title": sub, "children": []}
                for sub_idx, sub in enumerate(subtopics, start=1)
            ]
            nodes_out.append({"id": block_id, "title": disc_title, "children": children})

            done_pct = int((idx / total) * 100)
            yield {
                "event": "progress",
                "current": idx,
                "total": total,
                "percent": done_pct,
                "stage": f"Concluído: {disc_title} ({idx}/{total})",
            }

        method = profile.model_id if used_llm else "deterministic"
        yield {
            "event": "result",
            "current": total,
            "total": total,
            "percent": 100,
            "stage": "Estruturação concluída",
            "nodes": nodes_out,
            "method_used": method,
        }

    def structure_syllabus(
        self,
        *,
        notice_id: str,
        notice_title: str,
        raw_text: str,
    ) -> tuple[list[dict[str, Any]], str]:
        """Returns `(extracted_nodes, method_used)` where method is model_id or 'deterministic'."""
        final_nodes: list[dict[str, Any]] = []
        final_method = "deterministic"
        for event in self.iter_structure_syllabus(
            notice_id=notice_id,
            notice_title=notice_title,
            raw_text=raw_text,
        ):
            if event.get("event") == "result":
                final_nodes = list(event.get("nodes") or [])
                final_method = str(event.get("method_used") or "deterministic")
        return final_nodes, final_method

    def _structure_discipline_with_llm(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        discipline_title: str,
        body_text: str,
    ) -> list[str]:
        system_msg = (
            "Você é um especialista em organização curricular de editais de concursos públicos "
            "brasileiros.\n"
            "Receba o conteúdo programático bruto de UMA disciplina e organize-o em SUBTÓPICOS "
            "TEMÁTICOS limpos, coesos e completos para estudo e classificação de questões.\n"
            "REGRAS OBRIGATÓRIAS:\n"
            "1. NUNCA quebre palavras, frases ou parênteses ao meio.\n"
            "2. Agrupe micro-itens estreitamente relacionados em 4 a 10 módulos temáticos claros "
            "(ex.: em Língua Portuguesa: 'Compreensão, Interpretação e Tipologia Textual', "
            "'Ortografia, Acentuação e Formação de Palavras', 'Morfossintaxe, Pronomes e Verbos', "
            "'Sintaxe do Período, Conectivos e Pontuação', 'Concordância, Regência e Crase', "
            "'Redação: Reescrita e Equivalência de Estruturas', 'Redação Oficial').\n"
            "3. Quando o texto listar LEIS, DECRETOS ou RESOLUÇÕES específicas (ex.: LGPD, "
            "Marco Civil, Lei Orgânica do TCE-GO, Resolução Normativa nº 13/2016), mantenha cada "
            "norma ou grupo normativo claramente nomeado com seu número de lei.\n"
            "4. Inclua entre parênteses um resumo curto dos itens cobertos quando ajudar a "
            "classificação semântica.\n"
            'Responda APENAS JSON válido: {"subtopics": ["Subtópico 1", "Subtópico 2"]}.'
        )
        user_msg = (
            f"Edital: {notice_title}\n"
            f"Disciplina: {discipline_title}\n"
            f"Conteúdo programático bruto:\n{body_text[:4000]}"
        )

        parsed = self._gateway.complete_json(
            profile=profile,
            system_prompt=system_msg,
            user_prompt=user_msg,
            max_tokens=1400,
        )
        if parsed is None:
            return []
        raw_list = parsed.get("subtopics") if isinstance(parsed, dict) else parsed
        if not isinstance(raw_list, list):
            return []

        subtopics: list[str] = []
        seen: set[str] = set()
        for item in raw_list:
            text = str(item or "").strip().strip("•-*").strip()
            if len(text) < 4:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            subtopics.append(text)
        return subtopics
