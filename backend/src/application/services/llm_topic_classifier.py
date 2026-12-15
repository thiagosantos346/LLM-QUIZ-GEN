# SPDX-License-Identifier: AGPL-3.0-only
"""100% LLM-driven 2-stage hierarchical topic classifier with deterministic jurisdiction guard."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.application.services.jurisdiction_scope_guard import (
    NoticeJurisdictionProfile,
    TopicScope,
    extract_notice_jurisdiction,
    infer_topic_scope,
    is_question_compatible_with_topic,
)
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import (
    ExtractedQuestion,
    ILlmJsonGatewayPort,
    IQuestionRepository,
    LlmProfile,
    PipelineRole,
)
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.llm.openai_vision import OpenAiCompatibleClientFactory
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

_LLM_BATCH_SIZE = 6


def _build_question_payload(questions: list[ExtractedQuestion]) -> list[dict[str, str]]:
    """Builds compact LLM payloads with statement + sample of alternatives for disambiguation."""
    payload: list[dict[str, str]] = []
    for q in questions:
        item: dict[str, str] = {
            "uid": q.uid,
            "organ": q.metadata.organ or "Desconhecido",
            "statement": q.statement.raw[:360],
        }
        if q.alternatives.items:
            parts = [f"{k}) {v.raw[:70]}" for k, v in q.alternatives.items[:3]]
            sample = " | ".join(parts).strip()
            if sample:
                item["alternatives_sample"] = sample[:200]
        payload.append(item)
    return payload


@dataclass(frozen=True)
class _SubtopicSpec:
    id: str
    title: str
    scope: TopicScope


@dataclass(frozen=True)
class _AxisSpec:
    id: str
    title: str
    description: str
    scope: TopicScope
    children: tuple[_SubtopicSpec, ...]


def _build_axis_hierarchy(
    nodes: list[dict[str, Any]],
    profile: NoticeJurisdictionProfile,
) -> list[_AxisSpec]:
    """Builds root axes with their full child subtopics and inferred jurisdiction scopes."""
    specs: list[_AxisSpec] = []
    for root in nodes:
        rid = str(root.get("id", "")).strip()
        title = str(root.get("title", "")).strip()
        if not rid or not title:
            continue
        raw_children = root.get("children") or []
        children: list[_SubtopicSpec] = []
        for child in raw_children:
            cid = str(child.get("id", "")).strip()
            ctitle = str(child.get("title", "")).strip()
            if not cid or not ctitle:
                continue
            c_scope = infer_topic_scope(
                topic_title=ctitle,
                parent_title=title,
                profile=profile,
            )
            children.append(_SubtopicSpec(id=cid, title=ctitle, scope=c_scope))

        axis_scope = infer_topic_scope(
            topic_title=title,
            parent_title=None,
            profile=profile,
        )
        sub_preview = "; ".join(c.title for c in children[:18])
        desc = f"{title}: {sub_preview[:580]}" if sub_preview else title
        specs.append(
            _AxisSpec(
                id=rid,
                title=title,
                description=desc,
                scope=axis_scope,
                children=tuple(children),
            )
        )
    return specs


class LlmQuestionTopicClassifier:
    """
    Pure LLM 2-stage hierarchical classifier (Root Axis -> Leaf Subtopic).
    No embeddings, no BM25, no stopword/lexical fallback.
    """

    def __init__(
        self,
        *,
        notices_repo: SqlitePublicNoticeRepository,
        question_repo: IQuestionRepository,
        role_router: RoleBasedLlmRouter,
        llm_gateway: ILlmJsonGatewayPort | None = None,
        client_factory: OpenAiCompatibleClientFactory | None = None,
    ) -> None:
        self._notices = notices_repo
        self._questions = question_repo
        self._router = role_router
        self._gateway: ILlmJsonGatewayPort = llm_gateway or LlmJsonGateway(
            client_factory=client_factory
        )

    def _resolve_profile(self) -> LlmProfile:
        for role in (PipelineRole.BLIND_SOLVER, PipelineRole.GENERATION):
            profile = self._router.resolve_profile(role)
            if profile is not None:
                return profile
        raise RuntimeError(
            "Nenhum modelo de linguagem (LLM) configurado. Inicie o Ollama local (ex.: gemma4:e2b) "
            "ou configure um provedor em Configurações de IA."
        )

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

        notice_title = str(notice.get("title", ""))
        notice_raw_text = str(notice.get("raw_text", "") or "")
        jurisdiction = extract_notice_jurisdiction(notice_title, notice_raw_text)
        axes_specs = _build_axis_hierarchy(notice.get("extracted_nodes") or [], jurisdiction)
        if not axes_specs:
            raise ValueError("Este edital não possui eixos/tópicos extraídos.")

        node_meta: dict[str, tuple[TopicScope, str]] = {}
        axis_by_id: dict[str, _AxisSpec] = {}
        for ax in axes_specs:
            axis_by_id[ax.id] = ax
            node_meta[ax.id] = (ax.scope, ax.title)
            for child in ax.children:
                node_meta[child.id] = (child.scope, child.title)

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
        newly_classified = 0
        now_iso = datetime.now(UTC).isoformat()

        for i in range(0, len(to_process), _LLM_BATCH_SIZE):
            chunk = to_process[i : i + _LLM_BATCH_SIZE]
            stage1 = self._classify_stage1_axes(
                profile=profile,
                notice_title=notice_title,
                jurisdiction=jurisdiction,
                axes_specs=axes_specs,
                questions=chunk,
            )
            stage2 = self._classify_stage2_subtopics(
                profile=profile,
                notice_title=notice_title,
                jurisdiction=jurisdiction,
                axis_by_id=axis_by_id,
                stage1_map=stage1,
                questions=chunk,
            )
            guarded = self._apply_jurisdiction_guard(chunk, stage2, jurisdiction, node_meta)
            self._notices.save_classifications(
                notice_id,
                guarded,
                model_name=profile.model_id,
                classified_at=now_iso,
            )
            newly_classified += len(guarded)

        summary = self.get_summary(notice_id, board=board)
        summary["newly_classified"] = newly_classified
        summary["model_used"] = profile.model_id
        return summary

    def match_syllabus_text(
        self,
        *,
        raw_syllabus_text: str,
        nodes: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Uses the LLM to match user-pasted syllabus text against a notice's topic tree."""
        if not raw_syllabus_text.strip() or not nodes:
            return {"matched_topic_ids": [], "model_used": None}

        flat: list[tuple[str, str]] = []
        for root in nodes:
            rid = str(root.get("id", "")).strip()
            rtitle = str(root.get("title", "")).strip()
            children = root.get("children") or []
            if children:
                for ch in children:
                    cid = str(ch.get("id", "")).strip()
                    ctitle = str(ch.get("title", "")).strip()
                    if cid and ctitle:
                        flat.append((cid, f"{rtitle} > {ctitle}"))
            elif rid and rtitle:
                flat.append((rid, rtitle))

        if not flat:
            return {"matched_topic_ids": [], "model_used": None}

        profile = self._resolve_profile()
        idx_to_id = {idx: tid for idx, (tid, _) in enumerate(flat, start=1)}
        catalog = "\n".join(f"{idx} = {label}" for idx, (_, label) in enumerate(flat, start=1))
        system_msg = (
            "Você mapeia itens de um texto de edital colado pelo candidato para os tópicos "
            "correspondentes da árvore abaixo.\n"
            "Retorne APENAS os números dos tópicos que correspondem semanticamente ao texto.\n"
            'Responda APENAS JSON válido: {"matched": [1, 2]}.'
        )
        user_msg = f"Tópicos disponíveis:\n{catalog}\n\nTexto colado:\n{raw_syllabus_text[:2500]}"
        parsed = self._gateway.complete_json(
            profile=profile,
            system_prompt=system_msg,
            user_prompt=user_msg,
            max_tokens=600,
        )
        matched_ids: list[str] = []
        if isinstance(parsed, dict) and isinstance(parsed.get("matched"), list):
            for val in parsed["matched"]:
                if isinstance(val, int) and val in idx_to_id:
                    tid = idx_to_id[val]
                    if tid not in matched_ids:
                        matched_ids.append(tid)
                elif isinstance(val, str) and val.strip().isdigit():
                    tid_opt = idx_to_id.get(int(val.strip()))
                    if tid_opt and tid_opt not in matched_ids:
                        matched_ids.append(tid_opt)
        return {"matched_topic_ids": matched_ids, "model_used": profile.model_id}

    def _apply_jurisdiction_guard(
        self,
        questions: list[ExtractedQuestion],
        assignments: dict[str, str | None],
        jurisdiction: NoticeJurisdictionProfile,
        node_meta: dict[str, tuple[TopicScope, str]],
    ) -> dict[str, str | None]:
        guarded: dict[str, str | None] = {}
        for q in questions:
            tid = assignments.get(q.uid)
            if tid is None:
                guarded[q.uid] = None
                continue
            scope, title = node_meta.get(tid, ("GERAL_FEDERAL", ""))
            if is_question_compatible_with_topic(
                question=q,
                notice_profile=jurisdiction,
                topic_scope=scope,
                topic_title=title,
            ):
                guarded[q.uid] = tid
            else:
                guarded[q.uid] = None
        return guarded

    def _classify_stage1_axes(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        jurisdiction: NoticeJurisdictionProfile,
        axes_specs: list[_AxisSpec],
        questions: list[ExtractedQuestion],
    ) -> dict[str, str | None]:
        idx_to_id = {idx: ax.id for idx, ax in enumerate(axes_specs, start=1)}
        valid_ids = set(idx_to_id.values())
        axes_lines = "\n".join(
            f"{idx} = [{ax.scope}] {ax.title} — {ax.description[:260]}"
            for idx, ax in enumerate(axes_specs, start=1)
        )
        items_payload = _build_question_payload(questions)
        system_msg = (
            "Você é um auditor rigoroso de classificação de questões de concursos públicos "
            "brasileiros.\n"
            f"Escopo do edital: {jurisdiction.describe_for_prompt()}.\n\n"
            "PROCEDIMENTO OBRIGATÓRIO EM 2 PASSOS PARA CADA QUESTÃO:\n"
            "Passo 1 (campo 'disciplina'): Identifique qual é a DISCIPLINA REAL cobrada pela "
            "questão (ex.: 'Língua Portuguesa', 'Raciocínio Lógico/Matemática', "
            "'Tecnologia da Informação', 'Direito Administrativo', 'Licitações e Contratos', "
            "'Direito Constitucional', 'Controle Externo', 'AFO', 'Contabilidade Pública', "
            "'Administração Pública', 'Administração Geral', 'Administração Estratégica', "
            "'Comportamento Organizacional', 'Gestão de Pessoas', 'Legislação Institucional').\n"
            "Passo 2 (campo 'axis'): Compare a 'disciplina' identificada com os eixos numerados "
            "deste edital:\n"
            "- Retorne 0 (NENHUM) OBRIGATORIAMENTE se a disciplina real NÃO corresponder "
            "diretamente a nenhum eixo listado. Exemplos:\n"
            "  * Gramática, concordância, vírgulas, crase, voz ativa/passiva, reescrita ou "
            "interpretação de texto = 'Língua Portuguesa' -> retorne 0 se não houver eixo de "
            "Língua Portuguesa.\n"
            "  * Programação, redes, WiFi, bancos de dados, IA, Copilot, engenharia de software = "
            "'Tecnologia da Informação' -> retorne 0 se não houver eixo de TI.\n"
            "  * Lógica proposicional, argumentos dedutivos, matemática = "
            "'Raciocínio Lógico/Matemática' -> retorne 0 se não houver eixo de Matemática/RLM.\n"
            "  * Direito Administrativo geral, Direito Constitucional, AFO, Administração Pública "
            "ou Gestão de Pessoas NÃO são 'Legislação Institucional' nem 'Governança de TI' -> "
            "retorne 0 se o edital não tiver o eixo específico correspondente.\n"
            "  * NUNCA chute o eixo 1 nem force uma questão em um eixo apenas 'parecido'.\n"
            "- Para [LOCAL_EXCLUSIVO], retorne 0 se cobrar norma interna, regimento, estatuto ou "
            "lei estadual de OUTRO órgão/estado (TRT, TJ, TRF, STJ, CNJ, TCE de outro estado) OU "
            "se cobrar apenas doutrina geral de Direito Administrativo sem citar a legislação "
            "específica do órgão.\n"
            "- Para [FAMILIA_INSTITUCIONAL], aceite outros Tribunais de Contas APENAS se cobrarem "
            "regras gerais (CF/88, NBASP/ISSAI, auditoria) sem lei específica de outro estado.\n\n"
            'Responda APENAS JSON válido: '
            '{"results": [{"uid": "...", "disciplina": "...", "axis": 0}]}.'
        )
        user_msg = (
            f"Edital: {notice_title}\n"
            "EIXOS PERMITIDOS:\n"
            "0 = NENHUM (disciplina ausente neste edital ou jurisdição incompatível)\n"
            f"{axes_lines}\n\n"
            f"Questões para classificar:\n{json.dumps(items_payload, ensure_ascii=False)}"
        )
        parsed = self._gateway.complete_json(
            profile=profile,
            system_prompt=system_msg,
            user_prompt=user_msg,
            max_tokens=1200,
        )
        return self._resolve_classification_payload(parsed, questions, idx_to_id, valid_ids)

    def _classify_stage2_subtopics(
        self,
        *,
        profile: LlmProfile,
        notice_title: str,
        jurisdiction: NoticeJurisdictionProfile,
        axis_by_id: dict[str, _AxisSpec],
        stage1_map: dict[str, str | None],
        questions: list[ExtractedQuestion],
    ) -> dict[str, str | None]:
        final_map: dict[str, str | None] = dict(stage1_map)
        by_axis: dict[str, list[ExtractedQuestion]] = {}
        for q in questions:
            aid = stage1_map.get(q.uid)
            if not aid or aid not in axis_by_id:
                continue
            ax = axis_by_id[aid]
            if len(ax.children) == 1:
                final_map[q.uid] = ax.children[0].id
            elif len(ax.children) >= 2:
                by_axis.setdefault(aid, []).append(q)

        for aid, ax_qs in by_axis.items():
            ax = axis_by_id[aid]
            has_local = ax.scope == "LOCAL_EXCLUSIVO" or any(
                c.scope == "LOCAL_EXCLUSIVO" for c in ax.children
            )
            idx_to_sub = {idx: sub.id for idx, sub in enumerate(ax.children, start=1)}
            valid_sub_ids = set(idx_to_sub.values())
            sub_lines = "\n".join(
                f"{idx} = [{sub.scope}] {sub.title}"
                for idx, sub in enumerate(ax.children, start=1)
            )
            items_payload = _build_question_payload(ax_qs)
            if has_local:
                rule_zero = (
                    "Escolha o número do SUBTÓPICO mais específico que corresponde diretamente ao "
                    "assunto da questão, ou 0 se a questão cobrar norma/lei de outro órgão/estado "
                    "ou doutrina geral sem relação com os subtópicos [LOCAL_EXCLUSIVO] abaixo.\n"
                )
                sub_header = f"0 = NENHUM (fora do escopo/jurisdição deste eixo)\n{sub_lines}"
            else:
                rule_zero = (
                    "Escolha SEMPRE o número (1 a N) do SUBTÓPICO mais específico que melhor "
                    "corresponde ao assunto principal da questão dentro deste eixo.\n"
                )
                sub_header = sub_lines
            system_msg = (
                "Você é um classificador de subtópicos de edital de concurso público.\n"
                f"Edital: {notice_title} ({jurisdiction.describe_for_prompt()}).\n"
                f"Eixo selecionado: {ax.title}.\n"
                f"{rule_zero}"
                'Responda APENAS JSON válido: {"results": [{"uid": "...", "axis": 1}]}.'
            )
            user_msg = (
                f"{sub_header}\n\n"
                f"Questões:\n{json.dumps(items_payload, ensure_ascii=False)}"
            )
            parsed = self._gateway.complete_json(
                profile=profile,
                system_prompt=system_msg,
                user_prompt=user_msg,
                max_tokens=1000,
            )
            sub_map = self._resolve_classification_payload(
                parsed, ax_qs, idx_to_sub, valid_sub_ids
            )
            for uid, sub_id in sub_map.items():
                if sub_id is not None:
                    final_map[uid] = sub_id
                elif has_local:
                    final_map[uid] = None
                else:
                    final_map[uid] = aid
        return final_map

    @staticmethod
    def _resolve_classification_payload(
        parsed: dict[str, Any] | list[Any] | None,
        questions: list[ExtractedQuestion],
        idx_to_id: dict[int, str],
        valid_ids: set[str],
    ) -> dict[str, str | None]:
        resolved: dict[str, str | None] = {q.uid: None for q in questions}
        if not isinstance(parsed, dict):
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
