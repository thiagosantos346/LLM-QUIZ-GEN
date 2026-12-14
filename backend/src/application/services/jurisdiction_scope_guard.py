# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic jurisdiction, organ-family, and topic-scope guard for PublicNotice matching."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from src.domain import ExtractedQuestion

OrganFamily = Literal[
    "tribunal_de_contas",
    "judiciario_trabalhista",
    "judiciario_estadual",
    "judiciario_federal",
    "ministerio_publico",
    "executivo",
    "geral",
]

TopicScope = Literal["LOCAL_EXCLUSIVO", "FAMILIA_INSTITUCIONAL", "GERAL_FEDERAL"]

_UF_TO_STATE: dict[str, str] = {
    "AC": "acre",
    "AL": "alagoas",
    "AM": "amazonas",
    "AP": "amapa",
    "BA": "bahia",
    "CE": "ceara",
    "DF": "distrito federal",
    "ES": "espirito santo",
    "GO": "goias",
    "MA": "maranhao",
    "MG": "minas gerais",
    "MS": "mato grosso do sul",
    "MT": "mato grosso",
    "PA": "para",
    "PB": "paraiba",
    "PE": "pernambuco",
    "PI": "piaui",
    "PR": "parana",
    "RJ": "rio de janeiro",
    "RN": "rio grande do norte",
    "RO": "rondonia",
    "RR": "roraima",
    "RS": "rio grande do sul",
    "SC": "santa catarina",
    "SE": "sergipe",
    "SP": "sao paulo",
    "TO": "tocantins",
}

_STATE_TO_UF: dict[str, str] = {v: k for k, v in _UF_TO_STATE.items()}

_ORGAN_CODE_RE = re.compile(
    r"\b(TCE|TCM|TJ|TRF|TRT|TRE|MP|MPE|PGJ|PGE|SEFAZ|CGE|CGU|TCU|STJ|STF|TST|TSE|CNJ|MPU)"
    r"(?:[\s\-]*(?:DA\s+)?(\d{1,2}[ªa°]?|[A-Z]{2,3}))?\b",
    re.IGNORECASE,
)

# Phrases that strongly signal a local/internal norm of a specific organ or state
_LOCAL_NORM_RE = re.compile(
    r"\b(?:lei\s+organica|regimento\s+interno|resolucao\s+normativa|resolucao\s+administrativa|"
    r"normativos?\s+e\s+instrumentos?\s+institucionais|comite\s+estrategico|ceti|"
    r"lei\s+(?:complementar\s+)?estadual|constituicao\s+(?:do\s+)?estado|constituicao\s+estadual|"
    r"codigo\s+de\s+etica\s+d[oa]\s+(?:tce|trt|tj|trf|stj|tcm|mp)[a-z0-9\-]*|"
    r"estatuto\s+dos?\s+servidores?\s+(?:publicos?\s+)?(?:do\s+estado|estadual|civis\s+do\s+estado)|"
    r"plano\s+estrategico\s+d[oa]\s+(?:tce|trt|tj|trf|stj)[a-z0-9\-]*|"
    r"assembleia\s+legislativa\s+do\s+estado|"
    r"legislacao\s+institucional)\b",
    re.IGNORECASE,
)

_FEDERAL_EXPLICIT_RE = re.compile(
    r"\b(?:lei\s+(?:federal\s+)?n[.º°o]?\s*(?:13\.709|12\.965|9\.784|14\.133|8\.666|8\.112|"
    r"8\.429|12\.527|4\.320|101|13\.303|13\.019|14\.129|12\.846)|"
    r"lgpd|lei\s+geral\s+de\s+protecao\s+de\s+dados|marco\s+civil\s+da\s+internet|"
    r"lei\s+de\s+acesso\s+a\s+informacao|lei\s+de\s+responsabilidade\s+fiscal|lindb|"
    r"constituicao\s+(?:da\s+republica\s+)?federal|decreto\s+(?:federal\s+)?n[.º°o]?\s*1\.171)\b",
    re.IGNORECASE,
)

_FAMILIA_TC_TOPIC_RE = re.compile(
    r"\b(?:controle\s+externo|tribuna(?:l|is)\s+de\s+contas|nbasp|issai|"
    r"auditoria\s+(?:governamental|do\s+setor\s+publico|operacional|de\s+conformidade)|"
    r"tomada\s+de\s+contas|prestac(?:ao|oes)\s+de\s+contas|"
    r"fiscalizacao\s+contabil|sistema\s+de\s+controle\s+interno)\b",
    re.IGNORECASE,
)

_FOREIGN_JUDICIARY_NORM_RE = re.compile(
    r"\b(?:pdpj[\-\s]?br|plataforma\s+digital\s+do\s+poder\s+judiciario|"
    r"resolucao\s+(?:cnj|n[.º°o]?\s*468|n[.º°o]?\s*370|n[.º°o]?\s*396)|"
    r"conselho\s+nacional\s+de\s+justica|cnj|"
    r"codigo\s+de\s+etica\s+d[oa]\s+(?:trt|tj|trf|stj|tst)[a-z0-9\-]*|"
    r"regimento\s+interno\s+d[oa]\s+(?:trt|tj|trf|stj|tst|stf)[a-z0-9\-]*|"
    r"presidencia\s+de\s+turma|tribunal\s+regional\s+do\s+trabalho|"
    r"tribunal\s+de\s+justica\s+do\s+estado)\b",
    re.IGNORECASE,
)

_LAW_NUMBER_RE = re.compile(r"\b(\d{1,2}\.?\d{2,3}/\d{2,4})\b")


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn"
    )


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(text).lower()).strip()


def _infer_family_from_prefix(prefix: str) -> OrganFamily:
    p = prefix.upper()
    if p in ("TCE", "TCM", "TCU"):
        return "tribunal_de_contas"
    if p in ("TRT", "TST"):
        return "judiciario_trabalhista"
    if p == "TJ":
        return "judiciario_estadual"
    if p in ("TRF", "STJ", "STF", "TSE", "CNJ"):
        return "judiciario_federal"
    if p in ("MP", "MPE", "MPU", "PGJ"):
        return "ministerio_publico"
    if p in ("SEFAZ", "CGE", "CGU", "PGE"):
        return "executivo"
    return "geral"


def _normalize_organ_token(prefix: str, suffix: str | None) -> tuple[str, str | None]:
    p = prefix.upper()
    if p in ("TCU", "STJ", "STF", "TST", "TSE", "CNJ", "CGU", "MPU"):
        return p, None
    if not suffix:
        return p, None
    s = re.sub(r"[ªa°]", "", suffix.upper()).strip()
    if p in ("TCE", "TCM", "TJ", "TRE", "MPE", "PGE", "SEFAZ", "CGE"):
        if s == "DFT":
            return "TJ-DFT", "DF"
        if s in _UF_TO_STATE:
            return f"{p}-{s}", s
    if p in ("TRT", "TRF") and s.isdigit():
        return f"{p}-{int(s)}", None
    return p, None


@dataclass(frozen=True)
class NoticeJurisdictionProfile:
    """Inferred target organ, state/UF, and institutional family of a PublicNotice."""

    organ_code: str | None
    state_uf: str | None
    state_name: str | None
    family: OrganFamily

    def describe_for_prompt(self) -> str:
        parts: list[str] = []
        if self.organ_code:
            parts.append(f"Órgão-alvo: {self.organ_code}")
        if self.state_uf and self.state_name:
            parts.append(f"UF/Estado: {self.state_uf} ({self.state_name.title()})")
        if self.family != "geral":
            parts.append(f"Família institucional: {self.family.replace('_', ' ')}")
        return " | ".join(parts) if parts else "Escopo geral (sem órgão específico)"


def extract_notice_jurisdiction(title: str, raw_text: str = "") -> NoticeJurisdictionProfile:
    """Deterministically infers organ, UF, and institutional family from a notice's title/text."""
    # Prioritize title first, then the opening snippet of raw_text
    for blob in (title, f"{title}\n{raw_text[:2500]}"):
        norm_blob = _norm(blob)
        for m in _ORGAN_CODE_RE.finditer(blob):
            code, uf = _normalize_organ_token(m.group(1), m.group(2))
            fam = _infer_family_from_prefix(m.group(1))
            if "-" in code or code in ("TCU", "STJ", "STF", "TST", "TSE", "CNJ", "CGU", "MPU"):
                st_name = _UF_TO_STATE.get(uf) if uf else None
                return NoticeJurisdictionProfile(
                    organ_code=code,
                    state_uf=uf,
                    state_name=st_name,
                    family=fam,
                )
        # Fallback: full written name like "Tribunal de Contas do Estado de Goiás"
        m_tce = re.search(
            r"tribunal\s+de\s+contas\s+do\s+estado\s+d[eo]\s+([a-z\s]{3,25})", norm_blob
        )
        if m_tce:
            cand = m_tce.group(1).strip()
            for st_name, uf in _STATE_TO_UF.items():
                if cand.startswith(st_name):
                    return NoticeJurisdictionProfile(
                        organ_code=f"TCE-{uf}",
                        state_uf=uf,
                        state_name=st_name,
                        family="tribunal_de_contas",
                    )

    return NoticeJurisdictionProfile(
        organ_code=None, state_uf=None, state_name=None, family="geral"
    )


def infer_topic_scope(
    *,
    topic_title: str,
    parent_title: str | None,
    profile: NoticeJurisdictionProfile,
) -> TopicScope:
    """Classifies a syllabus node as LOCAL_EXCLUSIVO, FAMILIA_INSTITUCIONAL, or GERAL_FEDERAL."""
    norm_topic = _norm(topic_title)
    norm_parent = _norm(parent_title or "")

    # 1. Explicit federal law in the subtopic title always wins as GERAL_FEDERAL
    #    (unless the same subtopic also cites the target state/organ explicitly)
    mentions_target = False
    if profile.organ_code and _norm(profile.organ_code).replace("-", " ") in norm_topic.replace(
        "-", " "
    ):
        mentions_target = True
    if profile.state_name and re.search(rf"\b{re.escape(profile.state_name)}\b", norm_topic):
        mentions_target = True

    if _FEDERAL_EXPLICIT_RE.search(norm_topic) and not mentions_target:
        return "GERAL_FEDERAL"

    # 2. Local/institutional norm in the subtopic itself
    if mentions_target or _LOCAL_NORM_RE.search(norm_topic):
        return "LOCAL_EXCLUSIVO"

    # 3. General institutional family topic (e.g. Controle Externo, NBASP, Auditoria Governamental)
    if _FAMILIA_TC_TOPIC_RE.search(norm_topic):
        return "FAMILIA_INSTITUCIONAL"

    # 4. Inherit from parent axis ONLY if parent is explicitly "Legislação Institucional"
    #    and the child did not match an explicit federal law above
    if "legislacao institucional" in norm_parent:
        return "LOCAL_EXCLUSIVO"
    if _FAMILIA_TC_TOPIC_RE.search(norm_parent):
        return "FAMILIA_INSTITUCIONAL"

    return "GERAL_FEDERAL"


def _extract_question_organs_and_states(text: str) -> tuple[set[str], set[str]]:
    """Extracts explicit organ codes (e.g. TRT-3, TCE-PA, CNJ) and state UFs from question text."""
    organs: set[str] = set()
    states: set[str] = set()
    for m in _ORGAN_CODE_RE.finditer(text):
        code, uf = _normalize_organ_token(m.group(1), m.group(2))
        if "-" in code or code in ("TCU", "STJ", "STF", "TST", "TSE", "CNJ", "CGU", "MPU"):
            organs.add(code)
        if uf:
            states.add(uf)

    norm_t = _norm(text)
    for st_name, uf in _STATE_TO_UF.items():
        # Look for explicit state-institution phrases to avoid false positives on generic words
        if re.search(
            rf"\b(?:estado\s+d[eoa]\s+{re.escape(st_name)}|"
            rf"assembleia\s+legislativa\s+d[eoa]\s+(?:estado\s+d[eoa]\s+)?{re.escape(st_name)}|"
            rf"tribunal\s+de\s+(?:contas|justica)\s+d[eoa]\s+(?:estado\s+d[eoa]\s+)?{re.escape(st_name)}|"
            rf"constituicao\s+d[eoa]\s+(?:estado\s+d[eoa]\s+)?{re.escape(st_name)})\b",
            norm_t,
        ):
            states.add(uf)
    return organs, states


def _parse_metadata_organ(raw_organ: str | None) -> tuple[str | None, str | None, OrganFamily]:
    if not raw_organ or not raw_organ.strip():
        return None, None, "geral"
    for m in _ORGAN_CODE_RE.finditer(raw_organ):
        code, uf = _normalize_organ_token(m.group(1), m.group(2))
        fam = _infer_family_from_prefix(m.group(1))
        if "-" in code or code in ("TCU", "STJ", "STF", "TST", "TSE", "CNJ", "CGU", "MPU"):
            return code, uf, fam
    return None, None, "geral"


def is_question_compatible_with_topic(
    *,
    question: ExtractedQuestion,
    notice_profile: NoticeJurisdictionProfile,
    topic_scope: TopicScope,
    topic_title: str,
) -> bool:
    """
    Deterministic post-classification guard preventing cross-jurisdiction leaks
    (e.g. TRT-3 Código de Ética, CNJ PDPJ-Br, or TCE-PA state laws in TCE-GO topics).
    """
    if notice_profile.organ_code is None and notice_profile.state_uf is None:
        return True

    q_text = f"{question.associated_text or ''} {question.statement.raw}"
    norm_q = _norm(q_text)
    text_organs, text_states = _extract_question_organs_and_states(q_text)
    meta_organ, meta_uf, meta_family = _parse_metadata_organ(question.metadata.organ)

    target_organ = notice_profile.organ_code
    target_uf = notice_profile.state_uf

    # Foreign organs/states explicitly mentioned in the question's own text
    foreign_text_organs = {o for o in text_organs if o != target_organ}
    foreign_text_states = {u for u in text_states if target_uf and u != target_uf}

    # Explicit target law numbers cited in the topic title (e.g. "205/2025", "13/2016")
    topic_laws = set(_LAW_NUMBER_RE.findall(topic_title))
    cites_target_law = bool(topic_laws and any(law in q_text for law in topic_laws))
    cites_target_organ = bool(
        (target_organ and target_organ in text_organs)
        or (
            notice_profile.state_name
            and re.search(rf"\b{re.escape(notice_profile.state_name)}\b", norm_q)
        )
    )

    if topic_scope == "LOCAL_EXCLUSIVO":
        # Never allow explicit foreign organ/state references in a local-only norm topic
        if foreign_text_organs or foreign_text_states:
            return False
        if (
            _FOREIGN_JUDICIARY_NORM_RE.search(norm_q)
            and notice_profile.family == "tribunal_de_contas"
        ):
            return False
        # Must either come from the target organ OR explicitly cite the target organ/state/law
        if meta_organ is not None and meta_organ != target_organ:
            return cites_target_organ or cites_target_law
        if meta_uf is not None and target_uf is not None and meta_uf != target_uf:
            return cites_target_organ or cites_target_law
        return True

    if topic_scope == "FAMILIA_INSTITUCIONAL":
        # Reject questions testing another state's local law/constitution or foreign judiciary norms
        if foreign_text_states:
            return False
        if (
            _FOREIGN_JUDICIARY_NORM_RE.search(norm_q)
            and notice_profile.family == "tribunal_de_contas"
        ):
            return False
        if foreign_text_organs:
            # Allow TCU or generic refs only if NOT paired with a local norm of another organ
            non_tcu_foreign = {o for o in foreign_text_organs if o != "TCU"}
            if non_tcu_foreign and (
                _LOCAL_NORM_RE.search(norm_q)
                or any(not o.startswith("TCE") and not o.startswith("TCM") for o in non_tcu_foreign)
            ):
                return False
        # If question came from a completely different organ family (e.g. TRT/TJ/STJ),
        # require explicit Controle Externo / Tribunal de Contas terminology in the stem
        if (
            meta_family != "geral"
            and notice_profile.family == "tribunal_de_contas"
            and meta_family != "tribunal_de_contas"
        ):
            return bool(_FAMILIA_TC_TOPIC_RE.search(norm_q))
        return True

    # GERAL_FEDERAL: allow any source organ, EXCEPT questions explicitly testing a foreign
    # organ's internal regimento/código de ética/PDPJ/state constitution
    if notice_profile.family == "tribunal_de_contas" and _FOREIGN_JUDICIARY_NORM_RE.search(norm_q):
        return False
    if foreign_text_organs and _LOCAL_NORM_RE.search(norm_q):
        return False
    return not (foreign_text_states and _LOCAL_NORM_RE.search(norm_q))
