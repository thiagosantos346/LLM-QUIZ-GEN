# SPDX-License-Identifier: AGPL-3.0-only
"""Strategy Pattern for layout-aware exam question segmentation."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from src.application.services.math_normalizer import normalize_math_to_latex
from src.application.services.text_reflow import reflow_pdf_prose, trim_trailing_section_leak
from src.domain import (
    AlternativeMap,
    AnswerKeyEntry,
    AssetReference,
    BoardMetadata,
    ExtractedQuestion,
    LatexText,
    ParsedPage,
)

_ASSOC_HEADER_RE = re.compile(
    r"(?:(?:Aten[çc][ãa]o\s*:\s*)?As\s+quest[õo]es\s+de\s+n[úu]meros\s*0*(\d{1,3})\s*(?:a|ate|at[ée]|-|e)\s*0*(\d{1,3})"
    r"|Texto(?:\s+associado)?\s+(?:para\s+as|às|para\s+a)\s+quest[õo]es?\s*(?:de\s+)?(?:n[úu]meros?\s+)?0*(\d{1,3})\s*(?:a|ate|at[ée]|-|e)\s*0*(\d{1,3})"
    r"|(?:Leia|Considere)\s+[^.\n]{0,180}?\bpara\s+responder\s+(?:às|as)\s+quest[õo]es?\s*(?:de\s+)?(?:n[úu]meros?\s+)?0*(\d{1,3})\s*(?:a|ate|at[ée]|-|e)\s*0*(\d{1,3})"
    r"|Para\s+responder\s+(?:às|as)\s+quest[õo]es?\s*(?:de\s+)?(?:n[úu]meros?\s+)?0*(\d{1,3})\s*(?:a|ate|at[ée]|-|e)\s*0*(\d{1,3}))",
    re.IGNORECASE,
)
_PRE_Q_CHROME_RE = re.compile(
    r"^(?:\*\*)?(?:Prezado\(a\)|Coloque\s+seu\s+n[úu]mero|N[º°o]\s+de\s+Inscri|Nome\s*$|ASSINALE\s+A\s+RESPOSTA|"
    r"PROVA\s+DE\b|CONHECIMENTOS\s+(?:GERAIS|B[ÁA]SICOS|ESPEC[ÍI]FICOS)|L[ÍI]NGUA\s+PORTUGUESA|Aten[çc][ãa]o\s*:)",
    re.IGNORECASE,
)
_TEXT_REF_RE = re.compile(
    r"\b(?:texto|autor(?:a)?|cr[ôo]nica|poema|par[áa]grafo|narrador|trecho|obra|leitura|fragmento)\b",
    re.IGNORECASE,
)

_QUESTION_HEADER_RE = re.compile(
    r"^\s*(?:(?:QUEST[ÃA]O|Quest[ãa]o)\s*0*(\d{1,3})\b\s*[:.\-–]?\s*(.*)"
    r"|0*(\d{1,3})\s*[\.\-–]\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ0-9“\"‘\(].*))$",
)

_QUESTION_ISOLATED_RE = re.compile(r"^\s*(?:Quest[ãa]o\s+)?0*(\d{1,3})\s*$", re.IGNORECASE)

_CEBRASPE_ITEM_RE = re.compile(r"^\s*0*(\d{1,3})\s+([A-ZÁÉÍÓÚÂÊÔÃÕÇ\"“‘\(].*)$")
_CEBRASPE_NEXT_ITEM_RE = re.compile(r"^\s*0*(\d{1,3})\s+(\S.*)$")
_CEBRASPE_UNIT_TAIL_RE = re.compile(
    r"^(?:[mkMGT]?Hz|[KMGT]?B(?:ps)?|[kmc]?m\b|ms\b|kg\b|s\b|%|bits?\b|bytes?\b)",
)

_CEBRASPE_BLOCK_BREAK_RE = re.compile(
    r"^(?:Com base n|Acerca d|Julgue os|A respeito d|"
    r"Considerando |No que se refere|Quanto a|Tendo em vista|"
    r"Com rela[çc][ãa]o a|Em rela[çc][ãa]o a)",
    re.IGNORECASE,
)

# Standalone section/discipline banners or shared-context openers that terminate a finished question
_POST_ALT_SECTION_BANNER_RE = re.compile(
    r"^(?:\*\*)?(?:"
    r"CONHECIMENTOS\s+(?:B[ÁA]SICOS|ESPEC[ÍI]FICOS|GERAIS)(?:\s+(?:B[ÁA]SICOS|AVAN[ÇC]ADOS))?"
    r"|PROVA\s+(?:DE\b|DISCURSIVA\b)"
    r"|QUEST(?:[ÃA]O|[ÕO]ES)\s+DISCURSIVAS?\b"
    r"|ESTUDO\s+DE\s+CASO\b"
    r"|INSTRU[ÇC][ÃA]O\b"
    r"|READ\s+THE\s+TEXT\s+AND\s+ANSWER\b"
    r"|Quando\s+referenciadas,\s+considere\b"
    r"|Considere\s+o\s+script\s+abaixo\b"
    r"|Realiza[çc][ãa]o\s*$"
    r"|PARA\s+VOC[ÊE]\s+DESTACAR\b"
    r")(?:\*\*)?",
    re.IGNORECASE,
)
_STANDALONE_BOLD_HEADING_RE = re.compile(r"^\*\*([^*]{4,80})\*\*$")

_ALT_LINE_RE = re.compile(r"^\s*(?:\(([A-E])\)|([A-E])[\)\.])\s*")

_PAREN_ALT_SPLIT_RE = re.compile(r"(?:^|\n|\s{2,})\(([A-E])\)\s+")
_ALPHA_ALT_SPLIT_RE = re.compile(r"(?:^|\n)([A-E])[\)\.]\s+")


@dataclass(frozen=True)
class SharedContextBlock:
    start_number: int
    end_number: int
    text: str
    assets: tuple[AssetReference, ...] = ()


@dataclass(frozen=True)
class _PositionedLine:
    text: str
    page_number: int
    column: int | None
    y0: float | None
    y1: float | None
    page_assets: tuple[AssetReference, ...]
    has_spatial: bool


class IExamParserStrategy(ABC):
    """Strategy interface for segmenting parsed pages into agnostic questions."""

    @abstractmethod
    def segment(
        self,
        pages: list[ParsedPage],
        exam_uid: str,
        metadata: BoardMetadata,
        answer_key: dict[int, AnswerKeyEntry] | None = None,
    ) -> list[ExtractedQuestion]: ...


class GenericExamParserStrategy(IExamParserStrategy):
    """Deterministic segmenter handling SharedContextBlock, A-E splitting and spatial assets."""

    def segment(
        self,
        pages: list[ParsedPage],
        exam_uid: str,
        metadata: BoardMetadata,
        answer_key: dict[int, AnswerKeyEntry] | None = None,
    ) -> list[ExtractedQuestion]:
        lines = self._flatten_pages(pages)
        associated_blocks: list[SharedContextBlock] = []
        raw_questions: list[
            tuple[int, list[str], int, int | None, float | None, bool, tuple[AssetReference, ...]]
        ] = []

        current_assoc: tuple[int, int, list[str], int, int | None, float | None] | None = None
        current_q: (
            tuple[int, list[str], int, int | None, float | None, bool, set[AssetReference]] | None
        ) = None

        def flush_assoc(end_y: float | None = None) -> None:
            nonlocal current_assoc
            if current_assoc is not None:
                start_n, end_n, buf, pg, col, y0 = current_assoc
                body = "\n".join(buf).strip()
                if body:
                    shared_assets = self._collect_assets_in_span(pages, pg, col, y0, end_y)
                    associated_blocks.append(
                        SharedContextBlock(
                            start_number=start_n,
                            end_number=end_n,
                            text=body,
                            assets=shared_assets,
                        )
                    )
                current_assoc = None

        last_q_num = 0

        def flush_q() -> None:
            nonlocal current_q, last_q_num
            if current_q is not None:
                num, buf, pg, col, y0, has_sp, legacy_assets = current_q
                last_q_num = max(last_q_num, num)
                raw_questions.append(
                    (
                        num,
                        buf,
                        pg,
                        col,
                        y0,
                        has_sp,
                        tuple(sorted(legacy_assets, key=lambda a: a.filename)),
                    )
                )
                current_q = None

        is_cebraspe_board = (
            "cebraspe" in metadata.board.lower() or "cespe" in metadata.board.lower()
        )

        def current_alt_count() -> int:
            if current_q is None:
                return 0
            found: set[str] = set()
            for q_ln in current_q[1]:
                m_a = _ALT_LINE_RE.match(q_ln)
                if m_a:
                    found.add((m_a.group(1) or m_a.group(2)).upper())
            return len(found)

        def should_start_question(
            qnum: int, strict_progression: bool, isolated_digit: bool = False
        ) -> bool:
            if not (1 <= qnum <= 150):
                return False
            ref_num = current_q[0] if current_q is not None else last_q_num
            if ref_num == 0:
                return True
            if not strict_progression:
                return True
            if isolated_digit:
                # Bare isolated digits (e.g. a floating fraction numerator "2" before Q20)
                # must strictly advance forward from the last seen question number
                return ref_num < qnum <= ref_num + 5
            if current_q is None:
                return qnum > ref_num
            return (current_alt_count() >= 4 and qnum > ref_num) or qnum == ref_num + 1

        pre_q_lines: list[str] = []
        implicit_opening_text: str | None = None
        implicit_opening_start_q: int | None = None
        skip_until_idx = -1

        for idx_ln, item in enumerate(lines):
            if idx_ln <= skip_until_idx:
                continue

            # Check single-line or wrapped multi-line (up to 4 lines) associated-text header
            assoc_match = _ASSOC_HEADER_RE.search(item.text)
            assoc_end_idx = idx_ln
            if assoc_match is None and item.text.strip():
                window_parts = [item.text.strip()]
                for look in range(1, 4):
                    if idx_ln + look >= len(lines):
                        break
                    nxt = lines[idx_ln + look]
                    if nxt.page_number != item.page_number or nxt.column != item.column:
                        break
                    if not nxt.text.strip():
                        break
                    window_parts.append(nxt.text.strip())
                    combined = " ".join(window_parts)
                    m_win = _ASSOC_HEADER_RE.search(combined)
                    if m_win:
                        assoc_match = m_win
                        assoc_end_idx = idx_ln + look
                        break

            if assoc_match:
                flush_q()
                flush_assoc(item.y0)
                pre_q_lines.clear()
                g = [grp for grp in assoc_match.groups() if grp is not None]
                s_n, e_n = int(g[0]), int(g[1])
                # Skip trailing short header continuation word (e.g. "seguinte." / "abaixo.")
                if assoc_end_idx + 1 < len(lines):
                    nxt_after = lines[assoc_end_idx + 1]
                    if (
                        nxt_after.page_number == item.page_number
                        and nxt_after.column == item.column
                        and re.match(
                            r"^(?:seguinte|abaixo|a\s+seguir)[\.\:\s]*$",
                            nxt_after.text.strip(),
                            re.IGNORECASE,
                        )
                    ):
                        assoc_end_idx += 1
                skip_until_idx = assoc_end_idx
                current_assoc = (
                    min(s_n, e_n),
                    max(s_n, e_n),
                    [],
                    item.page_number,
                    item.column,
                    item.y0,
                )
                continue

            q_match = _QUESTION_HEADER_RE.match(item.text)
            if q_match:
                num = int(q_match.group(1) or q_match.group(3))
                is_explicit_word = q_match.group(1) is not None
                if should_start_question(num, strict_progression=not is_explicit_word):
                    if (
                        not raw_questions
                        and current_q is None
                        and current_assoc is None
                        and implicit_opening_text is None
                    ):
                        cand_pre = "\n".join(pre_q_lines).strip()
                        if len(cand_pre) >= 250:
                            implicit_opening_text = cand_pre
                            implicit_opening_start_q = num
                    pre_q_lines.clear()
                    flush_assoc(item.y0)
                    flush_q()
                    tail = (
                        q_match.group(2) if q_match.group(1) else q_match.group(4) or ""
                    ).strip()
                    buf = [tail] if tail else []
                    legacy = set() if item.has_spatial else set(item.page_assets)
                    current_q = (
                        num,
                        buf,
                        item.page_number,
                        item.column,
                        item.y0,
                        item.has_spatial,
                        legacy,
                    )
                    continue

            iso_match = _QUESTION_ISOLATED_RE.match(item.text)
            if iso_match:
                num = int(iso_match.group(1))
                is_bare_digit = item.text.strip().isdigit()
                if should_start_question(
                    num, strict_progression=True, isolated_digit=is_bare_digit
                ):
                    if (
                        not raw_questions
                        and current_q is None
                        and current_assoc is None
                        and implicit_opening_text is None
                    ):
                        cand_pre = "\n".join(pre_q_lines).strip()
                        if len(cand_pre) >= 250:
                            implicit_opening_text = cand_pre
                            implicit_opening_start_q = num
                    pre_q_lines.clear()
                    flush_assoc(item.y0)
                    flush_q()
                    legacy = set() if item.has_spatial else set(item.page_assets)
                    current_q = (
                        num,
                        [],
                        item.page_number,
                        item.column,
                        item.y0,
                        item.has_spatial,
                        legacy,
                    )
                    continue

            if is_cebraspe_board:
                ceb_match = _CEBRASPE_ITEM_RE.match(item.text)
                if ceb_match is None and current_q is not None:
                    nxt_m = _CEBRASPE_NEXT_ITEM_RE.match(item.text)
                    if nxt_m and int(nxt_m.group(1)) == current_q[0] + 1:
                        ceb_match = nxt_m
                if ceb_match:
                    num = int(ceb_match.group(1))
                    tail_txt = ceb_match.group(2).strip()
                    is_unit_wrap = bool(_CEBRASPE_UNIT_TAIL_RE.match(tail_txt))
                    cur_num = current_q[0] if current_q is not None else 0
                    valid_progression = (
                        (current_q is None and 1 <= num <= 150)
                        or (current_q is not None and cur_num < num <= cur_num + 15)
                    )
                    if 1 <= num <= 150 and not is_unit_wrap and valid_progression:
                        flush_assoc(item.y0)
                        flush_q()
                        legacy = set() if item.has_spatial else set(item.page_assets)
                        current_q = (
                            num,
                            [tail_txt],
                            item.page_number,
                            item.column,
                            item.y0,
                            item.has_spatial,
                            legacy,
                        )
                        continue
                if (
                    current_q is not None
                    and _CEBRASPE_BLOCK_BREAK_RE.match(item.text.strip())
                    and len(" ".join(current_q[1])) > 75
                ):
                    flush_q()
                    continue

            if current_q is not None:
                stripped_ln = item.text.strip()
                if not is_cebraspe_board and stripped_ln and current_alt_count() >= 4:
                    # Terminate current question cleanly when a new section/discipline banner
                    # or shared-context opener appears after the last alternative
                    if _POST_ALT_SECTION_BANNER_RE.match(stripped_ln):
                        flush_q()
                        continue
                    bold_m = _STANDALONE_BOLD_HEADING_RE.match(stripped_ln)
                    if bold_m and not bold_m.group(1).rstrip().endswith((".", ";", "!", "?", ":")):
                        prev_non_empty = next(
                            (p.strip() for p in reversed(current_q[1]) if p.strip()), ""
                        )
                        if prev_non_empty.endswith((".", ";", "!", "?", ")")) or not prev_non_empty:
                            flush_q()
                            continue
                current_q[1].append(item.text)
                if not item.has_spatial:
                    current_q[6].update(item.page_assets)
            elif current_assoc is not None:
                current_assoc[2].append(item.text)
            elif not raw_questions and not is_cebraspe_board:
                s_pre = item.text.strip()
                if _PRE_Q_CHROME_RE.match(s_pre):
                    if re.match(r"^(?:\*\*)?PROVA\s+DE\b", s_pre, re.IGNORECASE):
                        pre_q_lines.clear()
                else:
                    pre_q_lines.append(item.text)

        flush_assoc()
        flush_q()

        # Attach implicit opening text (e.g. FUMARC opening essay before Q1) to consecutive
        # opening questions that reference the text, stopping at the first explicit assoc block
        if implicit_opening_text and implicit_opening_start_q is not None:
            first_explicit_start = min(
                (b.start_number for b in associated_blocks), default=999
            )
            implicit_end = implicit_opening_start_q - 1
            for q_num, q_lns, *_ in raw_questions:
                if q_num < implicit_opening_start_q:
                    continue
                if q_num >= first_explicit_start or q_num > implicit_opening_start_q + 12:
                    break
                joined_q = " ".join(q_lns)
                if _TEXT_REF_RE.search(joined_q) or q_num <= implicit_opening_start_q + 2:
                    implicit_end = q_num
            if implicit_end >= implicit_opening_start_q:
                associated_blocks.insert(
                    0,
                    SharedContextBlock(
                        start_number=implicit_opening_start_q,
                        end_number=implicit_end,
                        text=implicit_opening_text,
                        assets=(),
                    ),
                )

        questions: list[ExtractedQuestion] = []
        seen_uid_counts: dict[str, int] = {}
        for idx, (num, q_lines, pg, col, y0, has_sp, legacy_assets) in enumerate(raw_questions):
            statement_text, alts, warning = self._split_statement_and_alternatives(
                q_lines, metadata.board
            )
            if not statement_text:
                continue
            # Discard fake questions made of blank ruled essay lines ("----") or tiny noise
            alnum_chars = sum(1 for ch in statement_text if ch.isalnum())
            if alnum_chars < 10:
                continue

            assoc_matches = [
                b for b in associated_blocks if b.start_number <= num <= b.end_number
            ]
            assoc_text = (
                "\n\n".join(b.text for b in assoc_matches) if assoc_matches else None
            )

            if has_sp:
                end_y: float | None = None
                for nxt_num, _nl, n_pg, n_col, n_y0, _nsp, _la in raw_questions[idx + 1 :]:
                    _ = nxt_num
                    if n_pg == pg and n_col == col and n_y0 is not None:
                        end_y = n_y0
                        break
                q_assets = list(self._collect_assets_in_span(pages, pg, col, y0, end_y))
                for b in assoc_matches:
                    for a in b.assets:
                        if a not in q_assets:
                            q_assets.append(a)
                resolved_assets = tuple(q_assets)
            else:
                resolved_assets = legacy_assets

            base_uid = f"{exam_uid}-q{num}"
            occ = seen_uid_counts.get(base_uid, 0) + 1
            seen_uid_counts[base_uid] = occ
            uid = base_uid if occ == 1 else f"{base_uid}-s{occ}"
            entry = answer_key.get(num) if answer_key else None
            normalized_stmt = normalize_math_to_latex(reflow_pdf_prose(statement_text))
            normalized_assoc = (
                normalize_math_to_latex(reflow_pdf_prose(assoc_text)) if assoc_text else None
            )
            normalized_alts = AlternativeMap(
                items=tuple(
                    (
                        k,
                        LatexText(
                            normalize_math_to_latex(
                                reflow_pdf_prose(trim_trailing_section_leak(v.raw))
                            )
                        ),
                    )
                    for k, v in alts.items
                )
            )
            q = ExtractedQuestion(
                uid=uid,
                exam_uid=exam_uid,
                original_number=num,
                metadata=metadata,
                associated_text=normalized_assoc,
                statement=LatexText(normalized_stmt),
                alternatives=normalized_alts,
                assets=resolved_assets,
                extraction_warning=warning,
            )
            if entry is not None:
                q = q.with_answer_key(entry)
            questions.append(q)
        return questions

    def _flatten_pages(self, pages: list[ParsedPage]) -> list[_PositionedLine]:
        out: list[_PositionedLine] = []
        for page in pages:
            if page.blocks:
                for blk in page.blocks:
                    split_lines = blk.text.splitlines() if blk.text else [""]
                    for ln in split_lines:
                        out.append(
                            _PositionedLine(
                                text=ln,
                                page_number=page.page_number,
                                column=blk.column,
                                y0=blk.y0,
                                y1=blk.y1,
                                page_assets=page.assets,
                                has_spatial=True,
                            )
                        )
            else:
                for ln in page.markdown_text.splitlines():
                    out.append(
                        _PositionedLine(
                            text=ln,
                            page_number=page.page_number,
                            column=None,
                            y0=None,
                            y1=None,
                            page_assets=page.assets,
                            has_spatial=False,
                        )
                    )
        return out

    def _collect_assets_in_span(
        self,
        pages: list[ParsedPage],
        page_number: int,
        column: int | None,
        y0: float | None,
        y1: float | None,
    ) -> tuple[AssetReference, ...]:
        page = next((p for p in pages if p.page_number == page_number), None)
        if page is None or not page.assets or y0 is None:
            return ()
        matched: list[AssetReference] = []
        for asset in page.assets:
            if asset.y0 is None or asset.y1 is None:
                continue
            if (
                column is not None
                and asset.column is not None
                and asset.column != 0
                and column != 0
                and asset.column != column
            ):
                continue
            img_center = (asset.y0 + asset.y1) / 2.0
            if img_center >= y0 - 8.0 and (y1 is None or img_center < y1):
                matched.append(asset)
        return tuple(matched)

    def _split_statement_and_alternatives(
        self, lines: list[str], board: str
    ) -> tuple[str, AlternativeMap, str | None]:
        # Preserve blank lines (paragraph/stanza breaks) while collapsing consecutive blanks
        cleaned_lines: list[str] = []
        for raw in lines:
            s = raw.strip()
            if not s:
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
            else:
                cleaned_lines.append(s)
        body = "\n".join(cleaned_lines).strip()
        if not body:
            return "", AlternativeMap(items=()), "alternativas_incompletas"

        alts, stmt = self._extract_with_regex(body, _PAREN_ALT_SPLIT_RE)
        if len(alts) < 2:
            alts2, stmt2 = self._extract_with_regex(body, _ALPHA_ALT_SPLIT_RE)
            if len(alts2) > len(alts):
                alts, stmt = alts2, stmt2

        if len(alts) >= 2:
            return stmt, AlternativeMap.from_mapping(alts), None

        low_board = board.lower()
        low_body = body.lower()
        is_cebraspe = (
            "cebraspe" in low_board
            or "cespe" in low_board
            or "julgue o item" in low_body
            or "julgue os itens" in low_body
            or (
                low_board in ("", "desconhecida")
                and ("certo" in low_body and "errado" in low_body)
                and len(body) < 600
            )
        )
        if is_cebraspe:
            return body, AlternativeMap.from_mapping({"A": "Certo", "B": "Errado"}), None

        return (
            stmt or body,
            AlternativeMap.from_mapping(alts, allow_incomplete=True),
            "alternativas_incompletas",
        )

    def _extract_with_regex(
        self, body: str, pattern: re.Pattern[str]
    ) -> tuple[dict[str, str], str]:
        matches = list(pattern.finditer(body))
        if not matches:
            return {}, body
        stmt = body[: matches[0].start()].strip()
        alts: dict[str, str] = {}
        for idx, m in enumerate(matches):
            key = m.group(1).upper()
            val_start = m.end()
            val_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
            val = " ".join(body[val_start:val_end].split()).strip()
            if key not in alts and val:
                alts[key] = val
        return alts, stmt


class TwoColumnExamParserStrategy(GenericExamParserStrategy):
    """Strategy specialized for two-column exam layouts (already linearized left-to-right)."""


class WebHtmlParserStrategy(GenericExamParserStrategy):
    """Strategy specialized for clean text extracted from HTML exam pages."""
