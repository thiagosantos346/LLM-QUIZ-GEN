# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic, layout- & cargo-aware parser for official exam answer keys (PDF/text)."""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import pymupdf

from src.domain import AnswerKeyEntry, AnswerKeyStatus, IAnswerKeyParserPort

_LINE_RE = re.compile(
    r"^\s*(?:Q\s*)?0*(\d{1,3})\s*[,;:\-–\s]+\s*"
    r"(ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*)(?:\b|(?=\s|$|\())"
    r"(?:\s*[\(\[]?(ANULADA|ALTERADA)[\)\]]?)?",
    re.IGNORECASE,
)

_PAIR_RE = re.compile(
    r"(?:^|\s)0*(\d{1,3})\s*[:\-–]\s*(ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*)(?:\b|(?=\s|$))",
    re.IGNORECASE,
)

_INT_TOKEN_RE = re.compile(r"^0*(\d{1,3})$")
_ANS_TOKEN_RE = re.compile(r"^(?:ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*|-|0)$", re.IGNORECASE)
_STRICT_ANS_TOKEN_RE = re.compile(r"^(?:ANULADA|ALTERADA|CERTO|ERRADO|[A-E]|X|\*)$", re.IGNORECASE)
_TABLE_LABEL_RE = re.compile(
    r"^(?:Item|Itens|Quest[ãa]o|Quest[õo]es|Gabarito|Gabaritos|Resposta|Respostas)$",
    re.IGNORECASE,
)

_BOILERPLATE_LINE_RE = re.compile(
    r"^(?:TRIBUNAL\s+DE\s+|TRIBUNAL\s+REGIONAL|SUPERIOR\s+TRIBUNAL|PODER\s+JUDICI[ÁA]RIO|"
    r"CONCURSO\s+P[ÚU]BLICO|EDITAL\s+N|GABARITOS?\s+(?:OFICIAIS|DEFINITIVOS?|PRELIMINAR(?:ES)?)|"
    r"P[ÁA]GINA\s+\d+|APLICA[ÇC][ÃA]O:|RETIFICADO\s+EM|NO\s+DIA\s+\d|EM\s+\d{2}/\d{2}|"
    r"OBS\.?:|\(\*\)|\*?\s*QUEST[ÃA]O\s+ANULADA|RELA[ÇC][ÃA]O\s+DOS\s+GABARITOS|"
    r"QUADRO\s+DE\s+PESSOAL|DO\s+QUADRO\s+PERMANENTE|NOS\s+CARGOS\s+DE|DE\s+ANALISTA\s+JUDICI[ÁA]RIO\s+E|"
    r"JUDICI[ÁA]RIO\s+E\s+DE\s+T[ÉE]CNICO|ESTADO\s+D[OAE]\s+|DO\s*$|DA\s*$|DE\s*$|CONHEC\.?\s+GERAIS|"
    r"C\.\s*GERAIS|PROVIMENTO\s+DE\s+CARGOS|PERNAMBUCO\s*-|S[ÃA]O\s+PAULO\s*-|"
    r"\d{3}_[A-Z0-9_]+$)",
    re.IGNORECASE,
)

_DISCIPLINE_HEADING_RE = re.compile(
    r"^(?:L[ÍI]NGUA\s+PORTUGUESA|PORTUGU[ÊE]S|RACIOC[ÍI]NIO\s+L[ÓO]GICO.*|"
    r"MATEM[ÁA]TICA.*|NO[ÇC][ÕO]ES\s+D[EO]S?\s+.*|CONHECIMENTOS\s+(?:ESPEC[ÍI]FICOS|GERAIS)|"
    r"LEGISLA[ÇC][ÃA]O.*|DIREITO\s+.*|INFORM[ÁA]TICA.*|ATUALIDADES|HIST[ÓO]RIA|GEOGRAFIA|"
    r"REGIMENTO\s+INTERNO|[ÉE]TICA.*|ADMINISTRA[ÇC][ÃA]O\s+P[ÚU]BLICA|"
    r"CONTROLE\s+EXTERNO|TECNOLOGIA\s+DA\s+INFORMA[ÇC][ÃA]O|"
    r"ATOS\s+NORMATIVOS|PESSOAS\s+COM\s+DEFICI[ÊE]NCIA|SUSTENTABILIDADE|"
    r"CONHECIMENTOS\s+DE\s+.*)$",
    re.IGNORECASE,
)

_SECTION_HEADER_RE = re.compile(
    r"(?:^CARGO\s+(?:OU\s+OP[ÇC][ÃA]O\s+)?[A-Z]?\d+|"
    r"^IBFC_\d+|"
    r"^CADERNO\s+\d+|"
    r"^TIPO\s+GABARITO\s+\d+|"
    r"^PARTE\s+COMUM\b|"
    r"^CONHECIMENTOS\s+(?:B[ÁA]SICOS|GERAIS)\s+(?:PARA|SOMENTE)\b|"
    r"\bPROVA\s+TIPO\s+\d\b|"
    r"\bTIPO\s+\d\b|"
    r"-\s*[1-4]\s*(?:-\s*TURNO\b|$)|"
    r"^(?:ANALISTA|AUDITOR|T[ÉE]CNICO|AUXILIAR|OFICIAL|CONTADOR|PSIC[ÓO]LOGO|"
    r"ENGENHEIRO|ASSISTENTE|MEDICO|M[ÉE]DICO|ARQUITETO|BIBLIOTEC[ÁA]RIO|"
    r"ENFERMEIRO|ESTAT[ÍI]STICO|JORNALISTA|ODONT[ÓO]LOGO|PEDAGOGO|PROCURADOR|"
    r"CONSULTOR|ESPECIALISTA|GESTOR|PERITO|DELEGADO|AGENTE)\b)",
    re.IGNORECASE,
)

_DISCURSIVE_MARKER_RE = re.compile(
    r"\b(?:PROVA\s+DISCURSIVA|PADR[ÃA]O\s+DE\s+RESPOSTA|QUESITOS?\s+AVALIADOS?|CONCEITO\s+0)\b",
    re.IGNORECASE,
)

_TIPO_RE = re.compile(
    r"(?:\bPROVA\s+TIPO\s*[\-–−:]?\s*0*([1-5])\b|"
    r"\bTIPO\s+GABARITO\s*[\-–−:]?\s*0*([1-5])\b|"
    r"\bTIPO\s*[\-–−:]?\s*0*([1-5])\b|"
    r"-\s*([1-5])\s*(?:-\s*TURNO\b|$))",
    re.IGNORECASE,
)
_COLOR_TIPO_RE = re.compile(
    r"\b(?:PROVA|TIPO\s*\d?\s*[–\-]?)\s*(BRANCA|VERDE|AMARELA|AZUL)\b",
    re.IGNORECASE,
)
_COLOR_TO_TIPO = {"BRANCA": "1", "VERDE": "2", "AMARELA": "3", "AZUL": "4"}
_CADERNO_RE = re.compile(r"\bCADERNO\s*0*(\d{2,4})\b", re.IGNORECASE)
_CARGO_NUM_RE = re.compile(r"\bCARGO\s*0*(\d{1,3})\b", re.IGNORECASE)
_FCC_CODE_RE = re.compile(
    r"(?:CADERNO\s+DE\s+PROVA\s*['’\"]?([A-Z]\d{2}|[A-Z]{2})['’\"]?|"
    r"(?:PROVA[_\s-]+|OP[ÇC][ÃA]O\s+)([A-Z]\d{2}|[A-Z]{2})(?![A-Z0-9]))",
    re.IGNORECASE,
)

_STOPWORDS = frozenset(
    {
        "de",
        "da",
        "do",
        "dos",
        "das",
        "em",
        "no",
        "na",
        "nos",
        "nas",
        "para",
        "por",
        "com",
        "sem",
        "e",
        "ou",
        "a",
        "o",
        "as",
        "os",
        "ao",
        "tipo",
        "prova",
        "provas",
        "gabarito",
        "gabaritos",
        "definitivo",
        "definitivos",
        "preliminar",
        "preliminares",
        "oficial",
        "oficiais",
        "edital",
        "turno",
        "manha",
        "tarde",
        "noite",
        "nivel",
        "superior",
        "medio",
        "area",
        "especialidade",
        "esp",
        "cargo",
        "cargos",
        "opcao",
        "caderno",
        "concurso",
        "publico",
        "tribunal",
        "justica",
        "estado",
        "regiao",
        "regional",
        "trabalho",
        "federal",
        "contas",
        "pdf",
        "branca",
        "verde",
        "amarela",
        "azul",
        "objetiva",
        "fgv",
        "fcc",
        "cebraspe",
        "cespe",
        "fumarc",
        "vunesp",
        "quadrix",
        "iades",
        "aocp",
        "ibfc",
        "consulpam",
        "an",
        "jud",
        "apoio",
        "especializado",
        "espec",
        "ramo",
    }
)

_PRIMARY_ROLES = ("analista", "tecnico", "auditor", "auxiliar", "oficial", "procurador", "juiz")


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn"
    )


def _norm_tokens(text: str) -> set[str]:
    clean = _strip_accents(text).lower()
    # Expand common FCC abbreviations
    clean = re.sub(r"\btec\b", "tecnologia", clean)
    clean = re.sub(r"\binform\b", "informacao", clean)
    clean = re.sub(r"\badm\b", "administrativa", clean)
    clean = re.sub(r"\bjud\b", "judiciaria", clean)
    clean = re.sub(r"\bcontab\b", "contabilidade", clean)
    clean = re.sub(r"\beng\b", "engenharia", clean)
    clean = re.sub(r"\bmed\b", "medicina", clean)
    clean = re.sub(r"\bsupo\b", "suporte", clean)
    clean = re.sub(r"\btecno\b", "tecnologia", clean)
    clean = re.sub(r"\bdesenvolvi\w*", "desenvolvimento", clean)
    clean = re.sub(r"\btelecomunic\w*", "telecomunicacao", clean)
    clean = re.sub(r"\badministrativ[oa]s?\b", "administracao", clean)
    clean = re.sub(r"\bcomputac\w*", "computacao", clean)
    clean = re.sub(r"\bgovernanc\w*", "governanca", clean)
    clean = re.sub(r"\bgover\w*", "governamental", clean)
    raw = re.findall(r"[a-z]{3,}", clean)
    return {t for t in raw if t not in _STOPWORDS}


def _extract_primary_role(text: str) -> str | None:
    clean = _strip_accents(text).lower()
    for role in _PRIMARY_ROLES:
        if re.search(rf"\b{role}\b", clean):
            return role
    if re.search(r"\ban\s+jud\b", clean):
        return "analista"
    if re.search(r"\btec\s+jud\b", clean):
        return "tecnico"
    return None


def _extract_tipo(text: str) -> str | None:
    m = _TIPO_RE.search(text)
    if m:
        return next(g for g in m.groups() if g is not None)
    mc = _COLOR_TIPO_RE.search(text)
    if mc:
        return _COLOR_TO_TIPO.get(mc.group(1).upper())
    return None


def _extract_caderno(text: str) -> str | None:
    m = _CADERNO_RE.search(text)
    return m.group(1) if m else None


def _extract_cargo_num(text: str) -> str | None:
    m = _CARGO_NUM_RE.search(text)
    return m.group(1) if m else None


def _extract_fcc_code(text: str) -> str | None:
    m = _FCC_CODE_RE.search(text)
    if not m:
        return None
    code = (m.group(1) or m.group(2) or "").upper()
    # Avoid matching generic 2-letter Portuguese words like "DE", "DA", "DO", "EM"
    if code in {"DE", "DA", "DO", "EM", "NO", "NA", "OS", "AS", "UM", "OU", "SE"}:
        return None
    return code or None


def _normalize_token(raw_token: str, raw_flag: str | None) -> tuple[str | None, AnswerKeyStatus]:
    token = raw_token.strip().upper()
    flag = raw_flag.strip().upper() if raw_flag else None

    if token in ("ANULADA", "X", "*", "-") or flag == "ANULADA":
        return None, "anulada"

    status: AnswerKeyStatus = "alterada" if flag == "ALTERADA" else "valida"
    if token == "CERTO":
        return "A", status
    if token == "ERRADO":
        return "B", status
    return token, status


def _parse_parallel_rows(lines: list[str], entries: dict[int, AnswerKeyEntry]) -> None:
    """Extracts horizontal tabular answer keys (row of numbers followed by row of letters)."""
    for idx in range(len(lines) - 1):
        l_num = re.sub(
            r"^(?:Item|Quest[ãa]o|Itens|Quest[õo]es)\s+", "", lines[idx], flags=re.IGNORECASE
        ).strip()
        l_let = re.sub(
            r"^(?:Gabarito|Resposta|Respostas)\s+", "", lines[idx + 1], flags=re.IGNORECASE
        ).strip()
        toks_num = l_num.split()
        toks_let = l_let.split()
        if (
            len(toks_num) >= 3
            and len(toks_num) == len(toks_let)
            and all(re.fullmatch(r"0*\d{1,3}", x) for x in toks_num)
            and all(re.fullmatch(r"[A-EX*0-]", x.upper()) for x in toks_let)
        ):
            for n_s, l_s in zip(toks_num, toks_let, strict=False):
                qn = int(n_s)
                if 1 <= qn <= 150 and l_s != "0" and qn not in entries:
                    ans, status = _normalize_token(l_s, None)
                    entries[qn] = AnswerKeyEntry(
                        question_number=qn,
                        answer=ans,
                        status=status,
                    )


def _parse_stacked_vertical_runs(
    lines: list[str], entries: dict[int, AnswerKeyEntry]
) -> set[int]:
    """
    Extracts FGV & CEBRASPE vertical-stacked blocks where K >= 3 integer lines
    (1..20 or 51..70, optionally with CEBRASPE 0-padding) are immediately followed
    by K answer-token lines (A-E / C / E / X / * / 0).
    Returns indices consumed so alternating-pair parsing never re-parses run boundaries.
    """
    consumed: set[int] = set()
    # Build filtered index map skipping standalone "Item" / "Gabarito" labels
    clean_idx: list[int] = [i for i, ln in enumerate(lines) if not _TABLE_LABEL_RE.match(ln)]
    n = len(clean_idx)
    pos = 0
    while pos < n:
        # Skip standalone leading '0' placeholders (CEBRASPE decorative zeros before row 1)
        m_first = _INT_TOKEN_RE.match(lines[clean_idx[pos]])
        if not m_first or int(m_first.group(1)) == 0 or int(m_first.group(1)) > 150:
            pos += 1
            continue

        # Collect contiguous run of pure integers (1..150, allowing trailing 0-padding)
        start = pos
        nums: list[int] = []
        while pos < n:
            m = _INT_TOKEN_RE.match(lines[clean_idx[pos]])
            if not m:
                break
            val = int(m.group(1))
            if val > 150:
                break
            nums.append(val)
            pos += 1

        k = len(nums)
        # Validate that the run has >= 3 real question numbers (not just zeros)
        real_nums = [x for x in nums if 1 <= x <= 150]
        if k >= 3 and len(real_nums) >= 3 and pos + k <= n:
            # Check if the next k lines are all valid answer tokens (or 0-padding)
            ans_tokens = [lines[clean_idx[pos + j]] for j in range(k)]
            real_ans = [t for t in ans_tokens if t != "0"]
            if (
                all(_ANS_TOKEN_RE.match(t) for t in ans_tokens)
                and len(real_ans) >= len(real_nums)
                and not all(_INT_TOKEN_RE.match(t) for t in ans_tokens)
            ):
                for j in range(k):
                    qn = nums[j]
                    tok = ans_tokens[j]
                    consumed.add(clean_idx[start + j])
                    consumed.add(clean_idx[pos + j])
                    if 1 <= qn <= 150 and tok != "0" and qn not in entries:
                        ans, status = _normalize_token(tok, None)
                        entries[qn] = AnswerKeyEntry(
                            question_number=qn,
                            answer=ans,
                            status=status,
                        )
                pos += k
                continue

        if pos == start:
            pos += 1
    return consumed


def _parse_alternating_pairs(
    lines: list[str], consumed: set[int], entries: dict[int, AnswerKeyEntry]
) -> None:
    """Extracts FUMARC & FGV-2026 alternating 2-line pairs (`01` on line i, `B` on line i+1)."""
    i = 0
    n = len(lines)
    while i + 1 < n:
        if i in consumed or (i + 1) in consumed:
            i += 1
            continue
        m_num = _INT_TOKEN_RE.match(lines[i])
        if m_num and _STRICT_ANS_TOKEN_RE.match(lines[i + 1]):
            qn = int(m_num.group(1))
            if 1 <= qn <= 150 and qn not in entries:
                ans, status = _normalize_token(lines[i + 1], None)
                entries[qn] = AnswerKeyEntry(
                    question_number=qn,
                    answer=ans,
                    status=status,
                )
                i += 2
                continue
        i += 1


def _parse_lines_to_entries(lines: list[str]) -> dict[int, AnswerKeyEntry]:
    entries: dict[int, AnswerKeyEntry] = {}
    for line in lines:
        m = _LINE_RE.match(line)
        if m:
            num = int(m.group(1))
            if 1 <= num <= 150 and num not in entries:
                answer, status = _normalize_token(m.group(2), m.group(3))
                entries[num] = AnswerKeyEntry(
                    question_number=num,
                    answer=answer,
                    status=status,
                )
            continue
        for pair in _PAIR_RE.finditer(line):
            num = int(pair.group(1))
            if 1 <= num <= 150 and num not in entries:
                answer, status = _normalize_token(pair.group(2), None)
                entries[num] = AnswerKeyEntry(
                    question_number=num,
                    answer=answer,
                    status=status,
                )

    _parse_parallel_rows(lines, entries)
    consumed = _parse_stacked_vertical_runs(lines, entries)
    _parse_alternating_pairs(lines, consumed, entries)
    return entries


def _apply_cebraspe_normalization(
    entries: dict[int, AnswerKeyEntry], *, is_cebraspe: bool | None
) -> dict[int, AnswerKeyEntry]:
    """Maps CEBRASPE C/E tokens to A (Certo) / B (Errado) when the key is Certo/Errado."""
    non_null = [e.answer for e in entries.values() if e.answer is not None]
    if not non_null:
        return entries
    unique_letters = set(non_null)
    is_ce_only = unique_letters.issubset({"C", "E"})
    if not is_ce_only:
        return entries
    if is_cebraspe is False:
        return entries
    if is_cebraspe is True or len(non_null) >= 10:
        mapped: dict[int, AnswerKeyEntry] = {}
        for qn, entry in entries.items():
            if entry.answer == "C":
                mapped[qn] = AnswerKeyEntry(
                    question_number=qn, answer="A", status=entry.status
                )
            elif entry.answer == "E":
                mapped[qn] = AnswerKeyEntry(
                    question_number=qn, answer="B", status=entry.status
                )
            else:
                mapped[qn] = entry
        return mapped
    return entries


@dataclass
class _AnswerKeySection:
    header_lines: list[str] = field(default_factory=list)
    body_lines: list[str] = field(default_factory=list)
    entries: dict[int, AnswerKeyEntry] = field(default_factory=dict)

    @property
    def header_text(self) -> str:
        return " | ".join(self.header_lines)


def _is_answer_data_line(line: str) -> bool:
    if _INT_TOKEN_RE.match(line) or _STRICT_ANS_TOKEN_RE.match(line):
        return True
    if _LINE_RE.match(line) or _PAIR_RE.search(line):
        return True
    toks = line.split()
    return len(toks) >= 3 and all(re.fullmatch(r"0*\d{1,3}|[A-EX*0-]", t.upper()) for t in toks)


def _is_section_header_line(line: str) -> bool:
    if len(line) < 4 or len(line) > 180:
        return False
    if _is_answer_data_line(line) or _TABLE_LABEL_RE.match(line):
        return False
    if _BOILERPLATE_LINE_RE.match(line) or _DISCIPLINE_HEADING_RE.match(line):
        return False
    if _SECTION_HEADER_RE.search(line):
        return True
    # Short uppercase cargo/specialty sub-header (not a generic discipline name)
    if len(line) <= 95 and sum(1 for c in line if c.isalpha()) >= 5:
        letters = [c for c in line if c.isalpha()]
        upper_ratio = sum(1 for c in letters if c.isupper()) / max(len(letters), 1)
        if upper_ratio >= 0.85 and not re.search(
            r"\b(?:EDITAL|TRIBUNAL|PODER|CONCURSO|DISCIPLINA|QUEST[ÕO]ES|OBJETIVA|RESERVA)\b",
            line,
            re.I,
        ):
            return True
    return False


def _extract_pdf_sections(pdf_bytes: bytes) -> list[_AnswerKeySection]:
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    sections: list[_AnswerKeySection] = []
    current = _AnswerKeySection()
    has_data = False

    try:
        for page in doc:
            raw_blocks = page.get_text("blocks") or []
            # Sort strictly top-to-bottom, then left-to-right (preserves visual reading order)
            blocks = sorted(
                raw_blocks,
                key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)),
            )
            page_lines: list[str] = []
            for blk in blocks:
                txt = str(blk[4] or "")
                for ln in txt.splitlines():
                    s = ln.strip()
                    if not s:
                        continue
                    low = s.lower()
                    if "pcimarkpci" in low or "www.pciconcursos" in low:
                        continue
                    page_lines.append(s)

            # Skip Prova Discursiva / Padrão de Resposta pages (CEBRASPE tail pages)
            page_preview = " ".join(page_lines[:20])
            if _DISCURSIVE_MARKER_RE.search(page_preview):
                continue

            for line in page_lines:
                if _is_section_header_line(line):
                    if has_data:
                        sections.append(current)
                        current = _AnswerKeySection(header_lines=[line])
                        has_data = False
                    else:
                        if line not in current.header_lines:
                            current.header_lines.append(line)
                elif _is_answer_data_line(line) or _TABLE_LABEL_RE.match(line):
                    current.body_lines.append(line)
                    if _is_answer_data_line(line):
                        has_data = True
                else:
                    # Continuation line of a multi-line cargo title (e.g. "FEDERAL", "INFORMAÇÃO")
                    if (
                        not has_data
                        and current.header_lines
                        and not _BOILERPLATE_LINE_RE.match(line)
                        and len(line) <= 95
                        and sum(1 for c in line if c.isalpha()) >= 4
                    ):
                        current.header_lines.append(line)
    finally:
        doc.close()

    if has_data or current.body_lines:
        sections.append(current)

    populated: list[_AnswerKeySection] = []
    for sec in sections:
        sec.entries = _parse_lines_to_entries(sec.body_lines)
        if not sec.entries:
            continue
        # Structural continuation merge: if a section lacks an explicit cargo/tipo/caderno
        # identifier (e.g. a discipline sub-heading like "INGLÊS TÉCNICO") and its question
        # numbers continue strictly after the previous section (e.g. 1..30 then 31..60),
        # merge it into the previous section.
        if (
            populated
            and not any(_SECTION_HEADER_RE.search(h) for h in sec.header_lines)
            and min(sec.entries) > max(populated[-1].entries)
        ):
            for qn, entry in sec.entries.items():
                populated[-1].entries.setdefault(qn, entry)
            continue
        populated.append(sec)
    return populated


def _select_best_section(
    sections: list[_AnswerKeySection],
    *,
    target_role: str | None,
    target_type: str | None,
    exam_filename: str | None,
    exam_header: str | None,
) -> dict[int, AnswerKeyEntry]:
    if not sections:
        return {}
    if len(sections) == 1:
        return dict(sections[0].entries)

    context_parts = [p for p in (target_role, exam_filename, exam_header) if p]
    context_text = " ".join(context_parts)
    if not context_text.strip() and not target_type:
        return dict(sections[0].entries)

    # Extract structured identifiers (Tipo 1-5, FCC code, Caderno, Cargo #) from the FULL
    # cover page + filename (FCC prints "Caderno de Prova 'H08', Tipo 004" at the bottom of page 1),
    # while keeping cargo token matching focused on the top cover lines + filename.
    full_id_source = " ".join(p for p in (exam_filename, target_role, exam_header) if p)
    role_source = " ".join(p for p in (target_role, exam_filename) if p) or context_text
    if exam_header:
        cover_lines = [ln.strip() for ln in exam_header.splitlines() if ln.strip()][:12]
        role_source = f"{role_source} {' '.join(cover_lines)}"

    want_tokens = _norm_tokens(role_source)
    want_primary = _extract_primary_role(role_source)
    want_tipo = target_type or _extract_tipo(full_id_source) or "1"
    want_caderno = _extract_caderno(full_id_source)
    want_cargo_num = _extract_cargo_num(full_id_source)
    want_fcc_code = _extract_fcc_code(full_id_source)

    # Compute IDF across section headers so rare specialty tokens weigh much more
    sec_tokens_list = [_norm_tokens(s.header_text) for s in sections]
    doc_freq: dict[str, int] = {}
    for toks in sec_tokens_list:
        for t in toks:
            doc_freq[t] = doc_freq.get(t, 0) + 1
    total_secs = len(sections)

    def _idf(tok: str) -> float:
        return 1.0 + math.log((total_secs + 1) / (doc_freq.get(tok, 0) + 1))

    scored: list[tuple[float, int, _AnswerKeySection]] = []
    for idx, (sec, sec_toks) in enumerate(zip(sections, sec_tokens_list, strict=False)):
        hdr = sec.header_text
        score = 0.0

        # 1. Exact identifier matches (FCC code, FUMARC Caderno, CEBRASPE Cargo #)
        sec_fcc = _extract_fcc_code(hdr)
        if want_fcc_code and sec_fcc:
            score += 120.0 if sec_fcc == want_fcc_code else -40.0

        sec_cad = _extract_caderno(hdr)
        if want_caderno and sec_cad:
            score += 120.0 if sec_cad == want_caderno else -40.0

        sec_cargo_num = _extract_cargo_num(hdr)
        if want_cargo_num and sec_cargo_num:
            score += 90.0 if sec_cargo_num == want_cargo_num else -20.0

        # 2. Primary role alignment (Analista vs Técnico vs Auditor vs Auxiliar)
        sec_primary = _extract_primary_role(hdr)
        if want_primary and sec_primary:
            if sec_primary == want_primary:
                score += 18.0
            else:
                score -= 45.0

        # 3. IDF-weighted token overlap + penalty for unmatched specialty tokens in section
        matched = want_tokens & sec_toks
        extra_in_sec = sec_toks - want_tokens
        for tok in matched:
            score += 10.0 * _idf(tok)
        for tok in extra_in_sec:
            score -= 3.5 * _idf(tok)

        # 4. Prova Tipo match (Tipo 1 vs 2/3/4)
        sec_tipo = _extract_tipo(hdr)
        if sec_tipo:
            if sec_tipo == want_tipo:
                score += 25.0
            else:
                score -= 30.0

        # Tiny tie-breaker: prefer more complete sections (and earlier order)
        score += min(len(sec.entries), 120) * 0.02
        scored.append((score, -idx, sec))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_sec = scored[0][2]
    merged = dict(best_sec.entries)

    # CEBRASPE split-booklet support: if best section covers 21..60 or 51..120 (Específicos),
    # merge any disjoint Conhecimentos Básicos / Gerais (1..20 or 1..50) section in the same PDF.
    min_q = min(merged) if merged else 1
    if min_q >= 15:
        for _sc, _nidx, sec in scored[1:]:
            if not sec.entries:
                continue
            sec_max = max(sec.entries)
            if sec_max < min_q and not (set(sec.entries) & set(merged)):
                hdr_low = _strip_accents(sec.header_text).lower()
                if (
                    "basico" in hdr_low
                    or "gerais" in hdr_low
                    or "comum" in hdr_low
                    or not sec.header_lines
                    or (want_cargo_num and f" {want_cargo_num}" in f" {hdr_low} ")
                ):
                    for qn, entry in sec.entries.items():
                        merged.setdefault(qn, entry)
                    break

    return merged


class PdfAnswerKeyParser(IAnswerKeyParserPort):
    """Parses answer key text or PDF bytes into `{question_number: AnswerKeyEntry}`."""

    def parse(
        self, content: str, *, is_cebraspe: bool | None = None
    ) -> dict[int, AnswerKeyEntry]:
        non_empty = [ln.strip() for ln in content.splitlines() if ln.strip()]
        entries = _parse_lines_to_entries(non_empty)
        return _apply_cebraspe_normalization(entries, is_cebraspe=is_cebraspe)

    def parse_pdf_bytes(
        self,
        pdf_bytes: bytes,
        *,
        target_role: str | None = None,
        target_type: str | None = None,
        exam_filename: str | None = None,
        exam_header: str | None = None,
        is_cebraspe: bool | None = None,
    ) -> dict[int, AnswerKeyEntry]:
        sections = _extract_pdf_sections(pdf_bytes)
        entries = _select_best_section(
            sections,
            target_role=target_role,
            target_type=target_type,
            exam_filename=exam_filename,
            exam_header=exam_header,
        )
        inferred_cebraspe = is_cebraspe
        if inferred_cebraspe is None:
            ctx = f"{exam_filename or ''} {exam_header or ''}".lower()
            if "cebraspe" in ctx or "cespe" in ctx:
                inferred_cebraspe = True
        return _apply_cebraspe_normalization(entries, is_cebraspe=inferred_cebraspe)
