# SPDX-License-Identifier: AGPL-3.0-only
"""BM25 lexical search adapter preserving Portuguese law numbers and acronyms."""

from __future__ import annotations

import re
import unicodedata

from rank_bm25 import BM25Plus

from src.domain import ILexicalSearchPort, LexicalHit

_STOPWORDS = frozenset(
    {
        "a",
        "as",
        "o",
        "os",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "em",
        "na",
        "no",
        "nas",
        "nos",
        "para",
        "por",
        "com",
        "sem",
        "e",
        "ou",
        "que",
        "se",
        "um",
        "uma",
    }
)
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)*")


def tokenize_portuguese(text: str) -> list[str]:
    """Tokenizes Portuguese text while keeping compound law numbers/acronyms intact and indexed."""
    nfd = unicodedata.normalize("NFD", text)
    ascii_lower = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()
    tokens: list[str] = []
    for tok in _TOKEN_RE.findall(ascii_lower):
        if tok in _STOPWORDS:
            continue
        tokens.append(tok)
        # Also emit sub-parts for compounds like `14.133/2021` or `iso/iec`
        if any(sep in tok for sep in (".", "/", "-")):
            for part in re.split(r"[./-]+", tok):
                if part and part not in _STOPWORDS and part != tok:
                    tokens.append(part)
    return tokens


class Bm25LexicalSearchAdapter(ILexicalSearchPort):
    """In-memory BM25Plus index for exact lexical matching of norms, statutes and acronyms."""

    def __init__(self) -> None:
        self._ids: list[str] = []
        self._bm25: BM25Plus | None = None

    def index_documents(self, ids: list[str], documents: list[str]) -> None:
        self._ids = list(ids)
        if not documents:
            self._bm25 = None
            return
        corpus = [tokenize_portuguese(doc) for doc in documents]
        self._bm25 = BM25Plus(corpus)

    def search_bm25(self, query: str, top_k: int = 10) -> list[LexicalHit]:
        if self._bm25 is None or not self._ids:
            return []
        q_tokens = tokenize_portuguese(query)
        if not q_tokens:
            return []
        scores = self._bm25.get_scores(q_tokens)
        ranked = sorted(
            (
                LexicalHit(uid=self._ids[idx], score=float(score))
                for idx, score in enumerate(scores)
                if float(score) > 0.0
            ),
            key=lambda h: h.score,
            reverse=True,
        )
        return ranked[:top_k]
