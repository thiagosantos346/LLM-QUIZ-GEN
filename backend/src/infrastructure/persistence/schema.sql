-- SPDX-License-Identifier: AGPL-3.0-only
-- Idempotent SQLite schema for Exam Engine Backend

CREATE TABLE IF NOT EXISTS extracted_questions (
  uid TEXT PRIMARY KEY,
  exam_uid TEXT NOT NULL,
  original_number INTEGER NOT NULL,
  board TEXT NOT NULL,
  year INTEGER,
  organ TEXT,
  role TEXT,
  associated_text TEXT,
  statement TEXT NOT NULL,
  alternatives_json TEXT NOT NULL,
  answer TEXT,
  status TEXT NOT NULL,
  assets_json TEXT NOT NULL,
  visual_description TEXT,
  content_hash TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_questions_exam_uid ON extracted_questions (exam_uid);
CREATE INDEX IF NOT EXISTS idx_questions_board ON extracted_questions (board);
CREATE INDEX IF NOT EXISTS idx_questions_status ON extracted_questions (status);

CREATE TABLE IF NOT EXISTS llm_profiles (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  base_url TEXT NOT NULL,
  api_key TEXT NOT NULL,
  model_id TEXT NOT NULL,
  role TEXT NOT NULL,
  is_active INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS extraction_jobs (
  uid TEXT PRIMARY KEY,
  source_type TEXT NOT NULL,
  source_name TEXT NOT NULL,
  status TEXT NOT NULL,
  question_count INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_sources (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  source_type TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS generated_drafts (
  id TEXT PRIMARY KEY,
  board TEXT NOT NULL,
  bloom_level TEXT NOT NULL,
  topic TEXT NOT NULL,
  stem TEXT NOT NULL,
  alternatives_json TEXT NOT NULL,
  correct_option TEXT NOT NULL,
  evidence_quote TEXT NOT NULL,
  diagnostics_json TEXT NOT NULL,
  source_chunks_json TEXT NOT NULL,
  audit_report_json TEXT,
  promoted_question_uid TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS public_notices (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  raw_text TEXT NOT NULL,
  extracted_nodes_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_attempts (
  id TEXT PRIMARY KEY,
  edital_id TEXT,
  edital_title TEXT,
  board TEXT,
  finished_at TEXT NOT NULL,
  duration_seconds INTEGER NOT NULL,
  question_results_json TEXT NOT NULL,
  breakdown_by_topic_json TEXT NOT NULL,
  distractor_errors_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS llm_role_bindings (
  role TEXT PRIMARY KEY,
  profile_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stored_pdf_documents (
  id TEXT PRIMARY KEY,
  filename TEXT NOT NULL,
  storage_path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  page_count INTEGER NOT NULL,
  detected_kind TEXT NOT NULL,
  extracted_header_summary TEXT NOT NULL,
  pair_id TEXT,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_stored_docs_kind ON stored_pdf_documents (detected_kind);
CREATE INDEX IF NOT EXISTS idx_stored_docs_pair ON stored_pdf_documents (pair_id);

CREATE TABLE IF NOT EXISTS exam_answer_pairs (
  id TEXT PRIMARY KEY,
  exam_doc_id TEXT NOT NULL,
  answer_key_doc_id TEXT,
  confidence_score REAL NOT NULL,
  match_reason TEXT NOT NULL,
  is_confirmed INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  categories_json TEXT,
  categories_inspected_at TEXT
);

CREATE TABLE IF NOT EXISTS notice_question_classifications (
  notice_id TEXT NOT NULL,
  question_uid TEXT NOT NULL,
  topic_id TEXT,
  model_name TEXT NOT NULL DEFAULT '',
  classified_at TEXT NOT NULL,
  PRIMARY KEY (notice_id, question_uid)
);

CREATE INDEX IF NOT EXISTS idx_notice_cls_notice ON notice_question_classifications (notice_id);
