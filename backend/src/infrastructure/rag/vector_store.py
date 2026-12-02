# SPDX-License-Identifier: AGPL-3.0-only
"""Persistent local ChromaDB vector store adapter."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import chromadb

from src.domain import IVectorStorePort, VectorHit


class ChromaVectorStoreAdapter(IVectorStorePort):
    """Local persistent ChromaDB collection stored in `backend/storage/chroma/`."""

    def __init__(
        self,
        persist_dir: Path,
        collection_name: str = "exam_questions",
    ) -> None:
        persist_dir.mkdir(parents=True, exist_ok=True)
        self._collection_name = collection_name
        self._client: Any = chromadb.PersistentClient(path=str(persist_dir))
        self._collection: Any = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_documents(
        self,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, str]],
    ) -> None:
        if not ids:
            return
        try:
            self._collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )
        except Exception as exc:
            if "dimension" not in str(exc).lower():
                raise
            # Embedding model dimension changed (e.g. 128d hash -> 768d nomic-embed-text)
            self.clear()
            self._collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )

    def query_similar(self, query_embedding: list[float], top_k: int = 10) -> list[VectorHit]:
        total = self.count()
        if total == 0:
            return []
        n_results = min(top_k, total)
        result: dict[str, Any] = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
        )
        ids = (result.get("ids") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[VectorHit] = []
        for uid, dist in zip(ids, distances, strict=False):
            similarity = max(0.0, 1.0 - float(dist))
            hits.append(VectorHit(uid=str(uid), score=similarity))
        return hits

    def count(self) -> int:
        return int(self._collection.count())

    def clear(self) -> None:
        with contextlib.suppress(Exception):
            self._client.delete_collection(self._collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )
