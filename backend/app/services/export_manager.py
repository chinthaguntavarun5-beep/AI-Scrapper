"""
B-49: export trigger endpoints backing service. CSV/XLSX are synchronous,
fast, and always-works (no credentials). Sheets is synchronous but network-
bound and may be unconfigured -- in which case it fails loudly and
honestly (`SheetsExportUnavailable`), never silently. Both run in a daemon
thread so the triggering request can return 202 immediately.
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from src.export.sheets import SheetsExportUnavailable, export_to_sheets, is_configured
from src.export.tabular import export_csv, export_xlsx
from src.observability.logger import get_logger, log_event
from src.storage.db import get_connection

from app.errors import NotFoundError

logger = get_logger("api.export_manager")

VALID_TARGETS = {"csv", "xlsx", "sheets"}


@dataclass
class ExportJob:
    export_id: str
    targets: list[str]
    status: str = "running"  # running|completed|failed
    results: dict[str, Any] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None

    def to_dict(self) -> dict:
        return {
            "export_id": self.export_id,
            "targets": self.targets,
            "status": self.status,
            "results": self.results,
            "errors": self.errors,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
        }


class ExportManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, ExportJob] = {}

    def start(self, targets: list[str]) -> ExportJob:
        job = ExportJob(export_id=str(uuid.uuid4()), targets=targets)
        with self._lock:
            self._jobs[job.export_id] = job
        threading.Thread(target=self._run, args=(job,), daemon=True, name=f"export-{job.export_id[:8]}").start()
        return job

    def get(self, export_id: str) -> ExportJob:
        with self._lock:
            job = self._jobs.get(export_id)
        if job is None:
            raise NotFoundError(f"no export {export_id!r}", code="export_not_found")
        return job

    def _run(self, job: ExportJob) -> None:
        conn = get_connection()
        try:
            for target in job.targets:
                try:
                    if target == "csv":
                        job.results["csv"] = export_csv(conn, "var/exports/csv")
                    elif target == "xlsx":
                        job.results["xlsx"] = export_xlsx(conn, "var/exports/aig_export.xlsx")
                    elif target == "sheets":
                        if not is_configured():
                            job.errors["sheets"] = (
                                "GOOGLE_SERVICE_ACCOUNT_JSON / GOOGLE_SHEET_ID not supplied; "
                                "the Sheets export path is unverified in this build (see TOKENS.md / README)."
                            )
                            continue
                        job.results["sheets"] = export_to_sheets(conn)
                except SheetsExportUnavailable as exc:
                    job.errors[target] = str(exc)
                except Exception as exc:  # noqa: BLE001 -- one target's failure must not abort the others
                    job.errors[target] = str(exc)
                    log_event(logger, 40, "export_target_failed", target=target, error=str(exc))
            job.status = "failed" if job.errors and not job.results else (
                "completed" if not job.errors else "completed_with_errors"
            )
        finally:
            conn.close()
            job.ended_at = time.time()


EXPORT_MANAGER = ExportManager()
