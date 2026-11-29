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
