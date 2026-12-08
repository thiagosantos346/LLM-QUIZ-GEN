# SPDX-License-Identifier: AGPL-3.0-only
"""LLM-powered semantic classifier mapping exam questions to a PublicNotice's syllabus axes."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import ExtractedQuestion, IQuestionRepository, LlmProfile, PipelineRole
from src.infrastructure.llm.openai_structured_generator import _strip_json_fences
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

_BATCH_SIZE = 15


def _build_axes_catalog(nodes: list[dict[str, Any]]) -> tuple[str, set[str]]:
    lines: list[str] = []
    valid_ids: set[str] = set()
    for root in nodes:
        rid = str(root.get("id", "")).strip()
        title = str(root.get("title", "")).strip()
        if not rid or not title:
            continue
        valid_ids.add(rid)
        children = root.get("children") or []
        sub_preview = "; ".join(
            str(c.get("title", "")).strip()
            for c in children[:6]
            if str(c.get("title", "")).strip()
        )
        if sub_preview:
            lines.append(f'- "{rid}": {title} (ex.: {sub_preview[:240]})')
        else:
            lines.append(f'- "{rid}": {title}')
    return "\n".join(lines), valid_ids


class LlmQuestionTopicClassifier:
    """Classifies real exam questions against a PublicNotice's axes using the configured LLM."""

    def __init__(
        self,
        *,
        notices_repo: SqlitePublicNoticeRepository,
        question_repo: IQuestionRepository,
        role_router: RoleBasedLlmRouter,
        client_factory: OpenAiCompatibleClientFactory | None = None,
    ) -> None:
        self._notices = notices_repo
        self._questions = question_repo
        self._router = role_router
        self._factory = client_factory or OpenAiCompatibleClientFactory()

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
        batch_limit: int = 90,
        force: bool = False,
    ) -> dict[str, Any]:
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            raise ValueError(f"Edital '{notice_id}' não encontrado.")

        profile = self._resolve_profile()
        if profile is None:
            raise RuntimeError(
                "Nenhum perfil de LLM configurado. Configure um modelo (local ou remoto) "
                "em Configurações de IA para classificar questões."
            )

        axes_catalog, valid_ids = _build_axes_catalog(notice.get("extracted_nodes") or [])
        if not valid_ids:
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

        newly_classified = 0
        now_iso = datetime.now(UTC).isoformat()

        for i in range(0, len(to_process), _BATCH_SIZE):
            chunk = to_process[i : i + _BATCH_SIZE]
            batch_result = self._classify_batch(
                profile=profile,
                notice_title=str(notice.get("title", "")),
                axes_catalog=axes_catalog,
                valid_ids=valid_ids,
                questions=chunk,
            )
            self._notices.save_classifications(
                notice_id,
                batch_result,
                model_name=profile.model_id,
                classified_at=now_iso,
            )
            newly_classified += len(batch_result)

        summary = self.get_summary(notice_id, board=board)
        summary["newly_classified"] = newly_classified
        summary["model_used"] = profile.model_id
        return summary

    def _classify_batch(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        axes_catalog: str,
        valid_ids: set[str],
        questions: list[ExtractedQuestion],
    ) -> dict[str, str | None]:
        items_payload = [
            {
                "uid": q.uid,
                "board": q.metadata.board,
                "discipline": q.discipline or "",
                "statement": q.statement.raw[:380],
            }
            for q in questions
        ]
        system_msg = (
            "Você é um classificador rigoroso de questões de concursos públicos brasileiros. "
            "Sua tarefa é associar cada questão ao EXATO eixo (topic_id) do edital informado, "
            'ou retornar "NONE" se a questão NÃO pertencer a nenhum eixo deste edital.\n'
            "REGRAS ESTRITAS:\n"
            "1. Avalie o ASSUNTO REAL cobrado pela questão, ignorando palavras soltas.\n"
            "2. Questões de TI (redes, SQL, programação, sistemas operacionais, governança de TI, "
            "engenharia de software, segurança de redes) NÃO pertencem a 'Língua Portuguesa', "
            "'Matemática' ou 'Legislação Institucional' — responda 'NONE' se o edital não tiver "
            "o eixo técnico correspondente.\n"
            "3. Questões de Português, Direito, Ética ou Resíduos Sólidos NÃO pertencem a eixos "
            "de TI — responda 'NONE'.\n"
            '4. Retorne APENAS JSON válido no formato: '
            '{"results": [{"uid": "...", "topic_id": "<id ou NONE>"}]}'
        )
        user_msg = (
            f"Edital: {notice_title}\n"
            f"Eixos válidos deste edital:\n{axes_catalog}\n\n"
            f"Questões para classificar:\n{json.dumps(items_payload, ensure_ascii=False)}"
        )

        client = self._factory.create(profile)
        completion = client.chat.completions.create(
            model=profile.model_id,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.0,
            max_tokens=1200,
        )
        raw_content = str(completion.choices[0].message.content or "")
        cleaned = _strip_json_fences(raw_content)
        parsed = json.loads(cleaned)
        raw_results = parsed.get("results", []) if isinstance(parsed, dict) else []

        resolved: dict[str, str | None] = {q.uid: None for q in questions}
        for entry in raw_results:
            if not isinstance(entry, dict):
                continue
            uid = str(entry.get("uid", "")).strip()
            if uid not in resolved:
                continue
            tid = str(entry.get("topic_id", "")).strip()
            resolved[uid] = tid if tid in valid_ids else None
        return resolved
