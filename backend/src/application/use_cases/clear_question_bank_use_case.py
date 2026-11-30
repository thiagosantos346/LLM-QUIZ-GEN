# SPDX-License-Identifier: AGPL-3.0-only
"""Atomic use case for clearing the question bank, RAG indices, and cropped image assets."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from src.domain import ILexicalSearchPort, IQuestionRepository, IVectorStorePort

_ASSET_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})


@dataclass(frozen=True)
class ClearQuestionBankResult:
    deleted_questions: int
    cleared_assets: int
    rag_reset: bool


class ClearQuestionBankUseCase:
    """Atomically clears extracted questions, RAG indices, and cropped assets."""

    def __init__(
        self,
        *,
        questions: IQuestionRepository,
        vector_store: IVectorStorePort,
        lexical_search: ILexicalSearchPort,
        assets_dir: Path,
        on_cleared: Callable[[], object] | None = None,
    ) -> None:
        self._questions = questions
        self._vector_store = vector_store
        self._lexical_search = lexical_search
        self._assets_dir = assets_dir
        self._on_cleared = on_cleared

    def execute(self) -> ClearQuestionBankResult:
        deleted_questions = self._questions.clear_all()
        self._vector_store.clear()
        self._lexical_search.clear()
        if self._on_cleared is not None:
            self._on_cleared()

        cleared_assets = 0
        if self._assets_dir.exists() and self._assets_dir.is_dir():
            for entry in self._assets_dir.iterdir():
                if (
                    entry.is_file()
                    and entry.name != ".gitkeep"
                    and entry.suffix.lower() in _ASSET_EXTENSIONS
                ):
                    entry.unlink()
                    cleared_assets += 1

        return ClearQuestionBankResult(
            deleted_questions=deleted_questions,
            cleared_assets=cleared_assets,
            rag_reset=True,
        )
