# SPDX-License-Identifier: AGPL-3.0-only
"""Thread-safe manager for background batch ingestion jobs and orphan answer keys."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from typing import Literal

from src.application.use_cases.batch_ingestion_use_case import (
    BatchExamIngestionUseCase,
    BatchIngestionReport,
)
from src.domain import AnswerKeyEntry

JobStatus = Literal["running", "completed", "failed"]


@dataclass(frozen=True)
class BatchJobState:
    job_id: str
    status: JobStatus
    total_files: int
    processed_files: int
    current_file: str
    current_step: str
    progress_percent: int
    report: BatchIngestionReport | None = None
    error: str | None = None


@dataclass(frozen=True)
class OrphanAnswerKeyRecord:
    file_id: str
    filename: str
    entries: dict[int, AnswerKeyEntry]


class BatchJobManager:
    """Tracks async batch PDF jobs and stores orphan answer keys for manual pairing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, BatchJobState] = {}
        self._orphan_keys: dict[str, OrphanAnswerKeyRecord] = {}

    def create_job(self, total_files: int) -> BatchJobState:
        job_id = f"job-{uuid.uuid4().hex[:10]}"
        state = BatchJobState(
            job_id=job_id,
            status="running",
            total_files=total_files,
            processed_files=0,
            current_file="",
            current_step="Na fila",
            progress_percent=0,
        )
        with self._lock:
            self._jobs[job_id] = state
        return state

    def update_progress(
        self, job_id: str, processed: int, total: int, current_file: str, step: str
    ) -> None:
        pct = int(round((processed / total) * 100)) if total > 0 else 100
        pct = max(0, min(100, pct))
        with self._lock:
            existing = self._jobs.get(job_id)
            if existing is not None:
                self._jobs[job_id] = replace(
                    existing,
                    processed_files=min(processed, total),
                    total_files=total,
                    current_file=current_file,
                    current_step=step,
                    progress_percent=pct,
                )

    def complete_job(self, job_id: str, report: BatchIngestionReport) -> None:
        with self._lock:
            existing = self._jobs.get(job_id)
            if existing is not None:
                self._jobs[job_id] = replace(
                    existing,
                    status="completed",
                    processed_files=existing.total_files,
                    current_file="",
                    current_step="Concluído",
                    progress_percent=100,
                    report=report,
                )

    def fail_job(self, job_id: str, reason: str) -> None:
        with self._lock:
            existing = self._jobs.get(job_id)
            if existing is not None:
                self._jobs[job_id] = replace(
                    existing,
                    status="failed",
                    current_step="Falha",
                    error=reason,
                )

    def get_job(self, job_id: str) -> BatchJobState | None:
        with self._lock:
            return self._jobs.get(job_id)

    def register_orphan_key(
        self, file_id: str, filename: str, entries: dict[int, AnswerKeyEntry]
    ) -> None:
        with self._lock:
            self._orphan_keys[file_id] = OrphanAnswerKeyRecord(
                file_id=file_id,
                filename=filename,
                entries=entries,
            )

    def get_orphan_key(self, file_id: str) -> OrphanAnswerKeyRecord | None:
        with self._lock:
            return self._orphan_keys.get(file_id)

    def clear(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._orphan_keys.clear()

    def remove_orphan_key(self, file_id: str) -> None:
        with self._lock:
            self._orphan_keys.pop(file_id, None)

    def list_orphan_keys(self) -> list[OrphanAnswerKeyRecord]:
        with self._lock:
            return list(self._orphan_keys.values())

    def run_job(
        self,
        job_id: str,
        use_case: BatchExamIngestionUseCase,
        files: list[tuple[str, bytes]],
        *,
        enrich_images_with_llm: bool = False,
    ) -> None:
        try:
            report = use_case.execute(
                files,
                enrich_images_with_llm=enrich_images_with_llm,
                on_progress=lambda proc, tot, fname, step: self.update_progress(
                    job_id, proc, tot, fname, step
                ),
            )
            self.complete_job(job_id, report)
        except Exception as exc:
            self.fail_job(job_id, str(exc))
