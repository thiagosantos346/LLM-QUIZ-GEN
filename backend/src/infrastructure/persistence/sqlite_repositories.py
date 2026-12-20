# SPDX-License-Identifier: AGPL-3.0-only
"""SQLite implementations of domain repositories."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import unicodedata
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from src.domain import (
    AlternativeMap,
    AnswerKeyEntry,
    AssetReference,
    BoardMetadata,
    ExtractedQuestion,
    ILlmProfileRepository,
    IQuestionRepository,
    IRoleRoutingRepository,
    LatexText,
    LlmProfile,
    LlmRole,
    PipelineRole,
    ProviderKind,
    QuestionStatus,
)
from src.infrastructure.security.secret_box import SecretBox

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def compute_question_content_hash(statement: str, alternatives: dict[str, str]) -> str:
    """Deterministic 24-hex SHA-256 fingerprint for cross-exam deduplication."""
    def _norm(text: str) -> str:
        nfd = unicodedata.normalize("NFD", text or "")
        ascii_only = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
        return _NON_ALNUM_RE.sub(" ", ascii_only.lower()).strip()

    norm_stmt = _norm(statement)
    if len(norm_stmt) >= 45:
        key = norm_stmt[:220]
    else:
        alt_sig = "|".join(_norm(v)[:60] for _, v in sorted(alternatives.items())[:2])
        key = f"{norm_stmt}::{alt_sig}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def _quality_score(
    *,
    board: str,
    status: str,
    answer: str | None,
    associated_text: str | None,
    alt_count: int,
    asset_count: int,
) -> int:
    score = 0
    if board and board.strip().lower() not in ("", "desconhecida"):
        score += 4
    if answer and answer.strip():
        score += 3
    if status in ("valida", "alterada"):
        score += 2
    if associated_text and associated_text.strip():
        score += 2
    if alt_count >= 4:
        score += 2
    if asset_count > 0:
        score += 1
    return score


@contextmanager
def open_sqlite_session(
    db_path: Path,
    *,
    row_factory: bool = True,
) -> Iterator[sqlite3.Connection]:
    """Opens a SQLite connection with busy_timeout, transaction scope, and guaranteed close()."""
    conn = sqlite3.connect(db_path, timeout=15.0)
    try:
        conn.execute("PRAGMA busy_timeout=15000;")
        if row_factory:
            conn.row_factory = sqlite3.Row
        with conn:
            yield conn
    finally:
        conn.close()


def init_sqlite_db(db_path: Path) -> None:
    """Applies idempotent SQLite schema migrations and enables WAL for concurrent writes."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    with open_sqlite_session(db_path, row_factory=False) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(sql)
        cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(extracted_questions)").fetchall()
        }
        migrations = (
            ("edital_topic_id", "ALTER TABLE extracted_questions ADD COLUMN edital_topic_id TEXT"),
            ("discipline", "ALTER TABLE extracted_questions ADD COLUMN discipline TEXT"),
            ("adherence_score", "ALTER TABLE extracted_questions ADD COLUMN adherence_score REAL"),
            (
                "review_status",
                "ALTER TABLE extracted_questions ADD COLUMN review_status TEXT DEFAULT 'APPROVED'",
            ),
            ("content_hash", "ALTER TABLE extracted_questions ADD COLUMN content_hash TEXT"),
        )
        for col_name, ddl in migrations:
            if col_name not in cols:
                conn.execute(ddl)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_questions_content_hash "
            "ON extracted_questions (content_hash)"
        )

        pair_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(exam_answer_pairs)").fetchall()
        }
        pair_migrations = (
            ("categories_json", "ALTER TABLE exam_answer_pairs ADD COLUMN categories_json TEXT"),
            (
                "categories_inspected_at",
                "ALTER TABLE exam_answer_pairs ADD COLUMN categories_inspected_at TEXT",
            ),
        )
        for col_name, ddl in pair_migrations:
            if col_name not in pair_cols:
                conn.execute(ddl)


class SqliteQuestionRepository(IQuestionRepository):
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return open_sqlite_session(self._db_path)

    def save_many(self, questions: list[ExtractedQuestion]) -> None:
        if not questions:
            return

        # 1. Deduplicate inside the incoming batch, keeping the highest-quality copy per hash
        batch_best: dict[str, tuple[ExtractedQuestion, int]] = {}
        batch_order: list[str] = []
        for q in questions:
            alts_dict = q.alternatives.to_dict()
            chash = compute_question_content_hash(q.statement.raw, alts_dict)
            q_score = _quality_score(
                board=q.metadata.board,
                status=q.status,
                answer=q.answer,
                associated_text=q.associated_text,
                alt_count=len(alts_dict),
                asset_count=len(q.assets),
            )
            prev = batch_best.get(chash)
            if prev is None:
                batch_best[chash] = (q, q_score)
                batch_order.append(chash)
            elif q_score > prev[1]:
                batch_best[chash] = (q, q_score)

        # 2. Check existing hashes in SQLite in a single indexed query (O(log N) per hash)
        with self._connect() as conn:
            existing_by_hash: dict[str, tuple[str, int]] = {}
            chunk_size = 400
            for i in range(0, len(batch_order), chunk_size):
                chunk_hashes = batch_order[i : i + chunk_size]
                placeholders = ",".join("?" for _ in chunk_hashes)
                rows = conn.execute(
                    f"""
                    SELECT uid, content_hash, board, status, answer, associated_text,
                           alternatives_json, assets_json
                    FROM extracted_questions
                    WHERE content_hash IN ({placeholders})
                    """,
                    chunk_hashes,
                ).fetchall()
                for r in rows:
                    h = str(r["content_hash"])
                    alts_len = len(json.loads(str(r["alternatives_json"] or "{}")))
                    assets_len = len(json.loads(str(r["assets_json"] or "[]")))
                    ex_score = _quality_score(
                        board=str(r["board"] or ""),
                        status=str(r["status"] or ""),
                        answer=r["answer"],
                        associated_text=r["associated_text"],
                        alt_count=alts_len,
                        asset_count=assets_len,
                    )
                    existing_by_hash[h] = (str(r["uid"]), ex_score)

            to_upsert: list[tuple[object, ...]] = []
            for chash in batch_order:
                q, q_score = batch_best[chash]
                target_uid = q.uid
                existing = existing_by_hash.get(chash)
                if existing is not None:
                    ex_uid, ex_score = existing
                    if ex_uid != q.uid:
                        if q_score <= ex_score:
                            # Duplicate with equal or lower quality -> skip completely
                            continue
                        # Higher-quality duplicate -> enrich existing row in place
                        target_uid = ex_uid

                to_upsert.append(
                    (
                        target_uid,
                        q.exam_uid,
                        q.original_number,
                        q.metadata.board,
                        q.metadata.year,
                        q.metadata.organ,
                        q.metadata.role,
                        q.associated_text,
                        q.statement.raw,
                        json.dumps(q.alternatives.to_dict(), ensure_ascii=False),
                        q.answer,
                        q.status,
                        json.dumps(
                            [
                                {"filename": a.filename, "url": a.url, "alt_text": a.alt_text}
                                for a in q.assets
                            ],
                            ensure_ascii=False,
                        ),
                        q.visual_description,
                        q.edital_topic_id,
                        q.discipline,
                        q.adherence_score,
                        q.review_status,
                        chash,
                    )
                )

            if not to_upsert:
                return

            conn.executemany(
                """
                INSERT INTO extracted_questions (
                  uid, exam_uid, original_number, board, year, organ, role,
                  associated_text, statement, alternatives_json, answer, status,
                  assets_json, visual_description,
                  edital_topic_id, discipline, adherence_score, review_status, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                  board = excluded.board,
                  year = excluded.year,
                  organ = excluded.organ,
                  role = excluded.role,
                  associated_text = excluded.associated_text,
                  statement = excluded.statement,
                  alternatives_json = excluded.alternatives_json,
                  answer = excluded.answer,
                  status = excluded.status,
                  assets_json = excluded.assets_json,
                  visual_description = excluded.visual_description,
                  edital_topic_id = excluded.edital_topic_id,
                  discipline = excluded.discipline,
                  adherence_score = excluded.adherence_score,
                  review_status = excluded.review_status,
                  content_hash = excluded.content_hash
                """,
                to_upsert,
            )

    def list_all(
        self,
        *,
        board: str | None = None,
        status: str | None = None,
        exam_uid: str | None = None,
    ) -> list[ExtractedQuestion]:
        clauses: list[str] = []
        params: list[str] = []
        if board:
            clauses.append("LOWER(board) = LOWER(?)")
            params.append(board)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if exam_uid:
            clauses.append("exam_uid = ?")
            params.append(exam_uid)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM extracted_questions {where} "
                "ORDER BY created_at DESC, original_number ASC",
                params,
            ).fetchall()
        questions: list[ExtractedQuestion] = []
        for r in rows:
            try:
                questions.append(self._row_to_entity(r))
            except Exception as exc:
                logger.warning("Skipping malformed question row %s: %s", r["uid"], exc)
        return questions

    def find_by_uid(self, uid: str) -> ExtractedQuestion | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM extracted_questions WHERE uid = ?", (uid,)
            ).fetchone()
        if not row:
            return None
        try:
            return self._row_to_entity(row)
        except Exception as exc:
            logger.warning("Skipping malformed question row %s: %s", uid, exc)
            return None

    def update_answer_key(self, uid: str, entry: AnswerKeyEntry) -> ExtractedQuestion | None:
        existing = self.find_by_uid(uid)
        if existing is None:
            return None
        updated = existing.with_answer_key(entry)
        self.save_many([updated])
        return updated

    def _row_to_entity(self, row: sqlite3.Row) -> ExtractedQuestion:
        raw_alts = json.loads(str(row["alternatives_json"]))
        raw_assets = json.loads(str(row["assets_json"]))
        assets = tuple(
            AssetReference(
                filename=str(a["filename"]),
                url=str(a["url"]),
                alt_text=a.get("alt_text"),
            )
            for a in raw_assets
        )
        status_val: QuestionStatus = row["status"]
        alts = AlternativeMap.from_mapping(raw_alts, allow_incomplete=True)
        warning = "alternativas_incompletas" if len(alts.items) < 2 else None
        row_keys = set(row.keys())
        review_raw = (
            str(row["review_status"])
            if "review_status" in row_keys and row["review_status"]
            else "APPROVED"
        )
        review_status = (
            review_raw
            if review_raw in ("PENDING_REVIEW", "APPROVED", "DISCARDED")
            else "APPROVED"
        )
        return ExtractedQuestion(
            uid=str(row["uid"]),
            exam_uid=str(row["exam_uid"]),
            original_number=int(row["original_number"]),
            metadata=BoardMetadata(
                board=str(row["board"]),
                year=int(row["year"]) if row["year"] is not None else None,
                organ=str(row["organ"]) if row["organ"] is not None else None,
                role=str(row["role"]) if row["role"] is not None else None,
            ),
            associated_text=str(row["associated_text"]) if row["associated_text"] else None,
            statement=LatexText(str(row["statement"])),
            alternatives=alts,
            answer=str(row["answer"]) if row["answer"] is not None else None,
            status=status_val,
            assets=assets,
            visual_description=(
                str(row["visual_description"]) if row["visual_description"] else None
            ),
            extraction_warning=warning,
            edital_topic_id=(
                str(row["edital_topic_id"])
                if "edital_topic_id" in row_keys and row["edital_topic_id"]
                else None
            ),
            discipline=(
                str(row["discipline"])
                if "discipline" in row_keys and row["discipline"]
                else None
            ),
            adherence_score=(
                float(row["adherence_score"])
                if "adherence_score" in row_keys and row["adherence_score"] is not None
                else None
            ),
            review_status=review_status,  # type: ignore[arg-type]
        )

    def clear_all(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM extracted_questions").fetchone()
            deleted = int(row["cnt"]) if row is not None else 0
            conn.execute("DELETE FROM extracted_questions")
            drafts_tbl = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='generated_drafts'"
            ).fetchone()
            if drafts_tbl is not None:
                conn.execute("DELETE FROM generated_drafts")
            conn.commit()
        return deleted


_DEFAULT_PROFILES = (
    LlmProfile(
        id="prof-openrouter",
        name="OpenRouter (free)",
        kind="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key="",
        model_id="meta-llama/llama-3.2-11b-vision-instruct:free",
        role="vision_enricher",
        is_active=True,
    ),
    LlmProfile(
        id="prof-groq",
        name="Groq",
        kind="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="",
        model_id="llama-3.2-11b-vision-preview",
        role="vision_enricher",
        is_active=False,
    ),
    LlmProfile(
        id="prof-ollama",
        name="Ollama local (Gemma 4 E2B PT-BR)",
        kind="ollama",
        base_url="http://127.0.0.1:11434/v1",
        api_key="",
        model_id="gemma4:e2b",
        role="parser_helper",
        is_active=False,
    ),
)


def _default_profiles() -> tuple[LlmProfile, ...]:
    ollama_env = os.getenv("OLLAMA_BASE_URL", "").strip()
    ollama_base = (ollama_env or "http://127.0.0.1:11434").rstrip("/")
    ollama_v1 = ollama_base if ollama_base.endswith("/v1") else f"{ollama_base}/v1"
    ollama_model = os.getenv("OLLAMA_DEFAULT_MODEL", "gemma4:e2b").strip() or "gemma4:e2b"
    prefer_ollama = bool(ollama_env)
    return (
        LlmProfile(
            id="prof-openrouter",
            name="OpenRouter (Padrão)",
            kind="openrouter",
            base_url="https://openrouter.ai/api/v1",
            api_key="",
            model_id="openai/gpt-4o-mini",
            role="vision_enricher",
            is_active=not prefer_ollama,
        ),
        LlmProfile(
            id="prof-groq",
            name="Groq (Llama Vision)",
            kind="groq",
            base_url="https://api.groq.com/openai/v1",
            api_key="",
            model_id="llama-3.2-11b-vision-preview",
            role="vision_enricher",
            is_active=False,
        ),
        LlmProfile(
            id="prof-ollama",
            name=f"Ollama local ({ollama_model})",
            kind="ollama",
            base_url=ollama_v1,
            api_key="",
            model_id=ollama_model,
            role="parser_helper",
            is_active=prefer_ollama,
        ),
    )


class SqliteProviderRepository(ILlmProfileRepository):
    def __init__(self, db_path: Path, seed_defaults: bool = True) -> None:
        self._db_path = db_path
        self._secrets = SecretBox(db_path.parent / ".secret.key")
        init_sqlite_db(db_path)
        if seed_defaults and not self.list_all():
            for profile in _default_profiles():
                self.save(profile)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return open_sqlite_session(self._db_path)

    def list_all(self) -> list[LlmProfile]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM llm_profiles ORDER BY name ASC").fetchall()
        return [self._row_to_entity(r) for r in rows]

    def save(self, profile: LlmProfile) -> None:
        with self._connect() as conn:
            if profile.is_active:
                conn.execute("UPDATE llm_profiles SET is_active = 0")
            conn.execute(
                """
                INSERT INTO llm_profiles (
                  id, name, kind, base_url, api_key, model_id, role, is_active
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  name = excluded.name,
                  kind = excluded.kind,
                  base_url = excluded.base_url,
                  api_key = excluded.api_key,
                  model_id = excluded.model_id,
                  role = excluded.role,
                  is_active = excluded.is_active
                """,
                (
                    profile.id,
                    profile.name,
                    profile.kind,
                    profile.base_url.rstrip("/"),
                    self._secrets.encrypt(profile.api_key),
                    profile.model_id,
                    profile.role,
                    1 if profile.is_active else 0,
                ),
            )

    def delete(self, profile_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM llm_profiles WHERE id = ?", (profile_id,))

    def get_active(self) -> LlmProfile | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM llm_profiles WHERE is_active = 1 LIMIT 1").fetchone()
        return self._row_to_entity(row) if row else None

    def set_active(self, profile_id: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE llm_profiles SET is_active = 0")
            conn.execute("UPDATE llm_profiles SET is_active = 1 WHERE id = ?", (profile_id,))

    def _row_to_entity(self, row: sqlite3.Row) -> LlmProfile:
        kind: ProviderKind = row["kind"]
        role: LlmRole = row["role"]
        return LlmProfile(
            id=str(row["id"]),
            name=str(row["name"]),
            kind=kind,
            base_url=str(row["base_url"]),
            api_key=self._secrets.decrypt(str(row["api_key"])),
            model_id=str(row["model_id"]),
            role=role,
            is_active=bool(row["is_active"]),
        )


class SqliteRoleRoutingRepository(IRoleRoutingRepository):
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        init_sqlite_db(db_path)

    def _connect(self) -> AbstractContextManager[sqlite3.Connection]:
        return open_sqlite_session(self._db_path)

    def get_role_bindings(self) -> dict[PipelineRole, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT role, profile_id FROM llm_role_bindings").fetchall()
        bindings: dict[PipelineRole, str] = {}
        for r in rows:
            try:
                bindings[PipelineRole(str(r["role"]))] = str(r["profile_id"])
            except ValueError:
                continue
        return bindings

    def set_role_binding(self, role: PipelineRole, profile_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO llm_role_bindings (role, profile_id)
                VALUES (?, ?)
                ON CONFLICT(role) DO UPDATE SET profile_id = excluded.profile_id
                """,
                (role.value, profile_id),
            )
