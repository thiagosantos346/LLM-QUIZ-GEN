# SPDX-License-Identifier: AGPL-3.0-only
"""Domain Value Objects (pure Python, zero framework dependencies)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

_MASK = "\x00"
_ESCAPED_DOLLAR_RE = re.compile(r"\\\$")
_BRL_CURRENCY_RE = re.compile(r"R\$(?=\s?\d)")
_VALID_KEYS = frozenset({"A", "B", "C", "D", "E"})


def _mask_non_math(raw: str) -> str:
    masked = _ESCAPED_DOLLAR_RE.sub(f"\\{_MASK}", raw)
    return _BRL_CURRENCY_RE.sub(f"R{_MASK}", masked)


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
    """Text that may contain inline ($...$) or block ($$...$$) LaTeX without breaking R$."""

    raw: str

    def __post_init__(self) -> None:
        masked = _mask_non_math(self.raw)
        if masked.count("$$") % 2 != 0:
            raise ValueError("Unbalanced $$ LaTeX delimiter.")
        without_blocks = masked.replace("$$", "")
        if without_blocks.count("$") % 2 != 0:
            raise ValueError("Unbalanced $ LaTeX delimiter.")

    @property
    def has_formula(self) -> bool:
        masked = _mask_non_math(self.raw)
        return "$" in masked


@dataclass(frozen=True)
class AlternativeMap:
    """Validated mapping of question alternatives (A-E)."""

    items: tuple[tuple[str, LatexText], ...]

    @classmethod
    def from_mapping(cls, data: Mapping[str, str]) -> AlternativeMap:
        if len(data) < 2:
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
