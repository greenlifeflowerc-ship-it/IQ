"""Tests for bot.parser — every command type, case variations, malformed input."""
import pytest

from bot.parser import ParseError, parse
from templates.announcements import ARRIVAL, DEPARTURE, FINAL_CALL, PAGING


def test_departure_basic():
    i = parse("IA 215 IST G 24")
    assert i.type == DEPARTURE
    assert (i.airline, i.flight, i.dest, i.gate) == ("IA", "215", "IST", "24")


def test_departure_gate_glued():
    assert parse("IA 215 IST G24").gate == "24"


def test_departure_bare_gate():
    assert parse("IA 215 IST 24").gate == "24"


def test_case_insensitive_keywords_and_codes():
    i = parse("ia 215 ist g 24")
    assert i.type == DEPARTURE and i.airline == "IA" and i.dest == "IST"
    f = parse("ia f 215 ist g 24")
    assert f.type == FINAL_CALL
    a = parse("ia a 215 ist")
    assert a.type == ARRIVAL


def test_final_call():
    i = parse("IA F 215 IST G 24")
    assert i.type == FINAL_CALL
    assert (i.airline, i.flight, i.dest, i.gate) == ("IA", "215", "IST", "24")


def test_arrival_no_gate():
    i = parse("IA A 215 IST")
    assert i.type == ARRIVAL
    assert i.gate is None and i.flight == "215" and i.dest == "IST"


def test_arrival_rejects_gate():
    with pytest.raises(ParseError):
        parse("IA A 215 IST G 24")


def test_paging_single_and_multiword():
    assert parse("N محمد").type == PAGING
    assert parse("N محمد").name == "محمد"
    assert parse("N عبد الله").name == "عبد الله"
    assert parse("n محمد").name == "محمد"      # lowercase keyword


@pytest.mark.parametrize("bad", [
    "",
    "   ",
    "IA",                    # too short
    "IA 215",                # missing dest
    "IA 215 IST",            # departure missing gate
    "IA 215 IST G",          # G with no number
    "IA 215 IST G 24 extra", # trailing junk
    "N",                     # paging with no name
])
def test_malformed_raises(bad):
    with pytest.raises(ParseError):
        parse(bad)


def test_unknown_airline():
    with pytest.raises(ParseError):
        parse("ZZ 215 IST G 24")


def test_unknown_destination():
    with pytest.raises(ParseError):
        parse("IA 215 ZZZ G 24")


def test_non_numeric_flight():
    with pytest.raises(ParseError):
        parse("IA abc IST G 24")


@pytest.mark.parametrize("cmd", [
    "IA 10000 IST G 24",   # flight out of range
    "IA 215 IST G 99999",  # gate out of range
    "IA 0 IST G 24",       # flight below range
])
def test_number_range(cmd):
    with pytest.raises(ParseError):
        parse(cmd)


def test_parse_error_carries_help():
    try:
        parse("garbage that fails")
    except ParseError as exc:
        assert exc.message           # user-facing help text present
        assert "Departure" in exc.message or "مغادرة" in exc.message
