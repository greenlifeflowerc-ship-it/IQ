"""Airline dictionary: code → {ar (diacritized), en}.

Dictionary-driven so more airlines can be added later (BUILD_SPEC §5/§6.3),
either by editing this seed or via the dashboard override store. Codes are
matched case-insensitively.

Note on the Arabic form: the seed value «الْخُطُوطِ الْجَوِّيَّةِ الْعِرَاقِيَّةِ»
is pre-diacritized in the *genitive* (jarr) because it is always uttered after
«رِحْلَةِ …» in the templates (see templates/announcements.py). Keep new entries
consistent with that usage, or add a locked override for tricky names.
"""
from __future__ import annotations

AIRLINES: dict[str, dict[str, str]] = {
    "IA": {"ar": "الْخُطُوطِ الْجَوِّيَّةِ الْعِرَاقِيَّةِ", "en": "Iraqi Airways"},
}


def get_airline(code: str) -> dict[str, str] | None:
    """Case-insensitive lookup. Returns ``{'ar':..., 'en':...}`` or ``None``."""
    if not code:
        return None
    return AIRLINES.get(code.strip().upper())


__all__ = ["AIRLINES", "get_airline"]
