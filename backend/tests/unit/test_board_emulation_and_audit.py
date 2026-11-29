# SPDX-License-Identifier: AGPL-3.0-only
"""Unit tests for board style emulation (anti-contamination) and QualityAuditChain."""

from __future__ import annotations

from pathlib import Path

from src.application.audit.quality_chain import QualityAuditChain
from src.application.strategies.board_emulation import BoardEmulationRegistry
from src.domain import (
    AlternativeMap,
    BlindSolveAssessment,
    BoardMetadata,
    DistractorDiagnostic,
    ExtractedQuestion,
    GeneratedQuestionDraft,
    IStructuredLlmPort,
    LatexText,
    LlmProfile,
)
from src.infrastructure.persistence.sqlite_repositories import SqliteQuestionRepository


class _StubAuditLlm(IStructuredLlmPort):
    def __init__(self, *, blind_pass: bool = True) -> None:
        self.rebalanced_called = False
        self._blind_pass = blind_pass

    def generate_questions(self, **kwargs: object) -> list[GeneratedQuestionDraft]:
        return []

    def rebalance_alternatives(
        self,
        draft: GeneratedQuestionDraft,
        profile: LlmProfile | None = None,
    ) -> AlternativeMap:
        self.rebalanced_called = True
        return AlternativeMap.from_mapping(
            {
                "A": "Alternativa A com tamanho técnico equilibrado.",
                "B": "Alternativa B com tamanho técnico equilibrado.",
                "C": "Alternativa C com tamanho técnico equilibrado.",
            }
        )

    def regenerate_weak_distractors(
        self,
        draft: GeneratedQuestionDraft,
        weak_letters: tuple[str, ...],
        profile: LlmProfile | None = None,
    ) -> GeneratedQuestionDraft:
        return draft

    def blind_solve(
        self,
        stem: str,
        alternatives: dict[str, str],
        correct_option: str,
        profile: LlmProfile | None = None,
    ) -> BlindSolveAssessment:
        return BlindSolveAssessment(
            passed=self._blind_pass,
            notes="Sem pistas gramaticais." if self._blind_pass else "Gabarito óbvio.",
        )


def test_few_shot_selects_same_board_from_different_topics(tmp_path: Path) -> None:
    repo = SqliteQuestionRepository(tmp_path / "fewshot.db")
    q_same_topic = ExtractedQuestion(
        uid="fcc-lgpd",
        exam_uid="e1",
        original_number=1,
        metadata=BoardMetadata(board="FCC", year=2025),
        associated_text=None,
        statement=LatexText("A LGPD exige privacy by design e minimização de dados."),
        alternatives=AlternativeMap.from_mapping({"A": "Sim", "B": "Não"}),
        answer="A",
        status="valida",
    )
    q_other_topic = ExtractedQuestion(
        uid="fcc-sql",
        exam_uid="e1",
        original_number=2,
        metadata=BoardMetadata(board="FCC", year=2024),
        associated_text=None,
        statement=LatexText("No PostgreSQL, a propriedade ACID de durabilidade garante:"),
        alternatives=AlternativeMap.from_mapping({"A": "WAL", "B": "Lock"}),
        answer="A",
        status="valida",
    )
    q_other_board = ExtractedQuestion(
        uid="fgv-sql",
        exam_uid="e2",
        original_number=1,
        metadata=BoardMetadata(board="FGV", year=2024),
        associated_text=None,
        statement=LatexText("Em redes TCP/IP, o protocolo DNS resolve nomes."),
        alternatives=AlternativeMap.from_mapping({"A": "DNS", "B": "DHCP"}),
        answer="A",
        status="valida",
    )
    repo.save_many([q_same_topic, q_other_topic, q_other_board])

    strategy = BoardEmulationRegistry().get("FCC")
    examples = strategy.select_style_few_shots(repo, target_topic="LGPD privacy by design")
    assert len(examples) == 1
    assert "PostgreSQL" in examples[0]
    assert "LGPD" not in examples[0]
    assert "TCP/IP" not in examples[0]


def test_length_bias_triggers_auto_balance_and_passes_audit() -> None:
    llm = _StubAuditLlm(blind_pass=True)
    draft = GeneratedQuestionDraft(
        id="d-1",
        board="FCC",
        bloom_level="aplicar",
        topic="LGPD",
        stem=LatexText("Sobre a LGPD, assinale a correta:"),
        alternatives=AlternativeMap.from_mapping(
            {
                "A": "Curta.",
                "B": (
                    "Alternativa correta extremamente detalhada e muito mais longa "
                    "que todas as outras opções da questão."
                ),
                "C": "Curta 2.",
            }
        ),
        correct_option="B",
        evidence_quote="A LGPD prevê privacy by design e minimização de dados.",
        distractor_diagnostics=(
            DistractorDiagnostic("A", "conceito_correlato", "Erro A"),
            DistractorDiagnostic("C", "extrapolacao", "Erro C"),
        ),
        source_chunks=("Art. 46. A LGPD prevê privacy by design e minimização de dados.",),
    )

    audited = QualityAuditChain(llm).run(draft)
    assert llm.rebalanced_called is True
    assert audited.audit_report is not None
    assert audited.audit_report.approved is True
    assert audited.audit_report.length_bias_detected is False
    assert audited.audit_report.blind_solver_passed is True


def test_evidence_compliance_rejects_ungrounded_quote() -> None:
    llm = _StubAuditLlm(blind_pass=True)
    draft = GeneratedQuestionDraft(
        id="d-2",
        board="FCC",
        bloom_level="lembrar",
        topic="LGPD",
        stem=LatexText("Sobre a LGPD, assinale a correta:"),
        alternatives=AlternativeMap.from_mapping({"A": "Opção A", "B": "Opção B"}),
        correct_option="A",
        evidence_quote="Artigo 999 inventado sobre blockchain quântico.",
        distractor_diagnostics=(DistractorDiagnostic("B", "extrapolacao", "Erro"),),
        source_chunks=("A LGPD trata da proteção de dados pessoais.",),
    )

    audited = QualityAuditChain(llm).run(draft)
    assert audited.audit_report is not None
    assert audited.audit_report.evidence_valid is False
    assert audited.audit_report.approved is False
