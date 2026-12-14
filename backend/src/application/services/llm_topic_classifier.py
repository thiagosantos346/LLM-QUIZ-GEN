# SPDX-License-Identifier: AGPL-3.0-only
"""Semantic LLM/Embedding classifier mapping exam questions to a PublicNotice's syllabus axes."""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import ExtractedQuestion, IQuestionRepository, LlmProfile, PipelineRole
from src.infrastructure.llm.openai_structured_generator import _strip_json_fences
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

_CHAT_BATCH_SIZE = 5
_EMBED_BATCH_SIZE = 64
_MIN_EMBED_SIMILARITY = 0.68
_MIN_AXIS_MARGIN = 0.015

# Out-of-domain contrast prototypes (included ONLY when the notice itself does not cover that area)
_CONTRAST_PROTOTYPES: tuple[tuple[str, str, str], ...] = (
    (
        "ti_dev",
        r"(?:tecnologia\s+da\s+informa|engenharia\s+de\s+software|desenvolvimento\s+de\s+sistemas)",
        "Programação e Desenvolvimento de Software: Java, Python, JavaScript, C#, JUnit, "
        "testes unitários, Swagger, OpenAPI, REST, SOAP, HTTP, XML, JSON, API, POO",
    ),
    (
        "ti_db",
        r"(?:banco\s+de\s+dados|ci[eê]ncia\s+de\s+dados)",
        "Banco de Dados e SGBD: SQL, PostgreSQL, Oracle, MySQL, H2, banco de dados relacional, "
        "índices, chaves primárias, modelagem lógica, normalização, consultas SELECT UPDATE DELETE",
    ),
    (
        "ti_net",
        r"(?:redes|sistemas\s+operacionais|computa[cç][aã]o\s+em\s+nuvem|seguran[cç]a\s+da\s+informa|devops)",
        "Redes, Sistemas Operacionais e Segurança de TI: TCP/IP, IPv4, SAN Fibre Channel, "
        "protocolos de rede, Linux, Windows Server, Kubernetes, Docker, virtualização, firewall",
    ),
    (
        "ti_gov",
        r"(?:governan[cç]a\s+de\s+t|intelig[eê]ncia\s+artificial|ci[eê]ncia\s+de\s+dados)",
        "Governança e Gestão de TI e Ciência de Dados: ITIL, COBIT, PMBOK, Scrum, gestão de "
        "projetos de TI, machine learning, árvores de decisão, inteligência artificial",
    ),
    (
        "portugues",
        r"(?:l[ií]ngua\s+portuguesa|portugu[eê]s|reda[cç][aã]o)",
        "Língua Portuguesa: interpretação de texto, gramática, acentuação gráfica, crase, "
        "concordância verbal e nominal, regência, pontuação, morfologia, sintaxe, redação oficial",
    ),
    (
        "matematica",
        r"(?:matem[aá]tica|racioc[ií]nio\s+l[oó]gico|estat[ií]stica)",
        "Matemática e Raciocínio Lógico: lógica proposicional, tabela verdade, probabilidade, "
        "análise combinatória, porcentagem, juros compostos, frações, equações, geometria",
    ),
    (
        "ambiental",
        r"(?:meio\s+ambiente|ambiental|res[ií]duos|sustentabilidade)",
        "Meio Ambiente e Sustentabilidade: Política Nacional de Resíduos Sólidos PNRS, "
        "coleta seletiva, logística reversa, reciclagem, licenciamento ambiental",
    ),
    (
        "direito_geral",
        r"(?:direito\s+(?:penal|civil|trabalho|processual)|legisla[cç][aã]o|constitui[cç][aã]o|administrativo)",
        "Direito e Legislação: Direito Constitucional, Direito Administrativo, atos, "
        "licitações, servidores públicos, improbidade administrativa, Direito do Trabalho, CLT",
    ),
)


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _build_axes_specs(nodes: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    """Returns [(axis_id, axis_title, rich_description)] for every root axis in the notice."""
    specs: list[tuple[str, str, str]] = []
    for root in nodes:
        rid = str(root.get("id", "")).strip()
        title = str(root.get("title", "")).strip()
        if not rid or not title:
            continue
        children = root.get("children") or []
        sub_preview = "; ".join(
            str(c.get("title", "")).strip()
            for c in children[:10]
            if str(c.get("title", "")).strip()
        )
        desc = f"{title}: {sub_preview[:420]}" if sub_preview else title
        specs.append((rid, title, desc))
    return specs


def _discover_ollama_embed_endpoint(profile: LlmProfile | None) -> tuple[str, str] | None:
    """Finds an available Ollama embedding model (e.g. nomic-embed-text) on the local daemon."""
    candidates: list[str] = []
    if profile is not None and profile.kind == "ollama" and profile.base_url:
        base = re.sub(r"/v1/?$", "", profile.base_url.rstrip("/"))
        candidates.append(base)
    if "http://127.0.0.1:11434" not in candidates:
        candidates.append("http://127.0.0.1:11434")

    for base in candidates:
        try:
            resp = httpx.get(f"{base}/api/tags", timeout=2.0)
            if resp.status_code != 200:
                continue
            models = [str(m.get("name", "")) for m in resp.json().get("models", [])]
            for m in models:
                low = m.lower()
                if any(k in low for k in ("embed", "nomic", "bge", "mxbai", "minilm")):
                    return base, m
        except Exception:
            continue
    return None


class LlmQuestionTopicClassifier:
    """Classifies exam questions against a PublicNotice's axes via semantic embeddings or LLM."""

    def __init__(
        self,
        *,
        notices_repo: SqlitePublicNoticeRepository,
        question_repo: IQuestionRepository,
        role_router: RoleBasedLlmRouter,
        client_factory: OpenAiCompatibleClientFactory | None = None,
        prefer_ollama_embeddings: bool = True,
    ) -> None:
        self._notices = notices_repo
        self._questions = question_repo
        self._router = role_router
        self._factory = client_factory or OpenAiCompatibleClientFactory()
        self._prefer_ollama_embeddings = prefer_ollama_embeddings

    def _resolve_profile(self) -> LlmProfile | None:
        for role in (PipelineRole.BLIND_SOLVER, PipelineRole.GENERATION):
            profile = self._router.resolve_profile(role)
            if profile is not None:
                return profile
        return None

    def get_summary(
        self, notice_id: str, *, board: str | None = None
    ) -> dict[str, Any]:
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            raise ValueError(f"Edital '{notice_id}' não encontrado.")
        all_qs = [
            q
            for q in self._questions.list_all(board=board)
            if q.status != "anulada"
        ]
        stored = self._notices.get_classifications(notice_id)
        q_uids = {q.uid for q in all_qs}
        filtered = {uid: topic for uid, topic in stored.items() if uid in q_uids}
        matched_count = sum(1 for v in filtered.values() if v is not None)
        return {
            "notice_id": notice_id,
            "total_questions": len(all_qs),
            "classified_count": len(filtered),
            "matched_count": matched_count,
            "unmatched_count": len(filtered) - matched_count,
            "pending_count": max(0, len(all_qs) - len(filtered)),
            "classifications": filtered,
        }

    def classify_notice(
        self,
        notice_id: str,
        *,
        board: str | None = None,
        batch_limit: int = 500,
        force: bool = False,
    ) -> dict[str, Any]:
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            raise ValueError(f"Edital '{notice_id}' não encontrado.")

        axes_specs = _build_axes_specs(notice.get("extracted_nodes") or [])
        if not axes_specs:
            raise ValueError("Este edital não possui eixos/tópicos extraídos.")

        if force:
            self._notices.clear_classifications(notice_id)

        all_qs = [
            q
            for q in self._questions.list_all(board=board)
            if q.status != "anulada"
        ]
        existing = self._notices.get_classifications(notice_id)
        pending = [q for q in all_qs if q.uid not in existing]
        to_process = pending[: max(1, batch_limit)]

        profile = self._resolve_profile()
        is_ollama_gemma4 = (
            profile is not None
            and profile.kind == "ollama"
            and ("gemma4" in profile.model_id.lower() or "gemma-4" in profile.model_id.lower())
        )
        embed_target = (
            _discover_ollama_embed_endpoint(profile)
            if (self._prefer_ollama_embeddings and not is_ollama_gemma4)
            else None
        )

        newly_classified = 0
        model_used = ""
        now_iso = datetime.now(UTC).isoformat()

        if is_ollama_gemma4 and profile is not None:
            model_used = profile.model_id
            gemma_batch = 10
            for i in range(0, len(to_process), gemma_batch):
                chunk = to_process[i : i + gemma_batch]
                batch_result = self._classify_batch_via_ollama_chat(
                    profile=profile,
                    notice_title=str(notice.get("title", "")),
                    axes_specs=axes_specs,
                    questions=chunk,
                )
                self._notices.save_classifications(
                    notice_id,
                    batch_result,
                    model_name=model_used,
                    classified_at=now_iso,
                )
                newly_classified += len(batch_result)
        elif embed_target is not None:
            ollama_base, embed_model = embed_target
            model_used = embed_model
            newly_classified = self._classify_via_ollama_embeddings(
                notice_id=notice_id,
                ollama_base=ollama_base,
                embed_model=embed_model,
                axes_specs=axes_specs,
                questions=to_process,
                now_iso=now_iso,
            )
        else:
            if profile is None:
                raise RuntimeError(
                    "Nenhum modelo de IA disponível. Inicie o Ollama local ou configure um "
                    "perfil de LLM em Configurações de IA."
                )
            model_used = profile.model_id
            for i in range(0, len(to_process), _CHAT_BATCH_SIZE):
                chunk = to_process[i : i + _CHAT_BATCH_SIZE]
                batch_result = self._classify_batch_via_chat(
                    profile=profile,
                    notice_title=str(notice.get("title", "")),
                    axes_specs=axes_specs,
                    questions=chunk,
                )
                self._notices.save_classifications(
                    notice_id,
                    batch_result,
                    model_name=model_used,
                    classified_at=now_iso,
                )
                newly_classified += len(batch_result)

        summary = self.get_summary(notice_id, board=board)
        summary["newly_classified"] = newly_classified
        summary["model_used"] = model_used
        return summary

    def _classify_via_ollama_embeddings(
        self,
        *,
        notice_id: str,
        ollama_base: str,
        embed_model: str,
        axes_specs: list[tuple[str, str, str]],
        questions: list[ExtractedQuestion],
        now_iso: str,
    ) -> int:
        if not questions:
            return 0

        all_titles_blob = " ".join(title for _, title, _ in axes_specs)
        active_contrasts = [
            desc
            for _key, cover_re, desc in _CONTRAST_PROTOTYPES
            if not re.search(cover_re, all_titles_blob, re.IGNORECASE)
        ]

        axis_ids = [aid for aid, _, _ in axes_specs]
        prefix = "classification: " if "nomic" in embed_model.lower() else ""
        axis_texts = [f"{prefix}{desc}" for _, _, desc in axes_specs]
        proto_texts = axis_texts + [f"{prefix}{c}" for c in active_contrasts]

        proto_resp = httpx.post(
            f"{ollama_base}/api/embed",
            json={"model": embed_model, "input": proto_texts},
            timeout=60.0,
        )
        proto_resp.raise_for_status()
        proto_vecs: list[list[float]] = proto_resp.json()["embeddings"]
        axis_vecs = proto_vecs[: len(axis_ids)]
        contrast_vecs = proto_vecs[len(axis_ids) :]

        total_saved = 0
        for i in range(0, len(questions), _EMBED_BATCH_SIZE):
            chunk = questions[i : i + _EMBED_BATCH_SIZE]
            q_texts = [f"{prefix}{q.statement.raw[:420]}" for q in chunk]
            q_resp = httpx.post(
                f"{ollama_base}/api/embed",
                json={"model": embed_model, "input": q_texts},
                timeout=60.0,
            )
            q_resp.raise_for_status()
            q_vecs: list[list[float]] = q_resp.json()["embeddings"]

            batch_map: dict[str, str | None] = {}
            for q, qv in zip(chunk, q_vecs, strict=False):
                axis_scores = [
                    (_cosine_similarity(qv, av), aid)
                    for av, aid in zip(axis_vecs, axis_ids, strict=False)
                ]
                axis_scores.sort(reverse=True)
                best_axis_score, best_axis_id = axis_scores[0]
                second_axis_score = axis_scores[1][0] if len(axis_scores) > 1 else 0.0
                best_contrast = max(
                    (_cosine_similarity(qv, cv) for cv in contrast_vecs),
                    default=0.0,
                )
                low_conf = best_axis_score < _MIN_EMBED_SIMILARITY
                ambiguous = (
                    len(axis_scores) > 1
                    and (best_axis_score - second_axis_score) < _MIN_AXIS_MARGIN
                )
                if low_conf or best_contrast >= best_axis_score or ambiguous:
                    batch_map[q.uid] = None
                else:
                    batch_map[q.uid] = best_axis_id

            self._notices.save_classifications(
                notice_id,
                batch_map,
                model_name=embed_model,
                classified_at=now_iso,
            )
            total_saved += len(batch_map)
        return total_saved

    def _classify_batch_via_ollama_chat(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        axes_specs: list[tuple[str, str, str]],
        questions: list[ExtractedQuestion],
    ) -> dict[str, str | None]:
        """Fast Portuguese-native JSON classification via Ollama /api/chat (think=False)."""
        idx_to_id = {idx: aid for idx, (aid, _, _) in enumerate(axes_specs, start=1)}
        valid_ids = set(idx_to_id.values())
        axes_lines = "\n".join(
            f"{idx} = {title} ({desc[:160]})"
            for idx, (_, title, desc) in enumerate(axes_specs, start=1)
        )
        items_payload = [
            {"uid": q.uid, "statement": q.statement.raw[:340]}
            for q in questions
        ]
        system_msg = (
            "Você é um classificador rigoroso de questões de concursos públicos brasileiros. "
            "Associe cada questão ao número do eixo correspondente do edital abaixo, ou 0 se "
            "a questão NÃO pertencer a nenhum eixo deste edital (ex.: questão de TI em edital "
            "sem TI, ou questão de Matemática em Legislação). "
            'Responda APENAS JSON válido: {"results": [{"uid": "...", "axis": 0}]}.'
        )
        user_msg = (
            f"Edital: {notice_title}\n"
            f"0 = NENHUM (fora deste edital)\n{axes_lines}\n\n"
            f"Questões:\n{json.dumps(items_payload, ensure_ascii=False)}"
        )
        ollama_base = re.sub(r"/v1/?$", "", profile.base_url.rstrip("/"))
        resp = httpx.post(
            f"{ollama_base}/api/chat",
            json={
                "model": profile.model_id,
                "think": False,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0, "num_predict": 900},
                "messages": [
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ],
            },
            timeout=90.0,
        )
        resp.raise_for_status()
        raw_content = str(resp.json().get("message", {}).get("content", "") or "")
        return self._parse_chat_classification_json(raw_content, questions, idx_to_id, valid_ids)

    def _classify_batch_via_chat(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        axes_specs: list[tuple[str, str, str]],
        questions: list[ExtractedQuestion],
    ) -> dict[str, str | None]:
        idx_to_id = {idx: aid for idx, (aid, _, _) in enumerate(axes_specs, start=1)}
        valid_ids = set(idx_to_id.values())
        axes_lines = "\n".join(
            f"{idx} = {title} ({desc[:140]})"
            for idx, (_, title, desc) in enumerate(axes_specs, start=1)
        )
        items_payload = [
            {"uid": q.uid, "statement": q.statement.raw[:320]}
            for q in questions
        ]
        system_msg = (
            "Você classifica questões de concurso nos eixos do edital abaixo. "
            "Retorne 0 se a questão NÃO pertencer a nenhum eixo deste edital. "
            'Responda APENAS JSON válido: {"results": [{"uid": "...", "axis": 0}]}.'
        )
        user_msg = (
            f"Edital: {notice_title}\n"
            f"0 = NENHUM (fora deste edital)\n{axes_lines}\n\n"
            f"Questões:\n{json.dumps(items_payload, ensure_ascii=False)}"
        )

        client = self._factory.create(profile)
        completion = client.chat.completions.create(
            model=profile.model_id,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.0,
            max_tokens=2048,
        )
        raw_content = str(completion.choices[0].message.content or "")
        return self._parse_chat_classification_json(raw_content, questions, idx_to_id, valid_ids)

    def _parse_chat_classification_json(
        self,
        raw_content: str,
        questions: list[ExtractedQuestion],
        idx_to_id: dict[int, str],
        valid_ids: set[str],
    ) -> dict[str, str | None]:
        cleaned = _strip_json_fences(raw_content)
        resolved: dict[str, str | None] = {q.uid: None for q in questions}
        if not cleaned:
            return resolved

        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            return resolved

        def _resolve_val(val: Any) -> str | None:
            if isinstance(val, int):
                return idx_to_id.get(val)
            if isinstance(val, str):
                s = val.strip()
                if s.isdigit():
                    return idx_to_id.get(int(s))
                if s in valid_ids:
                    return s
            return None

        if isinstance(parsed, dict):
            raw_results = parsed.get("results")
            if isinstance(raw_results, list):
                for entry in raw_results:
                    if not isinstance(entry, dict):
                        continue
                    uid = str(entry.get("uid", "")).strip()
                    if uid in resolved:
                        raw_t = entry.get("axis", entry.get("topic_id", entry.get("category")))
                        resolved[uid] = _resolve_val(raw_t)
            else:
                for uid, val in parsed.items():
                    if uid not in resolved:
                        continue
                    if isinstance(val, dict):
                        raw_t = val.get("axis", val.get("topic_id", val.get("category")))
                        resolved[uid] = _resolve_val(raw_t)
                    else:
                        resolved[uid] = _resolve_val(val)
        return resolved
