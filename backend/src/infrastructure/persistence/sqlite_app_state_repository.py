# SPDX-License-Identifier: AGPL-3.0-only
"""SQLite repositories for PublicNotices and ExamAttempts (single source of truth)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from src.infrastructure.persistence.sqlite_repositories import init_sqlite_db


class SqlitePublicNoticeRepository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def list_all(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM public_notices ORDER BY created_at DESC"
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "title": str(r["title"]),
                "raw_text": str(r["raw_text"]),
                "extracted_nodes": json.loads(str(r["extracted_nodes_json"])),
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]

    def save(self, notice: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO public_notices (id, title, raw_text, extracted_nodes_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  title = excluded.title,
                  raw_text = excluded.raw_text,
                  extracted_nodes_json = excluded.extracted_nodes_json
                """,
                (
                    notice["id"],
                    notice["title"],
                    notice["raw_text"],
                    json.dumps(notice["extracted_nodes"], ensure_ascii=False),
                    notice["created_at"],
                ),
            )
        return notice

    def delete(self, notice_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM public_notices WHERE id = ?", (notice_id,))


class SqliteExamAttemptRepository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def list_all(self, edital_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if edital_id:
                rows = conn.execute(
                    "SELECT * FROM exam_attempts WHERE edital_id = ? ORDER BY finished_at DESC",
                    (edital_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM exam_attempts ORDER BY finished_at DESC"
                ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "edital_id": r["edital_id"],
                "edital_title": r["edital_title"],
                "board": r["board"],
                "finished_at": str(r["finished_at"]),
                "duration_seconds": int(r["duration_seconds"]),
                "question_results": json.loads(str(r["question_results_json"])),
                "breakdown_by_topic": json.loads(str(r["breakdown_by_topic_json"])),
                "distractor_errors": json.loads(str(r["distractor_errors_json"])),
            }
            for r in rows
        ]

    def save(self, attempt: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_attempts (
                  id, edital_id, edital_title, board, finished_at, duration_seconds,
                  question_results_json, breakdown_by_topic_json, distractor_errors_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  finished_at = excluded.finished_at,
                  duration_seconds = excluded.duration_seconds,
                  question_results_json = excluded.question_results_json,
                  breakdown_by_topic_json = excluded.breakdown_by_topic_json,
                  distractor_errors_json = excluded.distractor_errors_json
                """,
                (
                    attempt["id"],
                    attempt.get("edital_id"),
                    attempt.get("edital_title"),
                    attempt.get("board"),
                    attempt["finished_at"],
                    int(attempt["duration_seconds"]),
                    json.dumps(attempt["question_results"], ensure_ascii=False),
                    json.dumps(attempt["breakdown_by_topic"], ensure_ascii=False),
                    json.dumps(attempt["distractor_errors"], ensure_ascii=False),
                ),
            )
        return attempt
