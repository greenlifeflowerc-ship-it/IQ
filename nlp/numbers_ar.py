"""Integer → Arabic cardinal words with full diacritics (tashkeel), range 1..9999.

The output is a clean, pronounceable cardinal string suitable for TTS. Grammatical
case (raf'/nasb/jarr) is intentionally *not* inflected here — the diacritized
announcement templates own the surrounding case. We therefore emit a single,
natural masculine cardinal form and let the template context carry the sentence.

Construction rules (see BUILD_SPEC §6.1):
  * units 1..9, ten, 11..19 (teens), tens 20..90, hundreds 100..900, thousands.
  * parts are joined with the conjunction «وَ» attached to the following part,
    e.g. 215 → «مِئَتَان وَخَمْسَةَ عَشَرَ», 24 → «أَرْبَعَة وَعِشْرُونَ».
"""
from __future__ import annotations

# --- Base lexicon (fully diacritized) --------------------------------------

# Standalone units 1..9 (index 0 unused).
UNITS = [
    "",          # 0 placeholder
    "وَاحِد",     # 1
    "اِثْنَان",    # 2
    "ثَلَاثَة",    # 3
    "أَرْبَعَة",   # 4
    "خَمْسَة",    # 5
    "سِتَّة",      # 6
    "سَبْعَة",    # 7
    "ثَمَانِيَة",  # 8
    "تِسْعَة",    # 9
]

TEN = "عَشَرَة"  # 10

# Teens 11..19 (index 11..19). These are single lexical units (no internal «وَ»).
TEENS = {
    11: "أَحَدَ عَشَرَ",
    12: "اِثْنَا عَشَرَ",
    13: "ثَلَاثَةَ عَشَرَ",
    14: "أَرْبَعَةَ عَشَرَ",
    15: "خَمْسَةَ عَشَرَ",
    16: "سِتَّةَ عَشَرَ",
    17: "سَبْعَةَ عَشَرَ",
    18: "ثَمَانِيَةَ عَشَرَ",
    19: "تِسْعَةَ عَشَرَ",
}

# Tens 20..90 keyed by the tens digit (2..9).
TENS = {
    2: "عِشْرُونَ",
    3: "ثَلَاثُونَ",
    4: "أَرْبَعُونَ",
    5: "خَمْسُونَ",
    6: "سِتُّونَ",
    7: "سَبْعُونَ",
    8: "ثَمَانُونَ",
    9: "تِسْعُونَ",
}

# Hundreds 100..900 keyed by the hundreds digit (1..9).
HUNDREDS = {
    1: "مِئَة",
    2: "مِئَتَان",
    3: "ثَلَاثُمِئَة",
    4: "أَرْبَعُمِئَة",
    5: "خَمْسُمِئَة",
    6: "سِتُّمِئَة",
    7: "سَبْعُمِئَة",
    8: "ثَمَانِمِئَة",
    9: "تِسْعُمِئَة",
}

_ALF = "أَلْف"        # 1000
_ALFAN = "أَلْفَان"   # 2000
_ALAF = "آلَاف"      # plural used for 3..9 thousands


def _join(parts: list[str]) -> str:
    """Join word-parts with «وَ» attached to every part after the first."""
    parts = [p for p in parts if p]
    if not parts:
        return ""
    out = parts[0]
    for p in parts[1:]:
        out += " وَ" + p
    return out


def _two_digits(n: int) -> str:
    """Words for 0..99 (0 → empty string)."""
    if n == 0:
        return ""
    if n < 10:
        return UNITS[n]
    if n == 10:
        return TEN
    if n < 20:
        return TEENS[n]
    tens_digit, unit_digit = divmod(n, 10)
    if unit_digit == 0:
        return TENS[tens_digit]
    # unit «وَ» tens  →  e.g. «أَرْبَعَة وَعِشْرُونَ»
    return _join([UNITS[unit_digit], TENS[tens_digit]])


def _hundreds(n: int) -> str:
    """Words for 0..999 (0 → empty string)."""
    if n == 0:
        return ""
    h, rest = divmod(n, 100)
    parts: list[str] = []
    if h:
        parts.append(HUNDREDS[h])
    if rest:
        parts.append(_two_digits(rest))
    return _join(parts)


def _thousands(t: int) -> str:
    """Words for the thousands group given the thousands digit 1..9."""
    if t == 1:
        return _ALF
    if t == 2:
        return _ALFAN
    # 3..9 thousands → «ثَلَاثَة آلَاف» ... «تِسْعَة آلَاف»
    return f"{UNITS[t]} {_ALAF}"


def number_to_arabic_words(n: int) -> str:
    """Return the fully-diacritized Arabic cardinal for ``n`` (1..9999).

    Raises ``ValueError`` for values outside the supported range or non-integers.
    """
    if isinstance(n, bool) or not isinstance(n, int):
        raise ValueError(f"expected an int in 1..9999, got {n!r}")
    if n < 1 or n > 9999:
        raise ValueError(f"number out of supported range 1..9999: {n}")

    thousands_digit, rest = divmod(n, 1000)
    parts: list[str] = []
    if thousands_digit:
        parts.append(_thousands(thousands_digit))
    if rest:
        parts.append(_hundreds(rest))
    return _join(parts)


# Convenience: digits as a plain ASCII string (for EN templates / logs).
def number_to_digits(n: int) -> str:
    """Return the number as Western digits, e.g. 215 → '215'."""
    return str(int(n))


__all__ = ["number_to_arabic_words", "number_to_digits"]
