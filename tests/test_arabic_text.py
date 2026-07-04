"""Tests for nlp.arabic_text — tashkeel handling, name resolution, overrides."""
import pytest

from nlp.arabic_text import (
    OverrideStore,
    normalize,
    resolve_name,
    strip_tashkeel,
)


def test_strip_tashkeel():
    assert strip_tashkeel("مُحَمَّد") == "محمد"
    assert strip_tashkeel("إِسْطَنْبُول") == "إسطنبول"
    assert strip_tashkeel("") == ""


def test_normalize_folds_alef_hamza_and_tashkeel():
    assert normalize("أَحْمَد") == "احمد"
    assert normalize("إِبْرَاهِيم") == "ابراهيم"
    assert normalize("آدَم") == "ادم"
    assert normalize("  محمد   ") == "محمد"


def test_resolve_name_dictionary_plain():
    r = resolve_name("محمد")
    assert r.resolved and r.source == "dictionary"
    assert r.text == "مُحَمَّد"


def test_resolve_name_with_tashkeel_input():
    r = resolve_name("مُحَمَّد")
    assert r.resolved and r.text == "مُحَمَّد"


def test_resolve_name_alef_variant():
    # Operator typed bare alef where the seed key also uses bare alef; and the
    # hamza variant must still resolve via normalization.
    assert resolve_name("احمد").text == "أَحْمَد"
    assert resolve_name("أحمد").text == "أَحْمَد"


def test_resolve_name_unknown_passthrough():
    r = resolve_name("سندباد")
    assert not r.resolved and r.source == "passthrough"
    assert r.text == "سندباد"


def test_resolve_name_empty():
    r = resolve_name("   ")
    assert not r.resolved and r.text == ""


def test_override_store_roundtrip(tmp_path):
    path = str(tmp_path / "overrides.json")
    store = OverrideStore(path)
    assert store.get("زوينة") is None

    store.set("زوينة", "زُوَيْنَة")
    assert store.get("زوينة") == "زُوَيْنَة"
    # Tolerates tashkeel/alef variation on lookup.
    assert store.get("زُوَيْنَة") == "زُوَيْنَة"

    # Persisted: a fresh store from the same file sees it.
    store2 = OverrideStore(path)
    assert store2.get("زوينة") == "زُوَيْنَة"

    assert store2.remove("زوينة") is True
    assert store2.get("زوينة") is None


def test_override_wins_over_dictionary(tmp_path):
    path = str(tmp_path / "overrides.json")
    store = OverrideStore(path)
    store.set("محمد", "مُحَمَّدٌ الْخَاصّ")
    r = resolve_name("محمد", overrides=store)
    assert r.source == "override"
    assert r.text == "مُحَمَّدٌ الْخَاصّ"


def test_override_store_requires_both_values(tmp_path):
    store = OverrideStore(str(tmp_path / "o.json"))
    with pytest.raises(ValueError):
        store.set("", "x")
    with pytest.raises(ValueError):
        store.set("x", "")


def test_override_store_survives_corrupt_file(tmp_path):
    path = tmp_path / "overrides.json"
    path.write_text("{ this is not valid json ", encoding="utf-8")
    store = OverrideStore(str(path))  # must not raise
    assert store.all() == {}
