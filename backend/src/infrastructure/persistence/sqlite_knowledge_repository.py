# SPDX-License-Identifier: AGPL-3.0-only
"""SQLite repository for KnowledgeSources and GeneratedQuestionDrafts."""

from __future__ import annotations

import json
import sqlite3
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from src.domain import (
    AlternativeMap,
    AuditFinding,
    AuditReport,
    DistractorDiagnostic,
    GeneratedQuestionDraft,
    IKnowledgeSourceRepository,
    KnowledgeSource,
    LatexText,
)
from src.infrastructure.persistence.sqlite_repositories import (
    init_sqlite_db,
    open_sqlite_session,
)


class SqliteKnowledgeRepository(IKnowledgeSourceRepository):
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return open_sqlite_session(self._db_path)

    def save_source(self, source: KnowledgeSource) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_sources (id, title, content, source_type, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  title = excluded.title,
                  content = excluded.content,
                  source_type = excluded.source_type
                """,
                (source.id, source.title, source.content, source.source_type, source.created_at),
            )

    def list_sources(self) -> list[KnowledgeSource]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge_sources ORDER BY created_at DESC"
            ).fetchall()
        return [
            KnowledgeSource(
                id=str(r["id"]),
                title=str(r["title"]),
                content=str(r["content"]),
                source_type=r["source_type"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def find_source(self, source_id: str) -> KnowledgeSource | None:
        with self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM knowledge_sources WHERE id = ?", (source_id,)
            ).fetchone()
        if r is None:
            return None
        return KnowledgeSource(
            id=str(r["id"]),
            title=str(r["title"]),
            content=str(r["content"]),
            source_type=r["source_type"],
            created_at=str(r["created_at"]),
        )

    def save_draft(self, draft: GeneratedQuestionDraft) -> None:
        audit_json: str | None = None
        if draft.audit_report is not None:
            rep = draft.audit_report
            audit_json = json.dumps(
                {
                    "approved": rep.approved,
                    "evidence_valid": rep.evidence_valid,
                    "length_ratio": rep.length_ratio,
                    "length_bias_detected": rep.length_bias_detected,
                    "blind_solver_passed": rep.blind_solver_passed,
                    "blind_solver_notes": rep.blind_solver_notes,
                    "findings": [
                        {
                            "validator": f.validator,
                            "severity": f.severity,
                            "message": f.message,
                            "letter": f.letter,
                        }
                        for f in rep.findings
                    ],
                },
                ensure_ascii=False,
            )

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO generated_drafts (
                  id, board, bloom_level, topic, stem, alternatives_json, correct_option,
                  evidence_quote, diagnostics_json, source_chunks_json, audit_report_json,
                  promoted_question_uid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  alternatives_json = excluded.alternatives_json,
                  audit_report_json = excluded.audit_report_json,
                  promoted_question_uid = excluded.promoted_question_uid
                """,
                (
                    draft.id,
                    draft.board,
                    draft.bloom_level,
                    draft.topic,
                    draft.stem.raw,
                    json.dumps(draft.alternatives.to_dict(), ensure_ascii=False),
                    draft.correct_option,
                    draft.evidence_quote,
                    json.dumps(
                        [
                            {
                                "letter": d.letter,
                                "trap_type": d.trap_type,
                                "explanation": d.explanation,
                            }
                            for d in draft.distractor_diagnostics
                        ],
                        ensure_ascii=False,
                    ),
                    json.dumps(list(draft.source_chunks), ensure_ascii=False),
                    audit_json,
                    draft.promoted_question_uid,
                ),
            )

    def find_draft(self, draft_id: str) -> GeneratedQuestionDraft | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM generated_drafts WHERE id = ?", (draft_id,)
            ).fetchone()
        return self._row_to_draft(row) if row else None

    def list_drafts(self) -> list[GeneratedQuestionDraft]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM generated_drafts ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_draft(r) for r in rows]

    def _row_to_draft(self, row: sqlite3.Row) -> GeneratedQuestionDraft:
        alts = AlternativeMap.from_mapping(json.loads(str(row["alternatives_json"])))
        raw_diags: list[dict[str, Any]] = json.loads(str(row["diagnostics_json"]))
        diags = tuple(
            DistractorDiagnostic(
                letter=str(d["letter"]),
                trap_type=str(d["trap_type"]),
                explanation=str(d["explanation"]),
            )
            for d in raw_diags
        )
        chunks = tuple(str(c) for c in json.loads(str(row["source_chunks_json"])))
        report: AuditReport | None = None
        if row["audit_report_json"]:
            raw_rep: dict[str, Any] = json.loads(str(row["audit_report_json"]))
            findings = tuple(
                AuditFinding(
                    validator=str(f["validator"]),
                    severity=f["severity"],
                    message=str(f["message"]),
                    letter=f.get("letter"),
                )
                for f in raw_rep.get("findings", [])
            )
            report = AuditReport(
                approved=bool(raw_rep["approved"]),
                evidence_valid=bool(raw_rep["evidence_valid"]),
                length_ratio=float(raw_rep["length_ratio"]),
                length_bias_detected=bool(raw_rep["length_bias_detected"]),
                blind_solver_passed=bool(raw_rep["blind_solver_passed"]),
                blind_solver_notes=str(raw_rep["blind_solver_notes"]),
                findings=findings,
            )
        return GeneratedQuestionDraft(
            id=str(row["id"]),
            board=str(row["board"]),
            bloom_level=str(row["bloom_level"]),
            topic=str(row["topic"]),
            stem=LatexText(str(row["stem"])),
            alternatives=alts,
            correct_option=str(row["correct_option"]),
            evidence_quote=str(row["evidence_quote"]),
            distractor_diagnostics=diags,
            source_chunks=chunks,
            audit_report=report,
            promoted_question_uid=(
                str(row["promoted_question_uid"]) if row["promoted_question_uid"] else None
            ),
        )
