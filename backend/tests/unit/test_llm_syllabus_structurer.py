# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for LLM syllabus structurer and parenthesis-safe deterministic fallback."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.application.services.llm_syllabus_structurer import (
    LlmSyllabusStructurerService,
    build_deterministic_syllabus_nodes,
    parse_raw_syllabus_blocks,
)
from src.application.services.role_based_llm_router import RoleBasedLlmRouter
from src.domain import LlmProfile
from src.infrastructure.llm.llm_json_gateway import LlmJsonGateway
from src.infrastructure.persistence.sqlite_repositories import (
    SqliteProviderRepository,
    SqliteRoleRoutingRepository,
)

_TCE_GO_PORTUGUES_RAW = "\n".join(
    [
        "CONHECIMENTOS GERAIS",
        "Língua Portuguesa",
        "Redação Oficial. Ortografia. Compreensão e interpretação de textos de gêneros",
        "variados. Relação do texto com seu contexto histórico. Denotação e conotação.",
        "Intertextualidade. Figuras de linguagem. Morfossintaxe. Sinonímia e",
        "antonímia. Pontuação. Pronomes. Concordância nominal e verbal. Redação",
        "(confronto e reconhecimento de frases corretas e incorretas; organização e",
        "reorganização de orações e períodos; equivalência e",
        "transformação de estruturas).",
    ]
)


def test_deterministic_fallback_never_breaks_words_or_parentheses() -> None:
    blocks = parse_raw_syllabus_blocks(_TCE_GO_PORTUGUES_RAW)
    assert len(blocks) == 1
    assert blocks[0][0] == "Língua Portuguesa"

    nodes = build_deterministic_syllabus_nodes(_TCE_GO_PORTUGUES_RAW, "edital-geral")
    assert len(nodes) == 1
    sub_titles = [c["title"] for c in nodes[0]["children"]]

    # Zero broken orphan fragments
    bad_fragments = (
        "variados",
        "antonímia",
        "Sinonímia e",
        "equivalência e",
        "transformação de estruturas)",
    )
    for bad in bad_fragments:
        assert bad not in sub_titles

    assert "Compreensão e interpretação de textos de gêneros variados" in sub_titles
    assert "Sinonímia e antonímia" in sub_titles
    assert any(
        t.startswith("Redação (confronto e reconhecimento")
        and t.endswith("transformação de estruturas)")
        for t in sub_titles
    )


class _FakeLlmFactory:
    def __init__(self, subtopics: list[str]) -> None:
        self._subtopics = subtopics

    def create(self, profile: LlmProfile) -> Any:
        _ = profile
        content = json.dumps({"subtopics": self._subtopics}, ensure_ascii=False)

        def _create(**_kwargs: Any) -> Any:
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=_create))
        )


def test_llm_syllabus_structurer_groups_into_clean_thematic_modules(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    profiles = SqliteProviderRepository(db_path)
    routing = SqliteRoleRoutingRepository(db_path)
    router = RoleBasedLlmRouter(profiles=profiles, routing=routing)

    profiles.save(
        LlmProfile(
            id="prof-cloud",
            name="OpenAI Compatible",
            kind="openai_compatible",
            base_url="http://localhost:1234/v1",
            api_key="test",
            model_id="gemma-4-test",
            is_active=True,
        )
    )

    expected = [
        "Compreensão, Interpretação e Tipologia Textual (gêneros, contexto e figuras)",
        "Ortografia, Acentuação, Vocabulário e Formação de Palavras (sinonímia e antonímia)",
        "Morfossintaxe, Pronomes e Sistema Verbal (flexão, vozes e correlação verbal)",
        "Sintaxe do Período, Conectivos e Pontuação (coordenação e subordinação)",
        "Concordância, Regência e Crase",
        "Redação: Reescrita, Correção Gramatical e Equivalência de Estruturas",
        "Redação Oficial",
    ]
    svc = LlmSyllabusStructurerService(
        role_router=router,
        llm_gateway=LlmJsonGateway(client_factory=_FakeLlmFactory(expected)),  # type: ignore[arg-type]
    )
    nodes, method = svc.structure_syllabus(
        notice_id="edital-geral",
        notice_title="TCE GO - GERAL",
        raw_text=_TCE_GO_PORTUGUES_RAW,
    )
    assert method == "gemma-4-test"
    assert len(nodes) == 1
    assert nodes[0]["title"] == "Língua Portuguesa"
    assert [c["title"] for c in nodes[0]["children"]] == expected

    events = list(
        svc.iter_structure_syllabus(
            notice_id="edital-geral",
            notice_title="TCE GO - GERAL",
            raw_text=_TCE_GO_PORTUGUES_RAW,
        )
    )
    percents = [e["percent"] for e in events]
    assert percents[0] == 0
    assert percents[-1] == 100
    assert events[-1]["event"] == "result"
    assert any("Língua Portuguesa" in str(e.get("stage", "")) for e in events)
