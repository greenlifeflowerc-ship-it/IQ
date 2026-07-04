"""Command-grammar parser (BUILD_SPEC §5): raw text → structured ``Intent``.

Grammar (keywords F/A/G/N are case-insensitive; airline/dest resolve through the
dictionaries)::

    Departure    <AIRLINE> <flight> <dest> G <gate>     e.g.  IA 215 IST G 24
    Final call   <AIRLINE> F <flight> <dest> G <gate>   e.g.  IA F 215 IST G 24
    Arrival      <AIRLINE> A <flight> <dest>            e.g.  IA A 215 IST
    Paging       N <name>                               e.g.  N محمد

Rules: flight/gate are digits (gate may be written ``24`` or ``G24``); an unknown
destination or airline is rejected with a helpful error; malformed input raises
:class:`ParseError` carrying usage help. A partially-parsed command is never
returned — callers must not broadcast on a ``ParseError``.
"""
from __future__ import annotations

from dataclasses import dataclass

from nlp.dictionaries.airlines import get_airline
from nlp.dictionaries.destinations import get_destination
from templates.announcements import ARRIVAL, DEPARTURE, FINAL_CALL, PAGING

# Flight/gate numeric range supported by the Arabic numbers engine.
_MIN_NUM = 1
_MAX_NUM = 9999

USAGE = (
    "❌ صيغة غير صحيحة / Invalid command.\n\n"
    "الصيغ المقبولة / Accepted formats:\n"
    "• مغادرة / Departure:  <AIRLINE> <flight> <dest> G <gate>\n"
    "    مثال / e.g.  IA 215 IST G 24\n"
    "• نداء أخير / Final call:  <AIRLINE> F <flight> <dest> G <gate>\n"
    "    مثال / e.g.  IA F 215 IST G 24\n"
    "• وصول / Arrival:  <AIRLINE> A <flight> <dest>\n"
    "    مثال / e.g.  IA A 215 IST\n"
    "• نداء مسافر / Paging:  N <name>\n"
    "    مثال / e.g.  N محمد\n"
    "• أو أرسل رسالة صوتية للبث المباشر / or send a voice message to play as-is."
)


class ParseError(ValueError):
    """Raised on malformed input. ``message`` is a user-facing help string."""

    def __init__(self, message: str = USAGE, *, reason: str = ""):
        super().__init__(message)
        self.message = message
        self.reason = reason or message


@dataclass
class Intent:
    type: str
    airline: str | None = None      # resolved airline code (upper-case)
    flight: str | None = None       # digits
    dest: str | None = None         # resolved destination code (upper-case)
    gate: str | None = None         # digits
    name: str | None = None         # raw passenger name (paging)
    raw: str = ""


def _is_digits(tok: str) -> bool:
    return tok.isdigit()


def _validate_number(tok: str, field: str) -> str:
    if not _is_digits(tok):
        raise ParseError(reason=f"{field} must be numeric, got {tok!r}")
    value = int(tok)
    if value < _MIN_NUM or value > _MAX_NUM:
        raise ParseError(
            reason=f"{field} {value} out of range {_MIN_NUM}-{_MAX_NUM}"
        )
    return str(value)


def _resolve_gate(tokens: list[str]) -> str:
    """Parse the gate from the trailing tokens after the destination.

    Accepts ``G 24``, ``G24``, or a bare ``24``. Rejects extra trailing tokens.
    """
    if not tokens:
        raise ParseError(reason="missing gate (departure/final call require G <gate>)")

    first = tokens[0]
    if first.upper() == "G":
        if len(tokens) < 2:
            raise ParseError(reason="missing gate number after 'G'")
        if len(tokens) > 2:
            raise ParseError(reason="unexpected extra tokens after gate")
        return _validate_number(tokens[1], "gate")

    if first.upper().startswith("G") and first[1:].isdigit():
        if len(tokens) > 1:
            raise ParseError(reason="unexpected extra tokens after gate")
        return _validate_number(first[1:], "gate")

    # Bare numeric gate (lenient).
    if len(tokens) > 1:
        raise ParseError(reason="unexpected extra tokens after gate")
    return _validate_number(first, "gate")


def _resolve_airline(code: str) -> str:
    if get_airline(code) is None:
        raise ParseError(reason=f"unknown airline code {code!r}")
    return code.upper()


def _resolve_dest(code: str) -> str:
    if get_destination(code) is None:
        raise ParseError(reason=f"unknown destination code {code!r}")
    return code.upper()


def parse(text: str) -> Intent:
    """Parse ``text`` into an :class:`Intent`. Raises :class:`ParseError`."""
    if text is None or not text.strip():
        raise ParseError(reason="empty command")

    raw = text.strip()
    tokens = raw.split()

    # --- Paging: leading N ------------------------------------------------
    if tokens[0].upper() == "N":
        name = " ".join(tokens[1:]).strip()
        if not name:
            raise ParseError(reason="paging requires a name after 'N'")
        return Intent(type=PAGING, name=name, raw=raw)

    # --- Flight-based types: first token is the airline -------------------
    if len(tokens) < 2:
        raise ParseError(reason="command too short")

    airline = _resolve_airline(tokens[0])
    rest = tokens[1:]
    marker = rest[0].upper()

    if marker == "F":
        ann_type = FINAL_CALL
        rest = rest[1:]
    elif marker == "A":
        ann_type = ARRIVAL
        rest = rest[1:]
    else:
        ann_type = DEPARTURE  # departure has no keyword between airline and flight

    # flight
    if not rest:
        raise ParseError(reason="missing flight number")
    flight = _validate_number(rest[0], "flight")
    rest = rest[1:]

    # dest
    if not rest:
        raise ParseError(reason="missing destination code")
    dest = _resolve_dest(rest[0])
    rest = rest[1:]

    if ann_type == ARRIVAL:
        if rest:
            raise ParseError(reason="arrival takes no gate")
        return Intent(type=ARRIVAL, airline=airline, flight=flight, dest=dest, raw=raw)

    # departure / final call → gate required
    gate = _resolve_gate(rest)
    return Intent(
        type=ann_type, airline=airline, flight=flight, dest=dest, gate=gate, raw=raw
    )


__all__ = ["Intent", "ParseError", "parse", "USAGE"]
