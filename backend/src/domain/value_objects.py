# SPDX-License-Identifier: AGPL-3.0-only
"""Domain Value Objects (pure Python, zero framework dependencies)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

_MASK = "\x00"
_ESCAPED_DOLLAR_RE = re.compile(r"\\\$")
_BRL_CURRENCY_RE = re.compile(r"R\$(?=\s?\d)")
_SHELL_VAR_RE = re.compile(r"\$[A-Z_][A-Z0-9_]{1,}\b")
_BLOCK_MATH_RE = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
_INLINE_MATH_RE = re.compile(r"\$([^$\n]+?)\$")
_VALID_KEYS = frozenset({"A", "B", "C", "D", "E"})


def _mask_non_math(raw: str) -> str:
    masked = _ESCAPED_DOLLAR_RE.sub(f"\\{_MASK}", raw)
    return _BRL_CURRENCY_RE.sub(f"R{_MASK}", masked)


def sanitize_latex_text(raw: str) -> str:
    """
    Deterministically preserves valid $$...$$ and single-line $...$ math delimiters
    while escaping stray/unbalanced `$`, `$PATH` shell variables, and keeping `R$`.
    Never raises ValueError.
    """
    tokens: list[tuple[int, int, str]] = []
    # Protect already-escaped \$ and R$ currency
    protected = [False] * len(raw)
    for m in _ESCAPED_DOLLAR_RE.finditer(raw):
        for i in range(m.start(), m.end()):
            protected[i] = True
    for m in _BRL_CURRENCY_RE.finditer(raw):
        for i in range(m.start(), m.end()):
            protected[i] = True

    masked = _mask_non_math(raw)

    # Protect valid $$...$$ blocks
    for m in _BLOCK_MATH_RE.finditer(masked):
        if not any(protected[i] for i in range(m.start(), m.end())) and m.group(1).strip():
            tokens.append((m.start(), m.end(), raw[m.start() : m.end()]))
            for i in range(m.start(), m.end()):
                protected[i] = True

    # Protect valid inline $...$ spans (must not be a bare $VAR like $PATH without closing math)
    for m in _INLINE_MATH_RE.finditer(masked):
        if any(protected[i] for i in range(m.start(), m.end())):
            continue
        inner = m.group(1)
        if not inner.strip() or inner.startswith(" ") or inner.endswith(" "):
            continue
        # If there's a shell var inside without math operators, don't treat as math
        if _SHELL_VAR_RE.match(m.group(0).split()[0]) and "=" not in inner and "\\" not in inner:
            continue
        tokens.append((m.start(), m.end(), raw[m.start() : m.end()]))
        for i in range(m.start(), m.end()):
            protected[i] = True

    # Escape any remaining un-protected '$'
    out: list[str] = []
    for idx, ch in enumerate(raw):
        if ch == "$" and not protected[idx]:
            out.append(r"\$")
        else:
            out.append(ch)
    return "".join(out)


@dataclass(frozen=True)
class BoardMetadata:
    """Agnostic metadata about the source exam."""

    board: str = "Desconhecida"
    year: int | None = None
    organ: str | None = None
    role: str | None = None

    def __post_init__(self) -> None:
        if not self.board.strip():
            raise ValueError("Board name cannot be empty.")


@dataclass(frozen=True)
class LatexText:
    """Text with inline ($..$) or block ($$..$$) LaTeX; sanitizes stray $ without failing."""

    raw: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "raw", sanitize_latex_text(self.raw))

    @property
    def has_formula(self) -> bool:
        masked = _mask_non_math(self.raw)
        return "$" in masked


@dataclass(frozen=True)
class AlternativeMap:
    """Validated mapping of question alternatives (A-E)."""

    items: tuple[tuple[str, LatexText], ...]

    @classmethod
    def from_mapping(
        cls, data: Mapping[str, str], *, allow_incomplete: bool = False
    ) -> AlternativeMap:
        if not allow_incomplete and len(data) < 2:
            raise ValueError("At least 2 alternatives are required.")
        normalized: list[tuple[str, LatexText]] = []
        seen_keys: set[str] = set()
        for key, text in data.items():
            k = key.strip().upper()
            if k not in _VALID_KEYS:
                raise ValueError(f"Invalid alternative key: {key}")
            if k in seen_keys:
                raise ValueError(f"Duplicate alternative key: {k}")
            if not text.strip():
                raise ValueError(f"Alternative {k} cannot be empty.")
            seen_keys.add(k)
            normalized.append((k, LatexText(text.strip())))
        normalized.sort(key=lambda pair: pair[0])
        return cls(items=tuple(normalized))

    def to_dict(self) -> dict[str, str]:
        return {k: v.raw for k, v in self.items}

    def keys(self) -> tuple[str, ...]:
        return tuple(k for k, _ in self.items)


@dataclass(frozen=True)
class AssetReference:
    """Reference to a cropped figure saved under storage/assets/."""

    filename: str
    url: str
    alt_text: str | None = None
    column: int | None = None
    y0: float | None = None
    y1: float | None = None


@dataclass(frozen=True)
class SyllabusTopicQuery:
    """Normalized syllabus topic query enriched with parent axis context."""

    topic_id: str
    title: str
    keywords: tuple[str, ...] = ()
    parent_axis: str | None = None

    def to_query_text(self) -> str:
        parts = [self.parent_axis, self.title, *self.keywords]
        return " ".join(p.strip() for p in parts if p and p.strip())


@dataclass(frozen=True)
class TopicAdherence:
    """Adherence score of a question against a specific syllabus topic."""

    topic_id: str
    title: str
    score: float
