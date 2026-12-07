# SPDX-License-Identifier: AGPL-3.0-only
"""Services for PDF role classification and 3-layer Exam <-> AnswerKey matching."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import pymupdf

PdfRole = Literal["EXAM_BOOKLET", "ANSWER_KEY", "KNOWLEDGE_MATERIAL"]

_BOARDS = (
    "CEBRASPE",
    "CESPE",
    "FGV",
    "FCC",
    "FUMARC",
    "IBFC",
    "VUNESP",
    "CONSULPLAN",
    "FAPERP",
    "VERBENA",
    "ENEM",
    "QUADRIX",
    "AOCP",
    "IDECAN",
    "FUNDATEC",
)
_YEAR_RE = re.compile(r"\b(20[0-3]\d)\b")
_EXAM_TYPE_RE = re.compile(
    r"\b(tipo\s*\d+|caderno\s*[a-e]|prova\s*(?:branca|azul|amarela|verde|rosa))\b",
    re.IGNORECASE,
)
_QUESTION_HDR_RE = re.compile(r"(?m)^\s*(?:QUEST[ÃA]O\s+(\d+)|(\d{1,3})\s*[\.\)\-])\s+")
_ALT_MARKER_RE = re.compile(
    r"(?m)^\s*\(?[A-E]\)?[\)\.\-:]\s+(?!(?:gerais|basicos|básicos|especificos|específicos)\b)",
    re.IGNORECASE,
)
_KEY_PAIR_RE = re.compile(
    r"(?:^|\s)(\d{1,3})\s*[,;:\-\s]+\s*(?:[A-E]|ANULADA|ALTERADA|CERTO|ERRADO|X|\*)(?=\s|$)",
    re.IGNORECASE,
)
_ROLE_HINT_RE = re.compile(
    r"(?:cargo|especialidade|emprego|fun[çc][ãa]o)\s*[:\-]?\s*([^\n.;]{3,80})",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_BOOKLET_CODE_RE = re.compile(
    r"(?:^|[_\-\s])(\d{3}_\d{2}|ns\d_\d{2}|cbns\d{2}_\d{2}|[a-z]\d{2})(?=$|[_\-\s\.])"
)
_ANSWER_KEY_NAME_RE = re.compile(
    r"(?:^|[_\-\s\.])(gabaritos?|gab|padrao[_\-\s]?resposta|padraoresposta|resposta[_\-\s]?pv|respostas)(?:[_\-\s\.]|$)"
)
_CEBRASPE_BARCODE_RE = re.compile(r"\|\|[A-Z0-9_]{6,}\|\|")
_IGNORED_TOKENS = frozenset(
    {
        "pdf",
        "prova",
        "gabarito",
        "gabaritos",
        "caderno",
        "oficial",
        "oficiais",
        "preliminar",
        "preliminares",
        "definitivo",
        "definitivos",
        "recurso",
        "pos",
        "para",
        "com",
        "sem",
        "das",
        "dos",
        "que",
        "uma",
        "este",
        "esta",
        "pelo",
        "pela",
        "aos",
        "nos",
        "nas",
        "por",
        "sobre",
        "todos",
        "cargos",
        "cargo",
        "concurso",
        "publico",
        "edital",
        "aplicacao",
        "nivel",
        "superior",
        "medio",
        "tipo",
        "manha",
        "tarde",
        "area",
        "especialidade",
        "apoio",
        "especializado",
        "poder",
        "judiciario",
        "tribunal",
        "regional",
        "regiao",
        "justica",
        "trabalho",
        "estado",
        "federal",
        "nacional",
        "brasil",
        "folha",
        "respostas",
        "questoes",
        "objetiva",
        "escrita",
        "branca",
        "azul",
        "amarela",
        "verde",
        "rosa",
        "pagina",
        "copy",
    }
)
_UF_NAME_MAP: dict[str, str] = {
    "acre": "AC",
    "alagoas": "AL",
    "amapa": "AP",
    "amazonas": "AM",
    "bahia": "BA",
    "ceara": "CE",
    "distrito federal": "DFT",
    "espirito santo": "ES",
    "goias": "GO",
    "maranhao": "MA",
    "mato grosso do sul": "MS",
    "mato grosso": "MT",
    "minas gerais": "MG",
    "paraiba": "PB",
    "parana": "PR",
    "para": "PA",
    "pernambuco": "PE",
    "piaui": "PI",
    "rio de janeiro": "RJ",
    "rio grande do norte": "RN",
    "rio grande do sul": "RS",
    "rondonia": "RO",
    "roraima": "RR",
    "santa catarina": "SC",
    "sao paulo": "SP",
    "sergipe": "SE",
    "tocantins": "TO",
}


def _ascii_lower(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()


def _extract_contest_slug(filename: str) -> str | None:
    if "___" not in filename:
        return None
    slug = _ascii_lower(filename.split("___", 1)[0]).strip("_- ")
    return slug or None


def _extract_stem_base(filename: str) -> str:
    if "___" in filename:
        return ""
    stem = _ascii_lower(filename)
    if stem.endswith(".pdf"):
        stem = stem[:-4]
    stem = re.sub(r"\s+copy$", "", stem).strip()
    stem = re.sub(
        r"[_\-\s]+(?:gabaritos?|gab)(?:[_\-\s]+(?:definitivos?|preliminar(?:es)?|oficia(?:l|is)|pos[_\-\s]?recurso|todos[_\-\s]?cargos))*$",
        "",
        stem,
    )
    return re.sub(r"[^a-z0-9]+", "_", stem).strip("_")


def _detect_sub_kind(filename: str, text_sample: str) -> str:
    tail = _ascii_lower(filename.split("___", 1)[1] if "___" in filename else filename)
    low_head = _ascii_lower(text_sample[:500])
    # Only tag DISCURSIVA for standalone essay booklets/rubrics (not combined exams)
    if (
        "discursiva" in tail
        or "padraoresposta" in tail
        or "padrao_resposta" in tail
        or "redacao" in tail
        or "padrao de resposta" in low_head
    ):
        return "DISCURSIVA"
    if (
        "conhec_basic" in tail
        or "_cb_" in tail
        or "cbns" in tail
        or "basicos" in tail
    ):
        return "BASICOS"
    if "conhec_espec" in tail or "especificos" in tail:
        return "ESPECIFICOS"
    return "OBJECTIVE"


def _extract_organ(filename: str, text_sample: str) -> str | None:
    low = _ascii_lower(f"{filename}\n{text_sample[:1400]}")

    # 1. TRT with region number (e.g. "trt-16", "trt da 24 regiao")
    m = re.search(
        r"\b(?:trt|tribunal\s+regional\s+do\s+trabalho)[\s\-_]*(?:da[\s\-_]*)?(\d{1,2})(?:[aªº°\.]+)?(?:[\s\-_]*regiao)?\b",
        low,
    )
    if m:
        return f"TRT-{int(m.group(1))}"
    m = re.search(r"\btrt(\d{1,2})r?\b", low)
    if m:
        return f"TRT-{int(m.group(1))}"

    # 2. TRF with region number
    m = re.search(
        r"\b(?:trf|tribunal\s+regional\s+federal)[\s\-_]*(?:da[\s\-_]*)?(\d{1,2})(?:[aªº°\.]+)?(?:[\s\-_]*regiao)?\b",
        low,
    )
    if m:
        return f"TRF-{int(m.group(1))}"
    m = re.search(r"\btrf(\d{1,2})\b", low)
    if m:
        return f"TRF-{int(m.group(1))}"

    # 3. TCE-UF / TJM-UF / TJ-UF / TJDFT
    m = re.search(r"\b(tce|tjm|tj)[\s\-_]+(dft|[a-z]{2})\b", low)
    if m:
        return f"{m.group(1).upper()}-{m.group(2).upper()}"
    if "tjdft" in low:
        return "TJ-DFT"

    # 4. Spelled-out Tribunal de Justiça do Estado de/do/da <UF>
    m = re.search(
        r"tribunal\s+de\s+justica\s+(?:do\s+estado\s+)?(?:d[eoas]\s+)?([a-z\s]{4,25})",
        low,
    )
    if m:
        candidate = m.group(1).strip()
        for state_name, uf in _UF_NAME_MAP.items():
            if candidate.startswith(state_name):
                return f"TJ-{uf}"

    # 5. Superior / Federal courts & organs
    if re.search(r"\bstj\b|superior\s+tribunal\s+de\s+justica", low):
        return "STJ"
    if re.search(r"\bstf\b|supremo\s+tribunal\s+federal", low):
        return "STF"
    if re.search(r"\btcu\b|tribunal\s+de\s+contas\s+da\s+uniao", low):
        return "TCU"
    if re.search(r"\bcgu\b", low):
        return "CGU"
    if re.search(r"\binep\b", low):
        return "INEP"

    # Generic fallback without region number
    if re.search(r"\btrt\b", low):
        return "TRT"
    if re.search(r"\btrf\b", low):
        return "TRF"
    return None


def extract_first_pages_text(pdf_bytes: bytes, max_pages: int = 2) -> str:
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        chunks = [page.get_text("text") for page in list(doc)[:max_pages]]
        return "\n".join(str(c) for c in chunks)
    finally:
        doc.close()


def extract_all_text(pdf_bytes: bytes) -> str:
    doc: Any = pymupdf.open(stream=pdf_bytes, filetype="pdf")  # type: ignore[no-untyped-call]
    try:
        return "\n".join(str(page.get_text("text")) for page in doc)
    finally:
        doc.close()


@dataclass(frozen=True)
class ExamSignature:
    filename: str
    board: str
    year: int | None
    organ: str | None
    exam_type: str | None
    tokens: frozenset[str]
    is_definitive: bool
    is_preliminar: bool
    question_numbers: frozenset[int] = frozenset()
    role_tokens: frozenset[str] = frozenset()
    header_preview: str = ""
    contest_slug: str | None = None
    sub_kind: str = "OBJECTIVE"
    stem_base: str = ""
    booklet_codes: frozenset[str] = frozenset()
    header_tokens: frozenset[str] = frozenset()


class PdfRoleClassifierService:
    """Classifies an uploaded PDF as EXAM_BOOKLET, ANSWER_KEY or KNOWLEDGE_MATERIAL."""

    def classify(self, filename: str, text_sample: str) -> PdfRole:
        low_name = _ascii_lower(filename)
        tail_name = low_name.split("___", 1)[1] if "___" in low_name else low_name
        low_text = _ascii_lower(text_sample)
        low_head = low_text[:500]

        # 1. Unambiguous answer-key filename signals (never overridden by FCC "C. Gerais")
        if _ANSWER_KEY_NAME_RE.search(tail_name):
            return "ANSWER_KEY"

        # 2. Unambiguous answer-key header signals
        if any(
            marker in low_head
            for marker in (
                "relacao dos gabaritos",
                "gabarito oficial",
                "gabaritos oficiais",
                "gabarito definitivo",
                "gabaritos definitivos",
                "gabarito preliminar",
                "gabaritos preliminares",
                "padrao de resposta",
            )
        ):
            return "ANSWER_KEY"

        q_headers = len(_QUESTION_HDR_RE.findall(text_sample))
        alt_markers = len(_ALT_MARKER_RE.findall(text_sample))
        key_pairs = len(_KEY_PAIR_RE.findall(text_sample))

        has_gabarito_hint = "gabarito" in low_name or "gabarito" in low_head
        if (has_gabarito_hint and alt_markers < 3) or (key_pairs >= 4 and alt_markers < 3):
            return "ANSWER_KEY"

        # 3. Vertical answer-key grid (CEBRASPE/FGV tables with numbers & letters on separate lines)
        lines = [ln.strip() for ln in low_text.splitlines() if ln.strip()]
        standalone_nums = sum(1 for ln in lines if ln.isdigit() and 1 <= int(ln) <= 200)
        standalone_ans = sum(1 for ln in lines if ln in {"a", "b", "c", "d", "e", "x", "*"})
        if standalone_nums >= 12 and standalone_ans >= 12 and alt_markers < 2:
            return "ANSWER_KEY"

        # 4. Exam booklet signals (multiple-choice, CEBRASPE C/E, cover pages, discursivas)
        if (q_headers >= 1 and alt_markers >= 2) or (
            q_headers >= 2 and ("certo" in low_text or "errado" in low_text)
        ):
            return "EXAM_BOOKLET"
        if has_gabarito_hint and key_pairs >= 1:
            return "ANSWER_KEY"
        if _CEBRASPE_BARCODE_RE.search(text_sample):
            return "EXAM_BOOKLET"
        if any(
            marker in low_text
            for marker in (
                "prova objetiva",
                "prova escrita objetiva",
                "prova discursiva",
                "caderno de questoes",
                "caderno de prova",
                "questoes objetivas",
                "folha de respostas",
                "folha de texto definitivo",
                "julgue os itens",
                "nesta prova, faca o que se pede",
                "alem deste caderno",
                "cada um dos itens das provas",
                "conhecimentos especificos",
                "conhecimentos basicos",
            )
        ):
            return "EXAM_BOOKLET"
        if re.match(r"^(?:pv|prova|caderno)[_\-\s]", tail_name):
            return "EXAM_BOOKLET"
        return "KNOWLEDGE_MATERIAL"

    def extract_signature(
        self,
        filename: str,
        text_sample: str,
        *,
        question_numbers: frozenset[int] | None = None,
    ) -> ExamSignature:
        combined = f"{filename}\n{text_sample[:1400]}"
        upper = combined.upper()
        board = "Desconhecida"
        for b in _BOARDS:
            if b in upper:
                board = "CEBRASPE" if b == "CESPE" else b
                break

        year_m = _YEAR_RE.search(combined)
        year = int(year_m.group(1)) if year_m else None

        organ = _extract_organ(filename, text_sample)

        type_m = _EXAM_TYPE_RE.search(combined)
        exam_type = (
            re.sub(r"\s+", " ", _ascii_lower(type_m.group(1))).strip() if type_m else None
        )

        low = _ascii_lower(combined)
        is_definitive = "definitivo" in low or "pos-recurso" in low or "pos recurso" in low
        is_preliminar = "preliminar" in low

        raw_tokens = set(_WORD_RE.findall(_ascii_lower(filename)))
        tokens = frozenset(t for t in raw_tokens if t not in _IGNORED_TOKENS)

        raw_header_tokens = set(_WORD_RE.findall(_ascii_lower(text_sample[:900])))
        header_tokens = frozenset(
            t for t in raw_header_tokens if t not in _IGNORED_TOKENS and not t.isdigit()
        )

        role_tokens: set[str] = set()
        for rm in _ROLE_HINT_RE.finditer(combined):
            role_tokens.update(
                t for t in _WORD_RE.findall(_ascii_lower(rm.group(1))) if t not in _IGNORED_TOKENS
            )

        tail_low = _ascii_lower(filename.split("___", 1)[1] if "___" in filename else filename)
        booklet_codes = frozenset(_BOOKLET_CODE_RE.findall(tail_low))

        if question_numbers is not None:
            q_nums = question_numbers
        else:
            found_q = {
                int(m.group(1) or m.group(2))
                for m in _QUESTION_HDR_RE.finditer(text_sample)
                if 1 <= int(m.group(1) or m.group(2)) <= 200
            }
            if not found_q:
                found_q = {
                    int(m.group(1))
                    for m in _KEY_PAIR_RE.finditer(text_sample)
                    if 1 <= int(m.group(1)) <= 200
                }
            q_nums = frozenset(found_q)

        return ExamSignature(
            filename=filename,
            board=board,
            year=year,
            organ=organ,
            exam_type=exam_type,
            tokens=tokens,
            is_definitive=is_definitive,
            is_preliminar=is_preliminar,
            question_numbers=q_nums,
            role_tokens=frozenset(role_tokens),
            header_preview=text_sample[:600],
            contest_slug=_extract_contest_slug(filename),
            sub_kind=_detect_sub_kind(filename, text_sample),
            stem_base=_extract_stem_base(filename),
            booklet_codes=booklet_codes,
            header_tokens=header_tokens,
        )


class ExamAnswerKeyMatcherService:
    """Multi-layer matcher: PCI slug/stem identity, organ/board/year guards & LLM tie-break."""

    def is_structurally_compatible(self, exam: ExamSignature, key: ExamSignature) -> bool:
        """Layer 1: numeric interval/overlap compatibility before scoring text."""
        if not exam.question_numbers or not key.question_numbers:
            return True
        overlap = len(exam.question_numbers & key.question_numbers)
        if overlap == 0:
            return False
        if overlap / len(exam.question_numbers) < 0.50:
            return False
        diff = abs(len(exam.question_numbers) - len(key.question_numbers))
        allowed = max(5, int(0.35 * max(len(exam.question_numbers), len(key.question_numbers))))
        return diff <= allowed

    def _sub_kinds_compatible(self, exam: ExamSignature, key: ExamSignature) -> bool:
        if (exam.sub_kind == "DISCURSIVA") != (key.sub_kind == "DISCURSIVA"):
            return False
        return not (
            (exam.sub_kind == "BASICOS" and key.sub_kind == "ESPECIFICOS")
            or (exam.sub_kind == "ESPECIFICOS" and key.sub_kind == "BASICOS")
        )

    def score_affinity(self, exam: ExamSignature, key: ExamSignature) -> float:
        """Layer 0-2: contest slug/stem identity, strict organ/board/year guards, token overlap."""
        if not self._sub_kinds_compatible(exam, key):
            return -1.0

        # Layer 0: Explicit PCI Concursos contest slug (<slug>___<artifact>.pdf)
        if exam.contest_slug and key.contest_slug:
            if exam.contest_slug != key.contest_slug:
                return -1.0
            score = 50.0
            if exam.booklet_codes and key.booklet_codes:
                shared_codes = exam.booklet_codes & key.booklet_codes
                if shared_codes:
                    score += 12.0 * len(shared_codes)
                elif exam.sub_kind == "OBJECTIVE" and key.sub_kind == "OBJECTIVE":
                    score -= 2.0
            if exam.sub_kind == key.sub_kind and exam.sub_kind != "OBJECTIVE":
                score += 6.0
            if key.is_definitive:
                score += 2.0
            elif key.is_preliminar:
                score += 0.5
            return score

        # Layer 0.5: Exact stem match for non-slug files (e.g. foo.pdf <-> foo_gabarito.pdf)
        if (
            exam.stem_base
            and key.stem_base
            and len(exam.stem_base) >= 12
            and exam.stem_base == key.stem_base
        ):
            score = 40.0
            if key.is_definitive:
                score += 2.0
            elif key.is_preliminar:
                score += 0.5
            return score

        # Layer 1: Structural question-number check when neither slug nor stem matched
        if not self.is_structurally_compatible(exam, key):
            return -1.0

        score = 0.0
        if exam.board != "Desconhecida" and key.board != "Desconhecida":
            if exam.board == key.board:
                score += 3.0
            else:
                return -1.0

        if exam.organ and key.organ:
            if exam.organ == key.organ:
                score += 6.0
            else:
                return -1.0

        if exam.year is not None and key.year is not None:
            year_diff = abs(exam.year - key.year)
            if year_diff == 0:
                score += 4.0
            elif year_diff == 1:
                score += 0.5
            else:
                return -1.0

        if exam.exam_type and key.exam_type:
            if exam.exam_type == key.exam_type:
                score += 4.0
            else:
                return -1.0

        if exam.role_tokens and key.role_tokens:
            union = exam.role_tokens | key.role_tokens
            jaccard = len(exam.role_tokens & key.role_tokens) / len(union)
            score += 3.0 * jaccard

        exam_all_tokens = exam.tokens | exam.header_tokens
        key_all_tokens = key.tokens | key.header_tokens
        if exam_all_tokens and key_all_tokens:
            shared = exam_all_tokens & key_all_tokens
            score += min(12.0, len(shared) * 1.2)
            jaccard_all = len(shared) / len(exam_all_tokens | key_all_tokens)
            score += 4.0 * jaccard_all

        if exam.question_numbers and key.question_numbers:
            overlap = len(exam.question_numbers & key.question_numbers)
            score += (overlap / len(exam.question_numbers)) * 1.5

        if key.is_definitive:
            score += 2.0
        elif key.is_preliminar:
            score += 0.2
        return score

    def match_batch(
        self,
        exams: list[ExamSignature],
        keys: list[ExamSignature],
        *,
        min_score: float = 1.5,
        tie_breaker: Callable[[ExamSignature, list[ExamSignature]], ExamSignature | None]
        | None = None,
    ) -> dict[str, tuple[ExamSignature, float]]:
        """Matches exams to keys; applies Layer-3 LLM tie-breaker when top candidates tie."""
        candidates: list[tuple[float, int, int]] = []
        for e_idx, exam in enumerate(exams):
            scored_for_exam: list[tuple[float, int]] = []
            for k_idx, key in enumerate(keys):
                s = self.score_affinity(exam, key)
                if s >= min_score:
                    scored_for_exam.append((s, k_idx))
            if not scored_for_exam:
                continue
            scored_for_exam.sort(key=lambda x: x[0], reverse=True)
            if (
                tie_breaker is not None
                and len(scored_for_exam) >= 2
                and abs(scored_for_exam[0][0] - scored_for_exam[1][0]) < 0.15
                and keys[scored_for_exam[0][1]].is_definitive
                == keys[scored_for_exam[1][1]].is_definitive
            ):
                tied_keys = [keys[idx] for _, idx in scored_for_exam[:2]]
                chosen = tie_breaker(exam, tied_keys)
                if chosen is not None:
                    for s, k_idx in scored_for_exam:
                        if keys[k_idx].filename == chosen.filename:
                            candidates.append((s + 0.5, e_idx, k_idx))
                        else:
                            candidates.append((s, e_idx, k_idx))
                    continue
            for s, k_idx in scored_for_exam:
                candidates.append((s, e_idx, k_idx))

        candidates.sort(key=lambda item: item[0], reverse=True)
        matched: dict[str, tuple[ExamSignature, float]] = {}
        used_keys: set[int] = set()
        for s, e_idx, k_idx in candidates:
            exam_name = exams[e_idx].filename
            if exam_name in matched or k_idx in used_keys:
                continue
            matched[exam_name] = (keys[k_idx], s)
            used_keys.add(k_idx)
        return matched
