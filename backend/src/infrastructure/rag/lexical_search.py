# SPDX-License-Identifier: AGPL-3.0-only
"""BM25 lexical search adapter preserving Portuguese law numbers and acronyms."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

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
        if any(sep in tok for sep in (".", "/", "-")):
            for part in re.split(r"[./-]+", tok):
                if part and part not in _STOPWORDS and part != tok:
                    tokens.append(part)
    return tokens


class Bm25LexicalSearchAdapter(ILexicalSearchPort):
    """BM25 index with smoothed positive IDF (Lucene BM25) for exact statute/acronym matching."""

    def __init__(self, *, k1: float = 1.5, b: float = 0.75) -> None:
        self._k1 = k1
        self._b = b
        self._ids: list[str] = []
        self._doc_tfs: list[Counter[str]] = []
        self._doc_lens: list[int] = []
        self._avg_len: float = 0.0
        self._df: Counter[str] = Counter()

    def index_documents(self, ids: list[str], documents: list[str]) -> None:
        self._ids = list(ids)
        self._doc_tfs = []
        self._doc_lens = []
        self._df = Counter()
        for doc in documents:
            tokens = tokenize_portuguese(doc)
            tf = Counter(tokens)
            self._doc_tfs.append(tf)
            self._doc_lens.append(len(tokens))
            for term in tf:
                self._df[term] += 1
        self._avg_len = (sum(self._doc_lens) / len(self._doc_lens)) if self._doc_lens else 0.0

    def search_bm25(self, query: str, top_k: int = 10) -> list[LexicalHit]:
        n_docs = len(self._ids)
        if n_docs == 0:
            return []
        q_tokens = tokenize_portuguese(query)
        if not q_tokens:
            return []

        hits: list[LexicalHit] = []
        avg_len = self._avg_len or 1.0
        for idx, tf in enumerate(self._doc_tfs):
            doc_len = self._doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                df = self._df.get(term, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = freq + self._k1 * (1.0 - self._b + self._b * (doc_len / avg_len))
                score += idf * ((freq * (self._k1 + 1.0)) / denom)
            if score > 0.0:
                hits.append(LexicalHit(uid=self._ids[idx], score=score))

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]

    def clear(self) -> None:
        self._ids = []
        self._doc_tfs = []
        self._doc_lens = []
        self._avg_len = 0.0
        self._df = Counter()
