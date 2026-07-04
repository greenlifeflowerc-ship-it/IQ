"""SQLite storage: schema + low-level queries (BUILD_SPEC §11).

A single ``Database`` wraps one connection guarded by a lock so it is safe to use
from the bot's worker threads and the dashboard. Higher-level audit helpers live
in ``storage.audit``.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from typing import Any, Iterable

_SCHEMA = """
CREATE TABLE IF NOT EXISTS announcements (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc        TEXT    NOT NULL,
    operator_id   INTEGER,
    operator_name TEXT,
    command_raw   TEXT,
    type          TEXT,
    airline       TEXT,
    flight        TEXT,
    dest          TEXT,
    gate          TEXT,
    text_ar       TEXT,
    text_en       TEXT,
    audio_path    TEXT,
    zones         TEXT,
    status        TEXT    NOT NULL,     -- 'success' | 'failed'
    error         TEXT
);
CREATE INDEX IF NOT EXISTS idx_announcements_ts ON announcements(ts_utc);
CREATE INDEX IF NOT EXISTS idx_announcements_status ON announcements(status);
"""

# Column order used for inserts (id is auto).
COLUMNS = (
    "ts_utc", "operator_id", "operator_name", "command_raw", "type",
    "airline", "flight", "dest", "gate", "text_ar", "text_en",
    "audio_path", "zones", "status", "error",
)


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self.init_schema()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    def insert(self, values: dict[str, Any]) -> int:
        cols = ", ".join(COLUMNS)
        placeholders = ", ".join("?" for _ in COLUMNS)
        row = [values.get(c) for c in COLUMNS]
        with self._lock:
            cur = self._conn.execute(
                f"INSERT INTO announcements ({cols}) VALUES ({placeholders})", row
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def query(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        type_: str | None = None,
        operator_id: int | None = None,
    ) -> list[sqlite3.Row]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if type_:
            clauses.append("type = ?")
            params.append(type_)
        if operator_id is not None:
            clauses.append("operator_id = ?")
            params.append(operator_id)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.extend([limit, offset])
        with self._lock:
            return list(self._conn.execute(
                f"SELECT * FROM announcements {where} ORDER BY id DESC LIMIT ? OFFSET ?",
                params,
            ))

    def get(self, row_id: int) -> sqlite3.Row | None:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM announcements WHERE id = ?", (row_id,)
            )
            return cur.fetchone()

    def count(self, status: str | None = None) -> int:
        with self._lock:
            if status:
                cur = self._conn.execute(
                    "SELECT COUNT(*) FROM announcements WHERE status = ?", (status,)
                )
            else:
                cur = self._conn.execute("SELECT COUNT(*) FROM announcements")
            return int(cur.fetchone()[0])

    def iter_all(self) -> Iterable[sqlite3.Row]:
        with self._lock:
            yield from self._conn.execute(
                "SELECT * FROM announcements ORDER BY id ASC"
            )

    def delete_older_than(self, cutoff_iso: str) -> int:
        """Delete rows with ``ts_utc < cutoff_iso``. Returns rows removed."""
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM announcements WHERE ts_utc < ?", (cutoff_iso,)
            )
            self._conn.commit()
            return cur.rowcount

    def close(self) -> None:
        with self._lock:
            self._conn.close()


__all__ = ["Database", "COLUMNS"]
