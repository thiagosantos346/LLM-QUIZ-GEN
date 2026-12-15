# SPDX-License-Identifier: AGPL-3.0-only
"""AI-driven exam discovery service integrating syllabus gap analysis, LLM planning, and PCI MCP."""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Literal

from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.application.use_cases.document_vault_use_cases import UploadDocumentsUseCase
from src.domain import (
    DiscoveredExam,
    IDocumentVaultRepository,
    IExamDiscoveryMcpPort,
    ILlmJsonGatewayPort,
    LlmProfile,
    PipelineRole,
)
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.persistence.sqlite_app_state_repository import SqlitePublicNoticeRepository

logger = logging.getLogger(__name__)

DiscoveryMode = Literal["fill_gaps", "enrich", "custom"]
TopicCoverageStatus = Literal["GAP", "LOW", "COVERED"]

_QUERY_PLANNER_SYSTEM = (
    "Você é um estrategista especialista em concursos públicos brasileiros e na ferramenta "
    "`pesquisar_provas` do servidor MCP da PCI Concursos. "
    "A busca da PCI é booleana por título do cargo, órgão e banca "
    "(ex.: 'FGV Analista Controle Externo', 'FCC Analista Tecnologia da Informacao', "
    "'FGV TCE GO', 'CEBRASPE Auditor Controle Externo', 'FGV Analista Judiciario Administrativa'). "
    "NÃO coloque nomes longos de subtópicos ou artigos de lei na query "
    "(a PCI retornará 0 resultados). "
    "Gere de 4 a 7 consultas curtas (2 a 5 palavras cada) que tragam provas reais cujas matérias "
    "cubram as lacunas indicadas do edital. "
    'Responda EXCLUSIVAMENTE em JSON válido: {"queries": ["...", "..."]}.'
)

_EXAM_RANKER_SYSTEM = (
    "Você é um curador especialista em concursos públicos brasileiros. "
    "Receberá o título do edital-alvo, os tópicos com lacuna ou baixa cobertura e uma lista "
    "de provas reais encontradas no MCP da PCI Concursos. "
    "Avalie cada prova e selecione as mais relevantes para cobrir essas lacunas "
    "(ou enriquecer o edital). "
    "Atribua uma nota de 0 a 100 (relevance_score), explique em 1 frase objetiva em português "
    "por que a prova ajuda (relevance_reason), e liste de 1 a 3 títulos exatos dos tópicos-alvo "
    "que ela provavelmente cobre (target_topics). "
    "Responda EXCLUSIVAMENTE em JSON válido: "
    '{"rankings": [{"slug": "...", "relevance_score": 92, '
    '"relevance_reason": "...", "target_topics": ["..."]}]}.'
)


@dataclass(frozen=True)
class TopicGapInfo:
    topic_id: str
    title: str
    parent_title: str | None
    question_count: int
    status: TopicCoverageStatus

    def to_dict(self) -> dict[str, Any]:
        return {
            "topic_id": self.topic_id,
            "title": self.title,
            "parent_title": self.parent_title,
            "question_count": self.question_count,
            "status": self.status,
        }


class ExamDiscoveryService:
    """Analyzes syllabus gaps, plans MCP queries with LLM, ranks exams, and imports PDFs."""

    def __init__(
        self,
        *,
        mcp_port: IExamDiscoveryMcpPort,
        notices_repo: SqlitePublicNoticeRepository,
        role_router: RoleBasedLlmRouter,
        vault_repo: IDocumentVaultRepository,
        upload_documents: UploadDocumentsUseCase,
        llm_gateway: ILlmJsonGatewayPort | None = None,
    ) -> None:
        self._mcp = mcp_port
        self._notices = notices_repo
        self._router = role_router
        self._vault_repo = vault_repo
        self._upload_documents = upload_documents
        self._llm: ILlmJsonGatewayPort = llm_gateway or LlmJsonGateway()

    def analyze_notice_gaps(
        self,
        notice_id: str,
        *,
        min_questions_per_topic: int = 5,
    ) -> dict[str, Any]:
        """Compute question counts per root axis and leaf subtopic for a PublicNotice."""
        notice = self._notices.get_by_id(notice_id)
        if notice is None:
            raise ValueError(f"Edital '{notice_id}' não encontrado.")

        nodes = list(notice.get("extracted_nodes") or [])
        classifications = self._notices.get_classifications(notice_id)
        counts: Counter[str] = Counter(
            topic_id for topic_id in classifications.values() if topic_id
        )

        # Aggregate child counts onto parent axes as well
        axis_totals: dict[str, int] = {}
        topics: list[TopicGapInfo] = []

        for root in nodes:
            root_id = str(root.get("id") or "")
            root_title = str(root.get("title") or "")
            children = list(root.get("children") or [])
            direct = counts.get(root_id, 0)
            child_sum = sum(counts.get(str(ch.get("id") or ""), 0) for ch in children)
            root_total = direct + child_sum
            axis_totals[root_id] = root_total

            if children:
                for ch in children:
                    cid = str(ch.get("id") or "")
                    ctitle = str(ch.get("title") or "")
                    q_cnt = counts.get(cid, 0)
                    status = self._coverage_status(q_cnt, min_questions_per_topic)
                    topics.append(
                        TopicGapInfo(
                            topic_id=cid,
                            title=ctitle,
                            parent_title=root_title,
                            question_count=q_cnt,
                            status=status,
                        )
                    )
            else:
                status = self._coverage_status(root_total, min_questions_per_topic)
                topics.append(
                    TopicGapInfo(
                        topic_id=root_id,
                        title=root_title,
                        parent_title=None,
                        question_count=root_total,
                        status=status,
                    )
                )

        # Sort gaps first (0q -> low -> covered)
        order_rank = {"GAP": 0, "LOW": 1, "COVERED": 2}
        topics.sort(key=lambda t: (order_rank[t.status], t.question_count, t.title.lower()))

        gap_count = sum(1 for t in topics if t.status == "GAP")
        low_count = sum(1 for t in topics if t.status == "LOW")
        covered_count = sum(1 for t in topics if t.status == "COVERED")

        return {
            "notice_id": notice_id,
            "notice_title": str(notice.get("title") or ""),
            "total_topics": len(topics),
            "gap_count": gap_count,
            "low_count": low_count,
            "covered_count": covered_count,
            "min_questions_per_topic": min_questions_per_topic,
            "topics": [t.to_dict() for t in topics],
        }

    def iter_discover_exams(
        self,
        *,
        notice_id: str,
        mode: DiscoveryMode = "fill_gaps",
        selected_topic_ids: list[str] | None = None,
        preferred_boards: list[str] | None = None,
        custom_query: str | None = None,
        min_questions_per_topic: int = 5,
        max_results: int = 25,
    ) -> Iterator[dict[str, Any]]:
        """Stream live NDJSON progress while discovering & ranking exams via LLM + PCI MCP."""
        yield {
            "event": "progress",
            "percent": 8,
            "stage": "Analisando lacunas e cobertura atual do edital…",
        }
        gap_report = self.analyze_notice_gaps(
            notice_id, min_questions_per_topic=min_questions_per_topic
        )
        notice_title = gap_report["notice_title"]
        all_topics: list[dict[str, Any]] = gap_report["topics"]

        target_topics = self._select_target_topics(
            all_topics=all_topics,
            mode=mode,
            selected_topic_ids=selected_topic_ids,
        )
        boards = [b.strip().upper() for b in (preferred_boards or []) if b.strip()]

        yield {
            "event": "progress",
            "percent": 20,
            "stage": "Planejando consultas estratégicas com IA para o MCP da PCI Concursos…",
        }
        profile = self._resolve_profile()
        queries = self._plan_queries_with_llm(
            profile=profile,
            notice_title=notice_title,
            target_topics=target_topics,
            boards=boards,
            mode=mode,
            custom_query=custom_query,
        )

        # Execute MCP queries one by one, emitting granular percentage updates (25% -> 75%)
        discovered_by_slug: dict[str, DiscoveredExam] = {}
        total_q = max(1, len(queries))
        for idx, query in enumerate(queries, start=1):
            pct = 25 + int((idx - 1) / total_q * 50)
            yield {
                "event": "progress",
                "percent": pct,
                "stage": f"Consultando MCP PCI ({idx}/{total_q}): {query}",
            }
            hits = self._mcp.search_exams(query)
            for exam in hits:
                if exam.slug not in discovered_by_slug:
                    discovered_by_slug[exam.slug] = exam

        raw_candidates = list(discovered_by_slug.values())
        yield {
            "event": "progress",
            "percent": 78,
            "stage": (
                f"{len(raw_candidates)} prova(s) encontrada(s) no MCP. "
                "Ranqueando aderência às lacunas com IA…"
            ),
        }

        vault_filenames = [d.filename.lower() for d in self._vault_repo.list_documents()]
        ranked = self._rank_exams_with_llm(
            profile=profile,
            notice_title=notice_title,
            target_topics=target_topics,
            boards=boards,
            candidates=raw_candidates,
            vault_filenames=vault_filenames,
            max_results=max_results,
        )

        yield {
            "event": "done",
            "percent": 100,
            "stage": f"Busca concluída: {len(ranked)} prova(s) recomendada(s).",
            "notice_id": notice_id,
            "notice_title": notice_title,
            "mode": mode,
            "queries_executed": queries,
            "target_topics": target_topics,
            "gap_summary": {
                "total_topics": gap_report["total_topics"],
                "gap_count": gap_report["gap_count"],
                "low_count": gap_report["low_count"],
                "covered_count": gap_report["covered_count"],
            },
            "candidates": ranked,
            "model_used": profile.model_id if profile else None,
        }

    def discover_exams(
        self,
        *,
        notice_id: str,
        mode: DiscoveryMode = "fill_gaps",
        selected_topic_ids: list[str] | None = None,
        preferred_boards: list[str] | None = None,
        custom_query: str | None = None,
        min_questions_per_topic: int = 5,
        max_results: int = 25,
    ) -> dict[str, Any]:
        """Non-streaming wrapper returning the final discovery result."""
        last_done: dict[str, Any] = {}
        for evt in self.iter_discover_exams(
            notice_id=notice_id,
            mode=mode,
            selected_topic_ids=selected_topic_ids,
            preferred_boards=preferred_boards,
            custom_query=custom_query,
            min_questions_per_topic=min_questions_per_topic,
            max_results=max_results,
        ):
            if evt.get("event") == "done":
                last_done = evt
        return last_done

    def import_exam_to_vault(self, exam: DiscoveredExam) -> dict[str, Any]:
        """Attempt direct HTTP download of PDFs and ingest into the Document Vault."""
        dl = self._mcp.download_exam_pdfs(exam)
        if not dl.files:
            return {
                "status": "antibot_blocked" if dl.blocked_by_antibot else "no_pdfs_found",
                "blocked_by_antibot": dl.blocked_by_antibot,
                "imported_count": 0,
                "documents": [],
                "page_url": exam.page_url,
                "detail": dl.detail,
            }

        payload = [(f.filename, f.content) for f in dl.files]
        docs = self._upload_documents.execute(payload)
        return {
            "status": "imported",
            "blocked_by_antibot": False,
            "imported_count": len(docs),
            "documents": [
                {
                    "id": d.id,
                    "filename": d.filename,
                    "detected_kind": d.detected_kind,
                    "page_count": d.page_count,
                }
                for d in docs
            ],
            "page_url": exam.page_url,
            "detail": f"{len(docs)} PDF(s) importado(s) para o Cofre de PDFs.",
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _coverage_status(count: int, min_required: int) -> TopicCoverageStatus:
        if count <= 0:
            return "GAP"
        if count < min_required:
            return "LOW"
        return "COVERED"

    @staticmethod
    def _select_target_topics(
        *,
        all_topics: list[dict[str, Any]],
        mode: DiscoveryMode,
        selected_topic_ids: list[str] | None,
    ) -> list[dict[str, Any]]:
        if selected_topic_ids:
            wanted = set(selected_topic_ids)
            chosen = [t for t in all_topics if t["topic_id"] in wanted]
            if chosen:
                return chosen
        if mode == "fill_gaps":
            gaps = [t for t in all_topics if t["status"] in ("GAP", "LOW")]
            return gaps[:20] if gaps else all_topics[:15]
        return all_topics[:20]

    def _resolve_profile(self) -> LlmProfile | None:
        return self._router.resolve_profile(PipelineRole.GENERATION)

    def _plan_queries_with_llm(
        self,
        *,
        profile: LlmProfile | None,
        notice_title: str,
        target_topics: list[dict[str, Any]],
        boards: list[str],
        mode: DiscoveryMode,
        custom_query: str | None,
    ) -> list[str]:
        if custom_query and custom_query.strip() and mode == "custom":
            base_custom = [custom_query.strip()]
            if profile is None:
                return base_custom
            # Let LLM expand the user's custom intent into 2-4 complementary PCI queries
            user_prompt = (
                f"Edital: {notice_title}\n"
                f"Bancas preferidas: {', '.join(boards) if boards else 'FGV, FCC, CEBRASPE'}\n"
                f"Tema/pedido do usuário: {custom_query.strip()}\n"
                "Gere de 3 a 5 consultas curtas para `pesquisar_provas` na PCI Concursos."
            )
            try:
                parsed = self._llm.complete_json(
                    profile=profile,
                    system_prompt=_QUERY_PLANNER_SYSTEM,
                    user_prompt=user_prompt,
                    max_tokens=400,
                    timeout_seconds=45.0,
                )
                planned = self._extract_queries_list(parsed)
                merged = list(dict.fromkeys([*base_custom, *planned]))
                return merged[:6]
            except Exception as exc:
                logger.warning("LLM custom query expansion failed, using raw query: %s", exc)
                return base_custom

        if profile is not None:
            topic_lines = "\n".join(
                f"- {t['parent_title'] + ' > ' if t.get('parent_title') else ''}{t['title']} "
                f"({t['question_count']} questões)"
                for t in target_topics[:18]
            )
            goal = (
                "Cobrir tópicos com LACUNA (0 ou poucas questões)"
                if mode == "fill_gaps"
                else "Enriquecer o banco com provas recentes e variadas do edital"
            )
            user_prompt = (
                f"Edital-alvo: {notice_title}\n"
                f"Objetivo: {goal}\n"
                f"Bancas preferidas: {', '.join(boards) if boards else 'FGV, FCC, CEBRASPE'}\n"
                f"Tópicos prioritários:\n{topic_lines}\n"
                "Gere de 4 a 6 consultas curtas para `pesquisar_provas` na PCI Concursos."
            )
            try:
                parsed = self._llm.complete_json(
                    profile=profile,
                    system_prompt=_QUERY_PLANNER_SYSTEM,
                    user_prompt=user_prompt,
                    max_tokens=450,
                    timeout_seconds=45.0,
                )
                planned = self._extract_queries_list(parsed)
                if planned:
                    return planned[:7]
            except Exception as exc:
                logger.warning("LLM query planning failed, using fallback queries: %s", exc)

        # Minimal fallback only when no LLM profile is configured/reachable
        return self._fallback_queries(notice_title, boards)

    @staticmethod
    def _extract_queries_list(parsed: dict[str, Any] | list[Any] | None) -> list[str]:
        if not isinstance(parsed, dict):
            return []
        raw = parsed.get("queries")
        if not isinstance(raw, list):
            return []
        out: list[str] = []
        for q in raw:
            if isinstance(q, str):
                cleaned = re.sub(r"\s+", " ", q).strip()
                if 3 <= len(cleaned) <= 80 and cleaned not in out:
                    out.append(cleaned)
        return out

    @staticmethod
    def _fallback_queries(notice_title: str, boards: list[str]) -> list[str]:
        effective_boards = boards or ["FGV", "FCC", "CEBRASPE"]
        title_clean = re.sub(r"[^a-zA-Z0-9À-ÿ\s]", " ", notice_title)
        title_clean = re.sub(r"\s+", " ", title_clean).strip()
        queries: list[str] = []
        if title_clean:
            queries.append(title_clean[:50])
        for b in effective_boards[:3]:
            queries.append(f"{b} Analista Controle Externo")
        return list(dict.fromkeys(queries))[:5]

    def _rank_exams_with_llm(
        self,
        *,
        profile: LlmProfile | None,
        notice_title: str,
        target_topics: list[dict[str, Any]],
        boards: list[str],
        candidates: list[DiscoveredExam],
        vault_filenames: list[str],
        max_results: int,
    ) -> list[dict[str, Any]]:
        if not candidates:
            return []

        # Pre-sort newest first and cap prompt size so local LLMs stay fast & accurate
        ordered = sorted(
            candidates,
            key=lambda e: (
                1 if (boards and e.board.upper() in boards) else 0,
                e.year or 0,
            ),
            reverse=True,
        )
        shortlist = ordered[:30]
        by_slug = {e.slug: e for e in shortlist}

        rankings_map: dict[str, dict[str, Any]] = {}
        if profile is not None:
            topic_summary = ", ".join(t["title"] for t in target_topics[:15])
            exam_lines = "\n".join(
                f"- slug={e.slug} | cargo={e.title} | orgao={e.organization} | "
                f"banca={e.board} | ano={e.year or 'N/A'}"
                for e in shortlist
            )
            boards_label = ", ".join(boards) if boards else "Qualquer banca compatível"
            user_prompt = (
                f"Edital-alvo: {notice_title}\n"
                f"Bancas preferidas: {boards_label}\n"
                f"Tópicos prioritários para cobrir: {topic_summary}\n\n"
                f"Provas encontradas na PCI Concursos:\n{exam_lines}\n\n"
                "Ranqueie as provas mais úteis para cobrir essas lacunas."
            )
            try:
                parsed = self._llm.complete_json(
                    profile=profile,
                    system_prompt=_EXAM_RANKER_SYSTEM,
                    user_prompt=user_prompt,
                    max_tokens=1400,
                    timeout_seconds=75.0,
                )
            except Exception as exc:
                logger.warning("LLM exam ranking failed, using default scoring: %s", exc)
                parsed = None
            if isinstance(parsed, dict) and isinstance(parsed.get("rankings"), list):
                for item in parsed["rankings"]:
                    if not isinstance(item, dict):
                        continue
                    slug = str(item.get("slug") or "").strip()
                    if slug in by_slug:
                        score = int(max(0, min(100, int(item.get("relevance_score") or 50))))
                        reason = str(item.get("relevance_reason") or "").strip()
                        raw_topics = item.get("target_topics")
                        t_list = (
                            [str(x).strip() for x in raw_topics if str(x).strip()][:3]
                            if isinstance(raw_topics, list)
                            else []
                        )
                        rankings_map[slug] = {
                            "relevance_score": score,
                            "relevance_reason": reason,
                            "target_topics": t_list,
                        }

        enriched: list[dict[str, Any]] = []
        for exam in shortlist:
            rank = rankings_map.get(exam.slug)
            score = rank["relevance_score"] if rank else self._default_score(exam, boards)
            fallback_reason = (
                f"Prova {exam.board or 'oficial'} ({exam.year or 'recente'}) "
                "compatível com o perfil do edital."
            )
            reason = (
                rank["relevance_reason"]
                if (rank and rank["relevance_reason"])
                else fallback_reason
            )
            t_topics = rank["target_topics"] if rank else []
            already_in_vault = any(
                exam.slug[:40].lower() in fname for fname in vault_filenames
            )
            enriched.append(
                {
                    "external_id": exam.external_id,
                    "slug": exam.slug,
                    "title": exam.title,
                    "organization": exam.organization,
                    "year": exam.year,
                    "board": exam.board,
                    "page_url": exam.page_url,
                    "relevance_score": score,
                    "relevance_reason": reason,
                    "target_topics": t_topics,
                    "already_in_vault": already_in_vault,
                }
            )

        enriched.sort(
            key=lambda x: (
                0 if x["already_in_vault"] else 1,
                int(x["relevance_score"]),
                int(x["year"] or 0),
            ),
            reverse=True,
        )
        return enriched[:max_results]

    @staticmethod
    def _default_score(exam: DiscoveredExam, boards: list[str]) -> int:
        score = 60
        if boards and exam.board.upper() in boards:
            score += 18
        if exam.year and exam.year >= 2023:
            score += 12
        elif exam.year and exam.year >= 2020:
            score += 6
        return min(95, score)
