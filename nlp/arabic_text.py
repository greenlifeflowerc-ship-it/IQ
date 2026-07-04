"""Arabic text utilities: tashkeel handling, normalization, name resolution,
and the admin override store (BUILD_SPEC §6.2).

The system guarantees deterministic pronunciation by relying on curated,
pre-diacritized dictionaries and templates. This module provides:

* ``strip_tashkeel`` / ``normalize`` — text cleanup for robust lookups.
* ``OverrideStore`` — a JSON-backed store of *locked* diacritized forms an
  admin can add for any tricky word/name, guaranteeing 100% correct output.
* ``resolve_name`` — resolve an operator-typed name to its diacritized form
  using (1) admin overrides, then (2) the seeded names dictionary, else a
  best-effort passthrough flagged as unresolved.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass

from nlp.dictionaries.names import NAMES

# Arabic diacritics / marks to strip for normalization.
#   harakat + tanwin + shadda + sukun (0x064B-0x0652), superscript alef (0x0670),
#   Quranic annotation marks (0x0610-0x061A), and tatweel/kashida (0x0640).
_TASHKEEL = set(
    [chr(c) for c in range(0x064B, 0x0653)]
    + [chr(0x0670)]
    + [chr(c) for c in range(0x0610, 0x061B)]
    + [chr(0x0640)]
)


def strip_tashkeel(text: str) -> str:
    """Remove all diacritics and the tatweel from ``text``."""
    if not text:
        return ""
    return "".join(ch for ch in text if ch not in _TASHKEEL)


def normalize(text: str) -> str:
    """Normalization key for lookups: strip tashkeel/tatweel, fold alef-hamza
    forms (أ إ آ ٱ → ا), collapse internal whitespace, and trim.

    Applied identically to dictionary keys and to incoming text so matching is
    consistent. Intentionally conservative (no ة/ى/ؤ/ئ folding) to avoid
    collapsing genuinely different names.
    """
    text = strip_tashkeel(text or "")
    for src in ("أ", "إ", "آ", "ٱ"):
        text = text.replace(src, "ا")
    return " ".join(text.split()).strip()


# Precomputed normalized index of the seed names: normalized-plain → diacritized.
_NAME_INDEX: dict[str, str] = {normalize(k): v for k, v in NAMES.items()}


@dataclass
class NameResolution:
    """Result of resolving a passenger name."""

    text: str          # diacritized form to speak (best effort if unresolved)
    resolved: bool     # True if it came from an override or the dictionary
    source: str        # 'override' | 'dictionary' | 'passthrough'


class OverrideStore:
    """JSON-backed store of locked diacritized forms for arbitrary phrases/names.

    Keys are normalized (see :func:`normalize`) so lookups tolerate tashkeel and
    alef-hamza variation in the operator's input. Values are the exact, locked
    diacritized strings to speak. Thread-safe for the dashboard's edit path.
    """

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.RLock()
        # normalized_key -> {"display": original_input, "value": diacritized}
        self._data: dict[str, dict[str, str]] = {}
        self.load()

    def load(self) -> None:
        with self._lock:
            if os.path.exists(self.path):
                try:
                    with open(self.path, "r", encoding="utf-8") as fh:
                        raw = json.load(fh)
                    if isinstance(raw, dict):
                        self._data = {
                            normalize(k): {
                                "display": v.get("display", k)
                                if isinstance(v, dict) else k,
                                "value": v.get("value") if isinstance(v, dict) else v,
                            }
                            for k, v in raw.items()
                        }
                except (json.JSONDecodeError, OSError):
                    # Corrupt/unreadable store must not crash the app; start empty.
                    self._data = {}
            else:
                self._data = {}

    def save(self) -> None:
        with self._lock:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)

    def get(self, text: str) -> str | None:
        """Return the locked diacritized form for ``text`` or ``None``."""
        with self._lock:
            entry = self._data.get(normalize(text))
            return entry["value"] if entry else None

    def set(self, text: str, diacritized: str) -> None:
        """Add/replace a locked form and persist."""
        if not text or not diacritized:
            raise ValueError("both text and diacritized form are required")
        with self._lock:
            self._data[normalize(text)] = {
                "display": text.strip(),
                "value": diacritized,
            }
            self.save()

    def remove(self, text: str) -> bool:
        with self._lock:
            key = normalize(text)
            if key in self._data:
                del self._data[key]
                self.save()
                return True
            return False

    def all(self) -> dict[str, dict[str, str]]:
        """Return a copy suitable for display in the dashboard."""
        with self._lock:
            return {k: dict(v) for k, v in self._data.items()}


def resolve_name(name: str, overrides: OverrideStore | None = None) -> NameResolution:
    """Resolve an operator-typed passenger name to its diacritized form.

    Order of precedence: admin override → seed dictionary (exact then
    normalized) → best-effort passthrough (tashkeel stripped), flagged
    unresolved so callers/logs can surface tricky names to an admin.
    """
    if not name or not name.strip():
        return NameResolution(text="", resolved=False, source="passthrough")

    name = name.strip()

    if overrides is not None:
        locked = overrides.get(name)
        if locked:
            return NameResolution(text=locked, resolved=True, source="override")

    # Exact plain-key match (already tashkeel-free keys in NAMES).
    exact = NAMES.get(strip_tashkeel(name).strip())
    if exact:
        return NameResolution(text=exact, resolved=True, source="dictionary")

    # Normalized match (handles alef-hamza / tashkeel variation).
    norm = _NAME_INDEX.get(normalize(name))
    if norm:
        return NameResolution(text=norm, resolved=True, source="dictionary")

    # Unknown: speak what was sent (without tashkeel) but flag it.
    return NameResolution(text=strip_tashkeel(name), resolved=False, source="passthrough")


__all__ = [
    "strip_tashkeel",
    "normalize",
    "NameResolution",
    "OverrideStore",
    "resolve_name",
]
