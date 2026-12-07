# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic PDF prose reflow, hyphenation repair, and section-leak trimming."""

from __future__ import annotations

import re

# Prefixes where a Portuguese compound hyphen MUST be preserved when rejoining across line breaks
_KEEP_HYPHEN_PREFIXES = frozenset(
    {
        "anti",
        "auto",
        "bem",
        "co",
        "contra",
        "ex",
        "extra",
        "guarda",
        "infra",
        "inter",
        "intra",
        "macro",
        "mal",
        "micro",
        "mini",
        "multi",
        "pos",
        "pós",
        "pre",
        "pré",
        "porta",
        "pseudo",
        "queixa",
        "semi",
        "sobre",
        "sub",
        "super",
        "ultra",
        "vice",
    }
)

_STRUCTURAL_START_RE = re.compile(
    r"^(?:"
    r"(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\s*[\.\-–\)]\s+"
    r"|\d{1,2}\s*[\.\)]\s+"
    r"|[•●▪◦\-\*–]\s+"
    r"|\([A-E]\)\s+"
    r"|[A-E][\)\.]\s+"
    r"|\|"
    r"|\$\$"
    r"|```"
    r")"
)

_NUMERIC_TABLE_ROW_RE = re.compile(r"(?:\b\d+(?:[.,]\d+)?\b\s+){3,}\b\d+(?:[.,]\d+)?\b")
_ISOLATED_MARGIN_NUM_RE = re.compile(r"^\s*\d{1,2}\s*$")
_TERMINAL_PUNCT_RE = re.compile(r"[\.\?\!\:\;\"”\)\]]$")
_HYPHEN_END_RE = re.compile(r"([A-Za-zÀ-ÿ]+)-$")
_INLINE_BROKEN_HYPHEN_RE = re.compile(r"\b([A-Za-zÀ-ÿ]{2,})-\s+([a-zà-ÿ]{2,}|CETO\b)")
_LEADING_LOWER_RE = re.compile(r"^[a-zà-ÿ,;:\)\]]")

_SECTION_LEAK_RE = re.compile(
    r"\s+(?:"
    r"QUEST[ÃA]O\s+DISCURSIVA\b"
    r"|PROVA\s+DISCURSIVA\b"
    r"|CONHECIMENTOS\s+(?:B[ÁA]SICOS|ESPEC[ÍI]FICOS|GERAIS)\b"
    r"|L[ÍI]NGUA\s+(?:PORTUGUESA|INGLESA|ESPANHOLA)\b"
    r"|RACIOC[ÍI]NIO\s+L[ÓO]GICO\b"
    r"|DIREITO\s+(?:CONSTITUCIONAL|ADMINISTRATIVO|CIVIL|PENAL|TRIBUT[ÁA]RIO|DO\s+TRABALHO)\b"
    r"|NO[ÇC][ÕO]ES\s+DE\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ]{3,}"
    r"|REDA[ÇC][ÃA]O\b"
    r"|Texto(?:\s+associado)?\s+para\s+as\s+quest[õo]es\b"
    r"|Aten[çc][ãa]o\s*:\s*As\s+quest[õo]es\s+de\s+n[úu]meros\b"
    r")",
)


def _join_hyphenated(prev: str, nxt: str) -> str:
    m = _HYPHEN_END_RE.search(prev)
    if m and _LEADING_LOWER_RE.match(nxt):
        prefix = m.group(1).lower()
        if prefix in _KEEP_HYPHEN_PREFIXES:
            return f"{prev}{nxt}"
        return f"{prev[:-1]}{nxt}"
    return f"{prev} {nxt}"


def _reflow_prose_block(block: str) -> str:
    raw_lines = [ln.strip() for ln in block.splitlines()]
    # Filter isolated CEBRASPE line-numbering digits (e.g. "4", "7", "10") between prose lines
    lines: list[str] = []
    for idx, ln in enumerate(raw_lines):
        if not ln:
            if lines and lines[-1] != "":
                lines.append("")
            continue
        if _ISOLATED_MARGIN_NUM_RE.match(ln):
            prev_text = raw_lines[idx - 1] if idx > 0 else ""
            next_text = raw_lines[idx + 1] if idx + 1 < len(raw_lines) else ""
            if prev_text and next_text and not _ISOLATED_MARGIN_NUM_RE.match(next_text):
                continue
        lines.append(ln)

    if not lines:
        return ""

    out: list[str] = []
    for ln in lines:
        if ln == "":
            if out and out[-1] != "":
                out.append("")
            continue

        if not out or out[-1] == "":
            out.append(ln)
            continue

        prev = out[-1]
        # Keep numeric table rows on separate lines (never flatten actuarial/data tables)
        if _NUMERIC_TABLE_ROW_RE.search(ln) or _NUMERIC_TABLE_ROW_RE.search(prev):
            out.append(ln)
            continue

        # Keep structural breaks intact (Roman numerals, numbered premises, bullets, tables, math)
        if _STRUCTURAL_START_RE.match(ln) or _STRUCTURAL_START_RE.match(prev) and (
            _TERMINAL_PUNCT_RE.search(prev)
        ):
            out.append(ln)
            continue

        # Rejoin broken hyphenation across line breaks
        if _HYPHEN_END_RE.search(prev) and _LEADING_LOWER_RE.match(ln):
            out[-1] = _join_hyphenated(prev, ln)
            continue

        # Join wrapped prose continuation lines
        if not _TERMINAL_PUNCT_RE.search(prev) or _LEADING_LOWER_RE.match(ln):
            out[-1] = f"{prev} {ln}"
            continue

        # Keep separation after intro lines ending in ':'
        if prev.endswith(":"):
            out.append(ln)
        else:
            out[-1] = f"{prev} {ln}"

    joined = "\n".join(out).strip()

    def _fix_inline_hyphen(m: re.Match[str]) -> str:
        left, right = m.group(1), m.group(2)
        if left.lower() in _KEEP_HYPHEN_PREFIXES and right.upper() != "CETO":
            return f"{left}-{right}"
        # Keep enclitic pronouns (e.g. "perde-se", "torna-se", "apresenta-se")
        enclitics = {"se", "lo", "la", "los", "las", "me", "te", "nos", "vos", "lhe", "lhes"}
        if right.lower() in enclitics:
            return f"{left}-{right}"
        return f"{left}{right}"

    return _INLINE_BROKEN_HYPHEN_RE.sub(_fix_inline_hyphen, joined)


_CODE_LINE_RE = re.compile(
    r"^\s*(?:"
    r"#include\b|using\s+[A-Z]|namespace\s+\w+|package\s+[\w\.]+|import\s+[\w\.\{\*]"
    r"|(?:public|private|protected|static|final|abstract|virtual|override)\s+"
    r"|(?:class|interface|struct|enum|def|function|func|fn)\s+\w+"
    r"|(?:int|char|void|float|double|boolean|bool|string|String|var|let|const)\s+\w+"
    r"|(?:if|else\s+if|for|while|switch|catch)\s*\("
    r"|(?:else|try|finally|do)\s*\{?$"
    r"|return\b|break;|continue;"
    r"|(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE|FROM|WHERE|GROUP\s+BY|ORDER\s+BY|HAVING|JOIN|INNER\s+JOIN|LEFT\s+JOIN)\b"
    r"|(?:Console\.Write|System\.out|printf|scanf|gets|puts|print)\s*\("
    r"|\{|\}|^\s*\}\s*else\b"
    r"|</?[a-zA-Z][\w\-]*(?:\s+[^>]*)?>)"
)
_CODE_SEMICOLON_RE = re.compile(
    r"^[A-Za-z_][\w\.\[\]]*\s*(?:=|\(|\+\+|--|\+=|-=).*;\s*$"
)
_CODE_BRACE_ONLY_RE = re.compile(r"^\s*[\{\}]\s*;?\s*$")


def _is_code_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if _CODE_LINE_RE.match(stripped):
        return True
    if _CODE_BRACE_ONLY_RE.match(stripped):
        return True
    return bool(
        _CODE_SEMICOLON_RE.match(stripped) and not re.search(r"[àáâãéêíóôõúç]", stripped.lower())
    )


def _reindent_code_lines(lines: list[str]) -> list[str]:
    """Preserves existing indentation or applies brace-based indentation if PDF flattened it."""
    has_existing_indent = any(ln.startswith("  ") for ln in lines if ln.strip())
    if has_existing_indent:
        non_empty = [ln for ln in lines if ln.strip()]
        min_indent = min(len(ln) - len(ln.lstrip(" ")) for ln in non_empty) if non_empty else 0
        return [ln[min_indent:] if len(ln) >= min_indent else ln for ln in lines]

    # Fallback: brace-based indentation for C/C#/Java/JS blocks flattened by PDF extraction
    depth = 0
    indented: list[str] = []
    for raw in lines:
        s = raw.strip()
        if not s:
            indented.append("")
            continue
        if s.startswith("}"):
            depth = max(0, depth - 1)
        indented.append(f"{'  ' * depth}{s}")
        opens = s.count("{")
        closes = s.count("}")
        if s.startswith("}"):
            closes -= 1
        depth = max(0, depth + opens - closes)
    return indented


def wrap_code_blocks(text: str) -> str:
    """Detects contiguous source-code runs (C/C#/Java/JS/Python/SQL) and fences them with ```."""
    if not text or "```" in text:
        return text

    lines = text.splitlines()
    out: list[str] = []
    code_buf: list[str] = []

    def flush_code() -> None:
        nonlocal code_buf
        if len(code_buf) >= 2:
            formatted = _reindent_code_lines(code_buf)
            out.append("```")
            out.extend(formatted)
            out.append("```")
        else:
            out.extend(code_buf)
        code_buf = []

    brace_depth = 0
    open_quote = False
    for ln in lines:
        in_open_block = bool(code_buf) and (brace_depth > 0 or open_quote)
        if _is_code_line(ln) or (in_open_block and ln.strip()):
            code_buf.append(ln)
            brace_depth = max(0, brace_depth + ln.count("{") - ln.count("}"))
            if ln.count('"') % 2 == 1:
                open_quote = not open_quote
        elif code_buf and not ln.strip():
            # Keep single blank line inside code if followed by more code
            code_buf.append("")
        else:
            if code_buf:
                # Trim trailing blank lines from code buffer
                while code_buf and not code_buf[-1].strip():
                    code_buf.pop()
                flush_code()
                brace_depth = 0
                open_quote = False
            out.append(ln)
    if code_buf:
        while code_buf and not code_buf[-1].strip():
            code_buf.pop()
        flush_code()
    return "\n".join(out)


def reflow_pdf_prose(text: str) -> str:
    """Rebuilds coherent prose paragraphs while preserving fenced code blocks intact."""
    if not text:
        return text

    with_code = wrap_code_blocks(text)
    parts = re.split(r"(```[\s\S]*?```)", with_code)
    rebuilt: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            rebuilt.append(part.strip())
        else:
            cleaned = _reflow_prose_block(part)
            if cleaned:
                rebuilt.append(cleaned)
    return "\n\n".join(rebuilt).strip()


def trim_trailing_section_leak(alt_text: str) -> str:
    """Trims leaked next-section headers or essay prompts from the end of an alternative."""
    if not alt_text or len(alt_text) < 40:
        return alt_text
    m = _SECTION_LEAK_RE.search(alt_text)
    if m and m.start() >= 4:
        return alt_text[: m.start()].strip()
    return alt_text
