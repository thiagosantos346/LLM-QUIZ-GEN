# SPDX-License-Identifier: AGPL-3.0-only
"""Unit & API tests for Board Stylometry ('Escritor Gêmeo'), methodologies, and Question X-Ray."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.domain import (
    AlternativeMap,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
)
from src.infrastructure.persistence.sqlite_repositories import SqliteQuestionRepository
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


def _seed_fcc_ti_questions(db_path: Path) -> None:
    repo = SqliteQuestionRepository(db_path)
    questions = [
        ExtractedQuestion(
            uid=f"fcc-ti-{i}",
            exam_uid="exam-fcc-2024",
            original_number=i,
            metadata=BoardMetadata(board="FCC", year=2024, organ="TCE-GO"),
            associated_text=None,
            statement=LatexText(
                f"Considere o modelo de banco de dados relacional em TI. "
                f"Acerca de normalização e chaves ({i}), é correto afirmar que:"
            ),
            alternatives=AlternativeMap.from_mapping(
                {
                    "A": "A 3FN elimina dependências transitivas entre atributos não chave.",
                    "B": "A segunda forma normal elimina apenas atributos multivalorados simples.",
                    "C": "A primeira forma normal exige chaves estrangeiras em todas as tabelas.",
                    "D": "A quarta forma normal proíbe chaves primárias compostas no esquema.",
                    "E": "A forma normal de Boyce-Codd dispensa dependências funcionais triviais.",
                }
            ),
            answer="A",
            status="valida",
            assets=(),
            discipline="Tecnologia da Informação",
        )
        for i in range(1, 5)
    ]
    repo.save_many(questions)


def test_board_dna_profile_warns_when_empty_and_mines_when_populated(tmp_path: Path) -> None:
    db_path = tmp_path / "dna.db"
    container = build_container(
        db_path=db_path,
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    client = TestClient(create_app(container))

    # 1. Methodologies catalog
    r_m = client.get("/api/v1/board-dna/methodologies")
    assert r_m.status_code == 200
    methods = r_m.json()
    assert len(methods) >= 6
    assert any(m["id"] == "correct_first_derivation" for m in methods)

    # 2. Empty bank -> explicit warning ("tiro no escuro")
    r_empty = client.post(
        "/api/v1/board-dna/profile",
        json={"board": "FCC", "topic": "Banco de Dados", "use_llm": False},
    )
    assert r_empty.status_code == 200
    empty_data = r_empty.json()
    assert empty_data["has_sufficient_samples"] is False
    assert empty_data["warning"] is not None
    assert "tiro no escuro" in empty_data["warning"]

    # 3. Seed 4 real FCC TI questions -> warning disappears & exemplars mined
    _seed_fcc_ti_questions(db_path)
    r_pop = client.post(
        "/api/v1/board-dna/profile",
        json={"board": "FCC", "topic": "Banco de Dados normalização", "use_llm": False},
    )
    assert r_pop.status_code == 200
    pop_data = r_pop.json()
    assert pop_data["has_sufficient_samples"] is True
    assert pop_data["warning"] is None
    assert pop_data["theme_match_count"] == 4
    assert len(pop_data["exemplars"]) == 4

    # 4. Question X-Ray by UID
    r_xray = client.post(
        "/api/v1/board-dna/analyze-question",
        json={"question_uid": "fcc-ti-1"},
    )
    assert r_xray.status_code == 200
    xray = r_xray.json()
    assert xray["question_uid"] == "fcc-ti-1"
    assert xray["board"] == "FCC"
    assert len(xray["solving_strategy"]) >= 1

    # 5. Stylometric fingerprint NEVER injects raw old question texts (zero topic leakage)
    block, few_shots, meta = container.board_stylometry.build_twin_prompt_block(
        board="FCC",
        topic="Engenharia de Software Assistida por IA e Sistemas Agentivos",
    )
    assert few_shots == []
    assert "IMPRESSÃO DIGITAL DE ESCRITA" in block
    assert "REGRA DE SEPARAÇÃO ESTILO vs. CONTEÚDO" in block
    assert meta["stats"]["avg_statement_words"] > 0

