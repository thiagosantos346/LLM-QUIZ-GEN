# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for deterministic jurisdiction & scope guard."""

from __future__ import annotations

from src.application.services.jurisdiction_scope_guard import (
    extract_notice_jurisdiction,
    infer_topic_scope,
    is_question_compatible_with_topic,
)
from src.domain import AlternativeMap, BoardMetadata, ExtractedQuestion, LatexText

_ALTS = AlternativeMap.from_mapping({"A": "1", "B": "2", "C": "3", "D": "4", "E": "5"})


def _q(uid: str, statement: str, *, organ: str | None = None) -> ExtractedQuestion:
    return ExtractedQuestion(
        uid=uid,
        exam_uid="ex-1",
        original_number=1,
        metadata=BoardMetadata(board="FGV", year=2024, organ=organ),
        associated_text=None,
        statement=LatexText(statement),
        alternatives=_ALTS,
    )


def test_extract_notice_jurisdiction_across_brazilian_organs() -> None:
    p_tcego = extract_notice_jurisdiction("TCE GO - GERAL")
    assert p_tcego.organ_code == "TCE-GO"
    assert p_tcego.state_uf == "GO"
    assert p_tcego.state_name == "goias"
    assert p_tcego.family == "tribunal_de_contas"

    p_tjsc = extract_notice_jurisdiction("Analista Administrativo TJ-SC 2026")
    assert p_tjsc.organ_code == "TJ-SC"
    assert p_tjsc.state_uf == "SC"
    assert p_tjsc.family == "judiciario_estadual"

    p_trt = extract_notice_jurisdiction("TRT 24ª Região - Analista TI")
    assert p_trt.organ_code == "TRT-24"
    assert p_trt.family == "judiciario_trabalhista"


def test_infer_topic_scope_separates_local_family_and_federal() -> None:
    profile = extract_notice_jurisdiction("TCE GO - TI")

    assert (
        infer_topic_scope(
            topic_title="Lei Complementar estadual nº 205, de 19 de maio de 2025",
            parent_title="Legislação Aplicada à Tecnologia da Informação",
            profile=profile,
        )
        == "LOCAL_EXCLUSIVO"
    )
    assert (
        infer_topic_scope(
            topic_title=(
                "Normativos e instrumentos institucionais do Tribunal de Contas do Estado de "
                "Goiás: Resolução Normativa nº 13/2016 (CETI)"
            ),
            parent_title="Legislação Aplicada à Tecnologia da Informação",
            profile=profile,
        )
        == "LOCAL_EXCLUSIVO"
    )
    assert (
        infer_topic_scope(
            topic_title=(
                "Aplicação técnica da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018)"
            ),
            parent_title="Legislação Aplicada à Tecnologia da Informação",
            profile=profile,
        )
        == "GERAL_FEDERAL"
    )
    assert (
        infer_topic_scope(
            topic_title="Prestações e tomadas de contas",
            parent_title="Noções de Controle Externo",
            profile=profile,
        )
        == "FAMILIA_INSTITUCIONAL"
    )


def test_guard_blocks_foreign_organs_and_allows_valid_tc_and_federal_questions() -> None:
    profile = extract_notice_jurisdiction("TCE GO - GERAL")

    # 1. LOCAL_EXCLUSIVO: accepts TCE-GO, blocks TRT-3, TRT-23, TCE-PA, CNJ/PDPJ
    q_tcego = _q(
        "q-tcego",
        "Segundo a Lei Orgânica do TCE-GO, compete ao Tribunal Pleno...",
        organ="TCE-GO",
    )
    q_trt3 = _q(
        "q-trt3",
        "Para os fins do Código de Ética do TRT3, NÃO se consideram presentes:",
        organ="TRT-3",
    )
    q_trt23 = _q(
        "q-trt23",
        "O exercício da Presidência de Turma não implica em inelegibilidade...",
        organ="TRT-23",
    )
    q_tcepa_local = _q(
        "q-tcepa-local",
        "XX, Deputado Estadual no âmbito da Assembleia Legislativa do Estado do Pará...",
        organ="TCE-PA",
    )
    q_pdpj = _q(
        "q-pdpj",
        "De acordo com a Resolução CNJ nº 468/2022 e a PDPJ-Br...",
        organ="TRT-3",
    )

    assert is_question_compatible_with_topic(
        question=q_tcego,
        notice_profile=profile,
        topic_scope="LOCAL_EXCLUSIVO",
        topic_title="Lei Orgânica do TCE-GO",
    )
    for bad_q in (q_trt3, q_trt23, q_tcepa_local, q_pdpj):
        assert not is_question_compatible_with_topic(
            question=bad_q,
            notice_profile=profile,
            topic_scope="LOCAL_EXCLUSIVO",
            topic_title="Lei Orgânica do TCE-GO",
        ), f"Should have rejected {bad_q.uid}"

    # 2. FAMILIA_INSTITUCIONAL: accepts general Controle Externo from TCE-PA, rejects local PA law
    q_tcepa_geral = _q(
        "q-tcepa-geral",
        (
            "De acordo com as NBASP e a Constituição Federal, a auditoria operacional do "
            "Tribunal de Contas avalia economicidade e eficiência."
        ),
        organ="TCE-PA",
    )
    assert is_question_compatible_with_topic(
        question=q_tcepa_geral,
        notice_profile=profile,
        topic_scope="FAMILIA_INSTITUCIONAL",
        topic_title="Noções de Controle Externo",
    )
    assert not is_question_compatible_with_topic(
        question=q_tcepa_local,
        notice_profile=profile,
        topic_scope="FAMILIA_INSTITUCIONAL",
        topic_title="Noções de Controle Externo",
    )

    # 3. GERAL_FEDERAL: accepts LGPD from TRT-24, still rejects Código de Ética TRT-3 & PDPJ-Br
    q_lgpd = _q(
        "q-lgpd",
        "Conforme o Art. 5º da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018)...",
        organ="TRT-24",
    )
    assert is_question_compatible_with_topic(
        question=q_lgpd,
        notice_profile=profile,
        topic_scope="GERAL_FEDERAL",
        topic_title="LGPD (Lei nº 13.709/2018)",
    )
    assert not is_question_compatible_with_topic(
        question=q_trt3,
        notice_profile=profile,
        topic_scope="GERAL_FEDERAL",
        topic_title="LGPD (Lei nº 13.709/2018)",
    )
    assert not is_question_compatible_with_topic(
        question=q_pdpj,
        notice_profile=profile,
        topic_scope="GERAL_FEDERAL",
        topic_title="LGPD (Lei nº 13.709/2018)",
    )
