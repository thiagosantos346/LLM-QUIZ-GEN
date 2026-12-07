# SPDX-License-Identifier: AGPL-3.0-only
"""SQLite repository for StoredPdfDocument and ExamAnswerPair."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import cast

from src.domain import (
    DocumentKind,
    DocumentStatus,
    ExamAnswerPair,
    ExamCategorySection,
    IDocumentVaultRepository,
    StoredPdfDocument,
)
from src.infrastructure.persistence.sqlite_repositories import init_sqlite_db


class SqliteDocumentVaultRepository(IDocumentVaultRepository):
    """Persists cataloged PDF documents and their exam-to-answer-key pairs in SQLite."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=15.0)
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.row_factory = sqlite3.Row
        return conn

    def save_document(self, doc: StoredPdfDocument) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO stored_pdf_documents (
                  id, filename, storage_path, sha256, page_count, detected_kind,
                  extracted_header_summary, pair_id, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  filename = excluded.filename,
                  storage_path = excluded.storage_path,
                  sha256 = excluded.sha256,
                  page_count = excluded.page_count,
                  detected_kind = excluded.detected_kind,
                  extracted_header_summary = excluded.extracted_header_summary,
                  pair_id = excluded.pair_id,
                  status = excluded.status
                """,
                (
                    doc.id,
                    doc.filename,
                    doc.storage_path,
                    doc.sha256,
                    doc.page_count,
                    doc.detected_kind,
                    doc.extracted_header_summary,
                    doc.pair_id,
                    doc.status,
                    doc.created_at,
                ),
            )

    def find_document(self, doc_id: str) -> StoredPdfDocument | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM stored_pdf_documents WHERE id = ?", (doc_id,)
            ).fetchone()
        return self._row_to_doc(row) if row else None

    def list_documents(self) -> list[StoredPdfDocument]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM stored_pdf_documents ORDER BY created_at DESC, filename ASC"
            ).fetchall()
        return [self._row_to_doc(r) for r in rows]

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM stored_pdf_documents WHERE id = ?", (doc_id,))
        return cur.rowcount > 0

    def save_pair(self, pair: ExamAnswerPair) -> None:
        categories_json = (
            json.dumps(
                [
                    {
                        "name": c.name,
                        "start_question": c.start_question,
                        "end_question": c.end_question,
                        "question_count": c.question_count,
                    }
                    for c in pair.inspected_categories
                ],
                ensure_ascii=False,
            )
            if pair.inspected_categories is not None
            else None
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_answer_pairs (
                  id, exam_doc_id, answer_key_doc_id, confidence_score,
                  match_reason, is_confirmed, created_at,
                  categories_json, categories_inspected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  exam_doc_id = excluded.exam_doc_id,
                  answer_key_doc_id = excluded.answer_key_doc_id,
                  confidence_score = excluded.confidence_score,
                  match_reason = excluded.match_reason,
                  is_confirmed = excluded.is_confirmed,
                  categories_json = excluded.categories_json,
                  categories_inspected_at = excluded.categories_inspected_at
                """,
                (
                    pair.id,
                    pair.exam_doc_id,
                    pair.answer_key_doc_id,
                    pair.confidence_score,
                    pair.match_reason,
                    1 if pair.is_confirmed else 0,
                    pair.created_at,
                    categories_json,
                    pair.categories_inspected_at,
                ),
            )

    def find_pair(self, pair_id: str) -> ExamAnswerPair | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM exam_answer_pairs WHERE id = ?", (pair_id,)
            ).fetchone()
        return self._row_to_pair(row) if row else None

    def list_pairs(self) -> list[ExamAnswerPair]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM exam_answer_pairs ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_pair(r) for r in rows]

    def delete_pair(self, pair_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM exam_answer_pairs WHERE id = ?", (pair_id,))
        return cur.rowcount > 0

    def clear_all(self) -> int:
        with self._connect() as conn:
            doc_count = int(
                conn.execute("SELECT COUNT(*) FROM stored_pdf_documents").fetchone()[0]
            )
            conn.execute("DELETE FROM exam_answer_pairs")
            conn.execute("DELETE FROM stored_pdf_documents")
        return doc_count

    def _row_to_doc(self, row: sqlite3.Row) -> StoredPdfDocument:
        return StoredPdfDocument(
            id=str(row["id"]),
            filename=str(row["filename"]),
            storage_path=str(row["storage_path"]),
            sha256=str(row["sha256"]),
            page_count=int(row["page_count"]),
            detected_kind=cast(DocumentKind, str(row["detected_kind"])),
            extracted_header_summary=str(row["extracted_header_summary"]),
            pair_id=str(row["pair_id"]) if row["pair_id"] else None,
            status=cast(DocumentStatus, str(row["status"])),
            created_at=str(row["created_at"]),
        )

    def _row_to_pair(self, row: sqlite3.Row) -> ExamAnswerPair:
        col_names = set(row.keys())
        raw_cats = row["categories_json"] if "categories_json" in col_names else None
        inspected: tuple[ExamCategorySection, ...] | None = None
        if raw_cats:
            try:
                parsed = json.loads(str(raw_cats))
                if isinstance(parsed, list):
                    inspected = tuple(
                        ExamCategorySection(
                            name=str(item["name"]),
                            start_question=int(item["start_question"]),
                            end_question=int(item["end_question"]),
                            question_count=int(item["question_count"]),
                        )
                        for item in parsed
                        if isinstance(item, dict) and "name" in item
                    )
            except (ValueError, KeyError, TypeError):
                inspected = None
        inspected_at = (
            str(row["categories_inspected_at"])
            if "categories_inspected_at" in col_names and row["categories_inspected_at"]
            else None
        )
        return ExamAnswerPair(
            id=str(row["id"]),
            exam_doc_id=str(row["exam_doc_id"]),
            answer_key_doc_id=str(row["answer_key_doc_id"]) if row["answer_key_doc_id"] else None,
            confidence_score=float(row["confidence_score"]),
            match_reason=str(row["match_reason"]),
            is_confirmed=bool(row["is_confirmed"]),
            created_at=str(row["created_at"]),
            inspected_categories=inspected,
            categories_inspected_at=inspected_at,
        )
