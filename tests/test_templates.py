"""Tests for templates.announcements — placeholder substitution per BUILD_SPEC §12."""
import pytest

from templates.announcements import (
    ARRIVAL,
    DEPARTURE,
    FINAL_CALL,
    PAGING,
    build_announcement,
)


def test_departure_substitution():
    ar, en = build_announcement(
        DEPARTURE,
        airline_ar="الْخُطُوطِ الْجَوِّيَّةِ الْعِرَاقِيَّةِ",
        airline_en="Iraqi Airways",
        flight="215",
        dest_ar="إِسْطَنْبُول",
        dest_en="Istanbul",
        gate="24",
    )
    # Arabic: flight/gate rendered as words, correct dest, ends with شكرا.
    assert "مِئَتَان وَخَمْسَةَ عَشَرَ" in ar          # 215 in words
    assert "أَرْبَعَة وَعِشْرُونَ" in ar               # gate 24 in words
    assert "إِسْطَنْبُول" in ar
    assert ar.strip().endswith("شُكْرًا.")
    # English: digits + names, ends with Thank you.
    assert "215" in en and "Gate 24" in en
    assert "Iraqi Airways" in en and "Istanbul" in en
    assert en.strip().endswith("Thank you.")


def test_final_call_substitution():
    ar, en = build_announcement(
        FINAL_CALL, airline_ar="X", airline_en="Iraqi Airways",
        flight="7", dest_ar="دُبَي", dest_en="Dubai", gate="G5".lstrip("G"),
    )
    assert "النِّدَاءُ الْأَخِيرُ" in ar
    assert "Final call" in en
    assert "flight number 7" in en


def test_arrival_has_no_gate():
    ar, en = build_announcement(
        ARRIVAL, airline_ar="X", airline_en="Iraqi Airways",
        flight="215", dest_ar="دُبَي", dest_en="Dubai",
    )
    assert "وُصُولِ" in ar
    assert "arrival" in en
    # Arrival template has no gate placeholder at all.
    assert "Gate" not in en


def test_paging_uses_name():
    ar, en = build_announcement(PAGING, name_ar="مُحَمَّد", name_en="Mohammed")
    assert "مُحَمَّد" in ar
    assert "Mohammed" in en
    assert "information desk" in en


def test_paging_en_falls_back_to_stripped_name():
    # When no english name is supplied, EN uses the tashkeel-stripped form.
    ar, en = build_announcement(PAGING, name_ar="مُحَمَّد")
    assert "محمد" in en  # stripped fallback


def test_no_placeholder_leftovers():
    for kwargs in (
        dict(ann_type=DEPARTURE, airline_ar="A", airline_en="B", flight="1",
             dest_ar="C", dest_en="D", gate="1"),
        dict(ann_type=ARRIVAL, airline_ar="A", airline_en="B", flight="1",
             dest_ar="C", dest_en="D"),
        dict(ann_type=PAGING, name_ar="مُحَمَّد"),
    ):
        ar, en = build_announcement(**kwargs)
        assert "{" not in ar and "}" not in ar
        assert "{" not in en and "}" not in en


def test_missing_gate_raises():
    with pytest.raises(ValueError):
        build_announcement(DEPARTURE, airline_ar="A", airline_en="B",
                           flight="1", dest_ar="C", dest_en="D")  # no gate


def test_missing_flight_raises():
    with pytest.raises(ValueError):
        build_announcement(ARRIVAL, airline_ar="A", airline_en="B",
                           dest_ar="C", dest_en="D")  # no flight


def test_unknown_type_raises():
    with pytest.raises(ValueError):
        build_announcement("emergency_evacuation", name_ar="X")
