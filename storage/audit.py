"""Audit log (BUILD_SPEC §11): write/read announcement records, CSV export,
retention. Every broadcast attempt — success or failure — writes exactly one row.
"""
from __future__ import annotations

import csv
import datetime as _dt
import io
from dataclasses import dataclass, field

from storage.db import COLUMNS, Database

SUCCESS = "success"
FAILED = "failed"


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


@dataclass
class AuditRecord:
    status: str                       # 'success' | 'failed'
    operator_id: int | None = None
    operator_name: str | None = None
    command_raw: str | None = None
    type: str | None = None
    airline: str | None = None
    flight: str | None = None
    dest: str | None = None
    gate: str | None = None
    text_ar: str | None = None
    text_en: str | None = None
    audio_path: str | None = None
    zones: str | None = None          # comma-joined zone names
    error: str | None = None
    ts_utc: str = field(default_factory=_utc_now_iso)

    def as_row(self) -> dict:
        return {
            "ts_utc": self.ts_utc,
            "operator_id": self.operator_id,
            "operator_name": self.operator_name,
            "command_raw": self.command_raw,
            "type": self.type,
            "airline": self.airline,
            "flight": self.flight,
            "dest": self.dest,
            "gate": self.gate,
            "text_ar": self.text_ar,
            "text_en": self.text_en,
            "audio_path": self.audio_path,
            "zones": self.zones,
            "status": self.status,
            "error": self.error,
        }


class AuditLog:
    def __init__(self, db: Database):
        self.db = db

    def write(self, record: AuditRecord) -> int:
        return self.db.insert(record.as_row())

    # Convenience builders -------------------------------------------------
    def record_success(self, **kw) -> int:
        return self.write(AuditRecord(status=SUCCESS, **kw))

    def record_failure(self, error: str, **kw) -> int:
        return self.write(AuditRecord(status=FAILED, error=error, **kw))

    # Reads ----------------------------------------------------------------
    def recent(self, limit: int = 50, **filters):
        return self.db.query(limit=limit, **filters)

    def counts(self) -> dict[str, int]:
        return {
            "total": self.db.count(),
            "success": self.db.count(SUCCESS),
            "failed": self.db.count(FAILED),
        }

    # CSV export -----------------------------------------------------------
    def export_csv(self, path: str | None = None) -> str:
        """Write all rows to ``path`` as UTF-8 CSV (BOM for Excel + Arabic).
        If ``path`` is None, returns the CSV as a string instead of writing."""
        header = ("id",) + COLUMNS
        if path is None:
            buf = io.StringIO()
            self._write_csv(buf, header)
            return buf.getvalue()
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            self._write_csv(fh, header)
        return path

    def _write_csv(self, fh, header) -> None:
        writer = csv.writer(fh)
        writer.writerow(header)
        for row in self.db.iter_all():
            writer.writerow([row[c] for c in header])

    # Retention ------------------------------------------------------------
    def purge(self, retention_days: int) -> int:
        """Delete rows older than ``retention_days``. Returns rows removed.
        A non-positive value disables purging (returns 0)."""
        if retention_days <= 0:
            return 0
        cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=retention_days)
        return self.db.delete_older_than(cutoff.isoformat(timespec="seconds"))


__all__ = ["AuditLog", "AuditRecord", "SUCCESS", "FAILED"]
