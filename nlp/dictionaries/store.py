"""Runtime dictionary extensions (BUILD_SPEC §6.3 "extensible via dashboard").

Airlines and destinations are seeded in code; the dashboard can add more at
runtime. Those additions are persisted to a JSON store and merged back into the
live ``AIRLINES`` / ``DESTINATIONS`` dicts on startup (via :meth:`apply`), so the
seed stays in version control while operator additions survive restarts.
"""
from __future__ import annotations

import json
import os
import threading

from nlp.dictionaries.airlines import AIRLINES
from nlp.dictionaries.destinations import DESTINATIONS


class DictionaryStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        self._data: dict[str, dict] = {"airlines": {}, "destinations": {}}
        self.load()
        self.apply()

    # -- persistence -------------------------------------------------------
    def load(self) -> None:
        with self._lock:
            if os.path.exists(self.path):
                try:
                    with open(self.path, "r", encoding="utf-8") as fh:
                        raw = json.load(fh)
                    if isinstance(raw, dict):
                        self._data["airlines"] = raw.get("airlines", {}) or {}
                        self._data["destinations"] = raw.get("destinations", {}) or {}
                except (OSError, json.JSONDecodeError):
                    pass

    def _save(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def apply(self) -> None:
        """Merge stored additions into the live dictionaries."""
        with self._lock:
            for code, val in self._data["airlines"].items():
                AIRLINES[code.upper()] = val
            for code, val in self._data["destinations"].items():
                DESTINATIONS[code.upper()] = val

    # -- mutations ---------------------------------------------------------
    def add_airline(self, code: str, ar: str, en: str) -> None:
        if not (code and ar and en):
            raise ValueError("code, ar and en are all required")
        with self._lock:
            code = code.strip().upper()
            entry = {"ar": ar.strip(), "en": en.strip()}
            self._data["airlines"][code] = entry
            AIRLINES[code] = entry
            self._save()

    def add_destination(self, code: str, ar: str, en: str) -> None:
        if not (code and ar and en):
            raise ValueError("code, ar and en are all required")
        with self._lock:
            code = code.strip().upper()
            entry = {"ar": ar.strip(), "en": en.strip()}
            self._data["destinations"][code] = entry
            DESTINATIONS[code] = entry
            self._save()

    def remove_airline(self, code: str) -> bool:
        with self._lock:
            code = code.strip().upper()
            removed = self._data["airlines"].pop(code, None) is not None
            if removed:
                AIRLINES.pop(code, None)
                self._save()
            return removed

    def remove_destination(self, code: str) -> bool:
        with self._lock:
            code = code.strip().upper()
            removed = self._data["destinations"].pop(code, None) is not None
            if removed:
                DESTINATIONS.pop(code, None)
                self._save()
            return removed

    def added(self) -> dict[str, dict]:
        """Return the runtime-added entries (for display)."""
        with self._lock:
            return {
                "airlines": dict(self._data["airlines"]),
                "destinations": dict(self._data["destinations"]),
            }


__all__ = ["DictionaryStore"]
