# SPDX-License-Identifier: AGPL-3.0-only
"""Normalizes extracted/generated mathematical and logical symbols into clean KaTeX LaTeX."""

from __future__ import annotations

import re

# Protect fenced code blocks, valid math blocks, inline code, and Brazilian currency (R$ 1.500,00)
_PROTECTED_RE = re.compile(
    r"(```[\s\S]*?```|\$\$[\s\S]+?\$\$|(?<!\\)\$(?!\$)[^$\n]+?(?<!\\)\$|`[^`\n]+`|R\$\s?\d[\d.,]*)"
)

# Windows legacy Symbol font PUA (U+F020..U+F0FF) -> standard Unicode
_WINDOWS_SYMBOL_PUA_MAP = str.maketrans(
    {
        "\uf020": " ",
        "\uf028": "(",
        "\uf029": ")",
        "\uf02b": "+",
        "\uf02c": ",",
        "\uf02d": "-",
        "\uf02e": ".",
        "\uf02f": "/",
        "\uf03c": "<",
        "\uf03d": "=",
        "\uf03e": ">",
        "\uf044": "Δ",
        "\uf053": "Σ",
        "\uf057": "Ω",
        "\uf061": "α",
        "\uf062": "β",
        "\uf064": "δ",
        "\uf065": "ε",
        "\uf067": "γ",
        "\uf06c": "λ",
        "\uf06d": "μ",
        "\uf070": "π",
        "\uf071": "θ",
        "\uf072": "ρ",
        "\uf073": "σ",
        "\uf074": "τ",
        "\uf077": "ω",
        "\uf0a2": "′",
        "\uf0a3": "≤",
        "\uf0a5": "∞",
        "\uf0a7": "§",
        "\uf0ac": "←",
        "\uf0ad": "↑",
        "\uf0ae": "→",
        "\uf0af": "↓",
        "\uf0b0": "°",
        "\uf0b1": "±",
        "\uf0b2": "″",
        "\uf0b3": "≥",
        "\uf0b4": "×",
        "\uf0b5": "∝",
        "\uf0b7": "•",
        "\uf0b8": "÷",
        "\uf0b9": "≠",
        "\uf0bb": "≈",
        "\uf0be": "—",
        "\uf0c4": "⊗",
        "\uf0c5": "⊕",
        "\uf0c6": "∅",
        "\uf0c7": "∩",
        "\uf0c8": "∪",
        "\uf0cc": "⊂",
        "\uf0cd": "⊆",
        "\uf0ce": "∈",
        "\uf0cf": "∉",
        "\uf0d6": "√",
        "\uf0d8": "¬",
        "\uf0d9": "∧",
        "\uf0da": "∨",
        "\uf0db": "⇔",
        "\uf0de": "⇒",
        "\uf0e5": "∑",
    }
)

_SUPERSCRIPT_MAP = str.maketrans(
    {
        "⁰": "0",
        "¹": "1",
        "²": "2",
        "³": "3",
        "⁴": "4",
        "⁵": "5",
        "⁶": "6",
        "⁷": "7",
        "⁸": "8",
        "⁹": "9",
        "ⁿ": "n",
        "⁻": "-",
        "⁺": "+",
    }
)

_SUPERSCRIPT_EXPR_RE = re.compile(r"([A-Za-z0-9\)\]σμθαβγλ])([⁰¹²³⁴⁵⁶⁷⁸⁹ⁿ⁻⁺]+)")

_GREEK_MAP: tuple[tuple[str, str], ...] = (
    ("π", r"\pi"),
    ("Δ", r"\Delta"),
    ("Σ", r"\Sigma"),
    ("Ω", r"\Omega"),
    ("θ", r"\theta"),
    ("α", r"\alpha"),
    ("β", r"\beta"),
    ("γ", r"\gamma"),
    ("δ", r"\delta"),
    ("ε", r"\varepsilon"),
    ("λ", r"\lambda"),
    ("μ", r"\mu"),
    ("ρ", r"\rho"),
    ("σ", r"\sigma"),
    ("τ", r"\tau"),
    ("ω", r"\omega"),
)
_GREEK_CHARS = "".join(re.escape(sym) for sym, _ in _GREEK_MAP)
_GREEK_EXPR_RE = re.compile(rf"(?:\d+(?:[.,]\d+)?\s*)?[{_GREEK_CHARS}]")

_MATH_SYMBOL_MAP: tuple[tuple[str, str], ...] = (
    ("⇔", r"\Leftrightarrow"),
    ("↔", r"\leftrightarrow"),
    ("⇒", r"\Rightarrow"),
    ("→", r"\rightarrow"),
    ("≤", r"\le"),
    ("≥", r"\ge"),
    ("≠", r"\neq"),
    ("≈", r"\approx"),
    ("±", r"\pm"),
    ("×", r"\times"),
    ("÷", r"\div"),
    ("¬", r"\neg"),
    ("∧", r"\land"),
    ("∨", r"\lor"),
    ("∀", r"\forall"),
    ("∃", r"\exists"),
    ("∈", r"\in"),
    ("∉", r"\notin"),
    ("⊂", r"\subset"),
    ("⊆", r"\subseteq"),
    ("∪", r"\cup"),
    ("∩", r"\cap"),
    ("∅", r"\emptyset"),
    ("∞", r"\infty"),
    ("∑", r"\sum"),
    ("∏", r"\prod"),
    ("∫", r"\int"),
)

_SYMBOL_CHARS = "".join(re.escape(sym) for sym, _ in _MATH_SYMBOL_MAP)
# Tight single-line math operand (variables like x, A, p, q, numbers, or short parenthesized terms)
# Never crosses newlines and never swallows Portuguese prose words like "diferentes".
_MATH_TOKEN = r"(?:\([^()\n]{1,18}\)|[A-Za-z](?![A-Za-zÀ-ÿ]{3})[A-Za-z0-9_]{0,2}|\d+(?:[.,]\d+)?)"
_MATH_OP = rf"(?:[{_SYMBOL_CHARS}√]|[=+\-*/])"
_UNICODE_MATH_EXPR_RE = re.compile(
    rf"(?<![A-Za-zÀ-ÿ0-9])"
    rf"(?:(?:[{_SYMBOL_CHARS}√][ ]*)?{_MATH_TOKEN}(?:[ ]*{_MATH_OP}[ ]*{_MATH_TOKEN})*"
    rf"[ ]*[{_SYMBOL_CHARS}√][ ]*(?:{_MATH_TOKEN}(?:[ ]*{_MATH_OP}[ ]*{_MATH_TOKEN})*)?"
    rf"|[{_SYMBOL_CHARS}√][ ]*{_MATH_TOKEN}(?:[ ]*{_MATH_OP}[ ]*{_MATH_TOKEN})*)"
)
_SQRT_RE = re.compile(r"√\s*(\([^)]+\)|[A-Za-z0-9.,]+)")
_POWER_CARET_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z0-9]+)\^(\{[^}]+\}|-?[A-Za-z0-9]+)")


def _sanitize_katex_formula(formula: str) -> str:
    """Fixes known KaTeX compatibility traps (aligned with TCE-GO-2027 audit rules)."""
    cleaned = formula.replace(r"\centernot", r"\not")
    if "√" in cleaned:
        cleaned = _SQRT_RE.sub(lambda m: rf"\sqrt{{{m.group(1).strip('()')}}}", cleaned)
        cleaned = cleaned.replace("√", r"\sqrt{}")
    return cleaned


def _convert_unicode_expr_to_latex(expr: str) -> str:
    leading = expr[: len(expr) - len(expr.lstrip())]
    trailing = expr[len(expr.rstrip()) :]
    core = expr.strip()
    if not core:
        return expr

    # Avoid wrapping standalone prose punctuation or trailing period
    punct_suffix = ""
    while core and core[-1] in ".,;:":
        punct_suffix = core[-1] + punct_suffix
        core = core[:-1].rstrip()
    if not core:
        return expr

    core = _SQRT_RE.sub(lambda m: rf"\sqrt{{{m.group(1).strip('()')}}}", core)
    for sym, latex_cmd in (*_MATH_SYMBOL_MAP, *_GREEK_MAP):
        if sym in core:
            core = core.replace(sym, f" {latex_cmd} ")
    core = re.sub(r"\s{2,}", " ", core).strip()
    return f"{leading}${core}${punct_suffix}{trailing}"


def _normalize_plain_segment(segment: str) -> str:
    if not segment:
        return segment

    # 0. Decode Windows legacy Symbol font PUA glyphs (e.g. \uf06d -> μ, \uf073 -> σ, \uf071 -> θ)
    segment = segment.translate(_WINDOWS_SYMBOL_PUA_MAP)
    # Normalize variance/power notation from PDFs where superscript "2" flattened (e.g. σ2 -> σ²)
    segment = re.sub(r"(?<![A-Za-zÀ-ÿ0-9])σ2\b", "σ²", segment)

    # 1. Convert explicit caret powers outside math mode first (e.g. 2^10, x^2)
    def _caret_repl(m: re.Match[str]) -> str:
        base, exp = m.group(1), m.group(2)
        if not exp.startswith("{") and len(exp) > 1:
            exp = f"{{{exp}}}"
        return f"${base}^{exp}$"

    text = _POWER_CARET_RE.sub(_caret_repl, segment)

    # 2. Convert Unicode superscripts (e.g. 2²⁰, x², σ²) into inline LaTeX
    def _sup_repl(m: re.Match[str]) -> str:
        base = m.group(1)
        exp = m.group(2).translate(_SUPERSCRIPT_MAP)
        exp_fmt = f"{{{exp}}}" if len(exp) > 1 else exp
        for sym, latex_cmd in _GREEK_MAP:
            if base == sym:
                base = latex_cmd
                break
        return f"${base}^{exp_fmt}$"

    text = _SUPERSCRIPT_EXPR_RE.sub(_sup_repl, text)

    # 3. Convert Unicode math/logic operators (≤, ≥, ≠, →, ∧, ∨, ¬, ∀, ∃, √, ∩, ∪, etc.)
    if any(ch in text for ch in ("√", *[s for s, _ in _MATH_SYMBOL_MAP])):
        parts = _PROTECTED_RE.split(text)
        rebuilt: list[str] = []
        for idx, part in enumerate(parts):
            if idx % 2 == 1:
                rebuilt.append(part)
            else:
                rebuilt.append(
                    _UNICODE_MATH_EXPR_RE.sub(
                        lambda m: _convert_unicode_expr_to_latex(m.group(0)), part
                    )
                )
        text = "".join(rebuilt)

    # 4. Convert remaining standalone Greek symbols (e.g. μ, 2σ, θ) without swallowing prose words
    if any(sym in text for sym, _ in _GREEK_MAP):
        def _greek_repl(m: re.Match[str]) -> str:
            raw = m.group(0)
            for sym, latex_cmd in _GREEK_MAP:
                if sym in raw:
                    raw = raw.replace(sym, latex_cmd)
            return f"${raw.strip()}$"

        parts = _PROTECTED_RE.split(text)
        text = "".join(
            p if idx % 2 == 1 else _GREEK_EXPR_RE.sub(_greek_repl, p)
            for idx, p in enumerate(parts)
        )

    return text


def normalize_math_to_latex(text: str) -> str:
    """Normalizes math/logic symbols to KaTeX-safe LaTeX, preserving currency & existing math."""
    if not text:
        return text

    parts = _PROTECTED_RE.split(text)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            if part.startswith("$"):
                out.append(_sanitize_katex_formula(part))
            else:
                out.append(part)
        else:
            out.append(_normalize_plain_segment(part))
    return "".join(out)
