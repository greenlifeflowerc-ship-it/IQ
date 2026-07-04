"""Bilingual announcement templates and the text builder (BUILD_SPEC §7).

Each announcement type has a fully-diacritized Arabic template and an English
template. :func:`build_announcement` fills them from resolved fields and returns
``(text_ar, text_en)``. Play order (chime → AR → gap → EN) is handled later in
``tts/postprocess.py`` — this module only produces text.

Placeholders: {airline_ar} {airline_en} {flight_words} {flight_digits}
{dest_ar} {dest_en} {gate_words} {gate_digits} {name}. Every announcement ends
with «شُكْرًا» / "Thank you." These texts are the operator-reviewable starting point.
"""
from __future__ import annotations

from nlp.arabic_text import strip_tashkeel
from nlp.numbers_ar import number_to_arabic_words

# Announcement type constants (kept as plain strings for easy logging/serialization).
DEPARTURE = "departure"
FINAL_CALL = "final_call"
ARRIVAL = "arrival"
PAGING = "paging"
DIRECT_VOICE = "direct_voice"  # passthrough audio, no text (handled by the bot)

ALL_TYPES = (DEPARTURE, FINAL_CALL, ARRIVAL, PAGING)

TEMPLATES: dict[str, dict[str, str]] = {
    DEPARTURE: {
        "ar": (
            "اِنْتِبَاهْ، رَجَاءً. يُعْلِنُ مَطَارُ بَغْدَادَ الدُّوَلِيُّ عَنْ مُغَادَرَةِ رِحْلَةِ "
            "{airline_ar} رَقْمِ {flight_words}، الْمُتَّجِهَةِ إِلَى {dest_ar}. يُرْجَى مِنَ "
            "الْمُسَافِرِينَ الْكِرَامِ التَّوَجُّهُ إِلَى الْبَوَّابَةِ رَقْمِ {gate_words}. شُكْرًا."
        ),
        "en": (
            "Attention please. Baghdad International Airport announces the departure of "
            "{airline_en} flight number {flight_digits} to {dest_en}. Passengers are kindly "
            "requested to proceed to Gate {gate_digits}. Thank you."
        ),
    },
    FINAL_CALL: {
        "ar": (
            "اِنْتِبَاهْ، رَجَاءً. النِّدَاءُ الْأَخِيرُ لِرِحْلَةِ {airline_ar} رَقْمِ {flight_words} "
            "الْمُتَّجِهَةِ إِلَى {dest_ar}. يُرْجَى مِنَ الْمُسَافِرِينَ الْكِرَامِ التَّوَجُّهُ فَوْرًا "
            "إِلَى الْبَوَّابَةِ رَقْمِ {gate_words}. شُكْرًا."
        ),
        "en": (
            "Attention please. Final call for {airline_en} flight number {flight_digits} to "
            "{dest_en}. Passengers are kindly requested to proceed immediately to Gate "
            "{gate_digits}. Thank you."
        ),
    },
    ARRIVAL: {
        "ar": (
            "اِنْتِبَاهْ، رَجَاءً. يُعْلِنُ مَطَارُ بَغْدَادَ الدُّوَلِيُّ عَنْ وُصُولِ رِحْلَةِ {airline_ar} "
            "رَقْمِ {flight_words} الْقَادِمَةِ مِنْ {dest_ar}. شُكْرًا."
        ),
        "en": (
            "Attention please. Baghdad International Airport announces the arrival of "
            "{airline_en} flight number {flight_digits} from {dest_en}. Thank you."
        ),
    },
    PAGING: {
        "ar": (
            "اِنْتِبَاهْ، رَجَاءً. الْمُسَافِرُ الْكَرِيمُ {name}، يُرْجَى التَّوَجُّهُ إِلَى مَكْتَبِ "
            "اسْتِعْلَامَاتِ الْمَطَارِ. شُكْرًا."
        ),
        "en": (
            "Attention please. Passenger {name}, please proceed to the airport "
            "information desk. Thank you."
        ),
    },
}

# Which fields each type requires. Used for validation and by the parser.
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    DEPARTURE: ("airline", "flight", "dest", "gate"),
    FINAL_CALL: ("airline", "flight", "dest", "gate"),
    ARRIVAL: ("airline", "flight", "dest"),
    PAGING: ("name",),
}


def _flight_words(flight: str | int) -> str:
    try:
        n = int(str(flight).strip())
    except (TypeError, ValueError):
        raise ValueError(f"flight must be numeric, got {flight!r}")
    return number_to_arabic_words(n)


def build_announcement(
    ann_type: str,
    *,
    airline_ar: str = "",
    airline_en: str = "",
    flight: str | int | None = None,
    dest_ar: str = "",
    dest_en: str = "",
    gate: str | int | None = None,
    name_ar: str = "",
    name_en: str | None = None,
) -> tuple[str, str]:
    """Return ``(text_ar, text_en)`` for the given announcement type.

    Numbers are rendered to Arabic words for the AR text and kept as digits for
    the EN text. Raises ``ValueError`` for unknown types or missing fields.
    """
    if ann_type not in TEMPLATES:
        raise ValueError(f"unknown announcement type: {ann_type!r}")

    ctx = {
        "airline_ar": airline_ar,
        "airline_en": airline_en,
        "flight_words": "",
        "flight_digits": "",
        "dest_ar": dest_ar,
        "dest_en": dest_en,
        "gate_words": "",
        "gate_digits": "",
        # AR uses the diacritized name; EN falls back to the plain (tashkeel-free) form.
        "name": name_ar,
    }

    if ann_type in (DEPARTURE, FINAL_CALL, ARRIVAL):
        if flight is None:
            raise ValueError(f"{ann_type} requires a flight number")
        ctx["flight_words"] = _flight_words(flight)
        ctx["flight_digits"] = str(flight).strip()

    if ann_type in (DEPARTURE, FINAL_CALL):
        if gate is None:
            raise ValueError(f"{ann_type} requires a gate number")
        ctx["gate_words"] = number_to_arabic_words(int(str(gate).strip()))
        ctx["gate_digits"] = str(gate).strip()

    text_ar = TEMPLATES[ann_type]["ar"].format(**ctx)

    # EN name context uses name_en (or a stripped fallback) instead of the AR one.
    en_ctx = dict(ctx)
    en_ctx["name"] = name_en if name_en is not None else strip_tashkeel(name_ar)
    text_en = TEMPLATES[ann_type]["en"].format(**en_ctx)

    return text_ar, text_en


__all__ = [
    "DEPARTURE",
    "FINAL_CALL",
    "ARRIVAL",
    "PAGING",
    "DIRECT_VOICE",
    "ALL_TYPES",
    "TEMPLATES",
    "REQUIRED_FIELDS",
    "build_announcement",
]
