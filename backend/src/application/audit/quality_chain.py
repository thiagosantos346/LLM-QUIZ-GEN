# SPDX-License-Identifier: AGPL-3.0-only
"""Chain of Responsibility for psychometric, factual and Blind Solver quality auditing."""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace

from src.domain import (
    AuditFinding,
    AuditReport,
    GeneratedQuestionDraft,
    IStructuredLlmPort,
    LlmProfile,
)

_STOPWORDS = frozenset(
    {"para", "como", "pelo", "pela", "entre", "sobre", "suas", "seus", "com", "uma", "que"}
)
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_ABSOLUTE_TERMS = ("sempre", "nunca", "unicamente", "jamais", "exclusivamente")


def _norm_tokens(text: str) -> set[str]:
    nfd = unicodedata.normalize("NFD", text)
    ascii_lower = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()
    return {w for w in _WORD_RE.findall(ascii_lower) if w not in _STOPWORDS}


def _compute_length_metrics(draft: GeneratedQuestionDraft) -> tuple[float, bool, list[str]]:
    lengths = {k: len(v.raw.strip()) for k, v in draft.alternatives.items}
    min_len = min(lengths.values())
    max_len = max(lengths.values())
    ratio = max_len / min_len if min_len > 0 else float("inf")

    correct_len = lengths[draft.correct_option]
    distractor_lens = [v for k, v in lengths.items() if k != draft.correct_option]
    avg_distractor = sum(distractor_lens) / len(distractor_lens) if distractor_lens else 1.0

    flagged: list[str] = []
    bias = False
    if avg_distractor > 0 and correct_len > avg_distractor * 1.20:
        bias = True
    if ratio > 1.7:
        bias = True

    correct_text = draft.alternatives.to_dict()[draft.correct_option].lower()
    correct_has_abs = any(
        re.search(rf"\b{term}\b", correct_text) for term in _ABSOLUTE_TERMS
    )
    if not correct_has_abs:
        for letter, text in draft.alternatives.to_dict().items():
            if letter == draft.correct_option:
                continue
            if any(re.search(rf"\b{term}\b", text.lower()) for term in _ABSOLUTE_TERMS):
                flagged.append(letter)
    return ratio, bias, flagged


@dataclass
class AuditContext:
    draft: GeneratedQuestionDraft
    profile: LlmProfile | None = None
    evidence_valid: bool = True
    length_ratio: float = 1.0
    length_bias_detected: bool = False
    blind_solver_passed: bool = True
    blind_solver_notes: str = ""
    findings: list[AuditFinding] = field(default_factory=list)


class AuditHandler(ABC):
    def __init__(self) -> None:
        self._next: AuditHandler | None = None

    def set_next(self, handler: AuditHandler) -> AuditHandler:
        self._next = handler
        return handler

    def handle(self, ctx: AuditContext) -> AuditContext:
        self._inspect(ctx)
        if self._next is not None:
            return self._next.handle(ctx)
        return ctx

    @abstractmethod
    def _inspect(self, ctx: AuditContext) -> None: ...


class EvidenceComplianceValidator(AuditHandler):
    """Ensures `evidence_quote` is grounded in the injected theoretical source chunks."""

    def __init__(self, min_overlap: float = 0.45) -> None:
        super().__init__()
        self._min_overlap = min_overlap

    def _inspect(self, ctx: AuditContext) -> None:
        quote = ctx.draft.evidence_quote.strip()
        if not quote or not ctx.draft.source_chunks:
            ctx.evidence_valid = False
            ctx.findings.append(
                AuditFinding(
                    validator="EvidenceComplianceValidator",
                    severity="error",
                    message="Citação de evidência ausente ou sem fontes teóricas vinculadas.",
                )
            )
            return

        quote_tokens = _norm_tokens(quote)
        if not quote_tokens:
            ctx.evidence_valid = False
            ctx.findings.append(
                AuditFinding(
                    validator="EvidenceComplianceValidator",
                    severity="error",
                    message="Citação de evidência vazia após normalização.",
                )
            )
            return

        best_overlap = 0.0
        for chunk in ctx.draft.source_chunks:
            chunk_tokens = _norm_tokens(chunk)
            if not chunk_tokens:
                continue
            overlap = len(quote_tokens & chunk_tokens) / len(quote_tokens)
            best_overlap = max(best_overlap, overlap)

        if best_overlap < self._min_overlap:
            ctx.evidence_valid = False
            ctx.findings.append(
                AuditFinding(
                    validator="EvidenceComplianceValidator",
                    severity="error",
                    message=(
                        f"Evidência sem lastro suficiente nas fontes ({best_overlap:.0%} < "
                        f"{self._min_overlap:.0%})."
                    ),
                )
            )


class LengthAndCaricatureValidator(AuditHandler):
    """Flags length bias (>20% above distractor mean or ratio > 1.7) and caricature absolutes."""

    def _inspect(self, ctx: AuditContext) -> None:
        ratio, bias, caricature_letters = _compute_length_metrics(ctx.draft)
        ctx.length_ratio = round(ratio, 2)
        ctx.length_bias_detected = bias
        if bias:
            ctx.findings.append(
                AuditFinding(
                    validator="LengthAndCaricatureValidator",
                    severity="warning",
                    message=f"Viés de tamanho detectado (razão máx/mín = {ratio:.2f}).",
                )
            )
        for letter in caricature_letters:
            ctx.findings.append(
                AuditFinding(
                    validator="LengthAndCaricatureValidator",
                    severity="warning",
                    letter=letter,
                    message=f"Distrator {letter} contém termo absoluto caricato.",
                )
            )


class AutoBalanceAlternativesStep(AuditHandler):
    """Surgically rewrites alternatives to eliminate length bias when detected."""

    def __init__(self, llm: IStructuredLlmPort) -> None:
        super().__init__()
        self._llm = llm

    def _inspect(self, ctx: AuditContext) -> None:
        if not ctx.length_bias_detected:
            return
        balanced = self._llm.rebalance_alternatives(ctx.draft, ctx.profile)
        ctx.draft = replace(ctx.draft, alternatives=balanced)
        ratio, bias, _ = _compute_length_metrics(ctx.draft)
        ctx.length_ratio = round(ratio, 2)
        ctx.length_bias_detected = bias
        if not bias:
            ctx.findings = [
                f
                for f in ctx.findings
                if not (
                    f.validator == "LengthAndCaricatureValidator" and f.letter is None
                )
            ]
            ctx.findings.append(
                AuditFinding(
                    validator="AutoBalanceAlternativesStep",
                    severity="info",
                    message=f"Alternativas rebalanceadas automaticamente (razão = {ratio:.2f}).",
                )
            )


class BlindSolverValidator(AuditHandler):
    """Sends ONLY stem + alternatives (no source, no answer key) to detect giveaways/ambiguity."""

    def __init__(self, llm: IStructuredLlmPort) -> None:
        super().__init__()
        self._llm = llm

    def _inspect(self, ctx: AuditContext) -> None:
        assessment = self._llm.blind_solve(
            ctx.draft.stem.raw,
            ctx.draft.alternatives.to_dict(),
            ctx.draft.correct_option,
            ctx.profile,
        )
        ctx.blind_solver_passed = assessment.passed
        ctx.blind_solver_notes = assessment.notes
        if not assessment.passed:
            ctx.findings.append(
                AuditFinding(
                    validator="BlindSolverValidator",
                    severity="error",
                    message=f"Blind Solver reprovou o item: {assessment.notes}",
                )
            )


class QualityAuditChain:
    """Orchestrates the 4-step quality audit and attaches AuditReport to the draft."""

    def __init__(self, llm: IStructuredLlmPort) -> None:
        h1 = EvidenceComplianceValidator()
        h2 = LengthAndCaricatureValidator()
        h3 = AutoBalanceAlternativesStep(llm)
        h4 = BlindSolverValidator(llm)
        h1.set_next(h2).set_next(h3).set_next(h4)
        self._head = h1

    def run(
        self,
        draft: GeneratedQuestionDraft,
        profile: LlmProfile | None = None,
    ) -> GeneratedQuestionDraft:
        ctx = self._head.handle(AuditContext(draft=draft, profile=profile))
        has_error = any(f.severity == "error" for f in ctx.findings)
        report = AuditReport(
            approved=(not has_error and not ctx.length_bias_detected),
            evidence_valid=ctx.evidence_valid,
            length_ratio=ctx.length_ratio,
            length_bias_detected=ctx.length_bias_detected,
            blind_solver_passed=ctx.blind_solver_passed,
            blind_solver_notes=ctx.blind_solver_notes,
            findings=tuple(ctx.findings),
        )
        return replace(ctx.draft, audit_report=report)
