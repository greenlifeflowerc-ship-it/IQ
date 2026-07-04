"""Tests for nlp.numbers_ar — covers every value listed in BUILD_SPEC §12."""
import pytest

from nlp.numbers_ar import number_to_arabic_words, number_to_digits

# Golden diacritized cardinals for the exact §12 test set.
GOLDEN = {
    1: "وَاحِد",
    9: "تِسْعَة",
    10: "عَشَرَة",
    11: "أَحَدَ عَشَرَ",
    15: "خَمْسَةَ عَشَرَ",
    19: "تِسْعَةَ عَشَرَ",
    20: "عِشْرُونَ",
    21: "وَاحِد وَعِشْرُونَ",
    24: "أَرْبَعَة وَعِشْرُونَ",
    99: "تِسْعَة وَتِسْعُونَ",
    100: "مِئَة",
    200: "مِئَتَان",
    215: "مِئَتَان وَخَمْسَةَ عَشَرَ",
    999: "تِسْعُمِئَة وَتِسْعَة وَتِسْعُونَ",
    1000: "أَلْف",
    1234: "أَلْف وَمِئَتَان وَأَرْبَعَة وَثَلَاثُونَ",
    2000: "أَلْفَان",
    9999: "تِسْعَة آلَاف وَتِسْعُمِئَة وَتِسْعَة وَتِسْعُونَ",
}


@pytest.mark.parametrize("n,expected", list(GOLDEN.items()))
def test_golden_values(n, expected):
    assert number_to_arabic_words(n) == expected


def test_all_outputs_are_distinct():
    outs = [number_to_arabic_words(n) for n in GOLDEN]
    assert len(set(outs)) == len(outs)


def test_no_western_digits_in_output():
    for n in range(1, 10000):
        w = number_to_arabic_words(n)
        assert not any(ch.isdigit() for ch in w), f"digit leaked for {n}: {w}"


def test_full_range_never_empty():
    for n in range(1, 10000):
        assert number_to_arabic_words(n).strip(), f"empty result for {n}"


def test_conjunction_present_in_compounds():
    # Compound numbers (units+tens) must contain the «وَ» conjunction.
    assert "وَ" in number_to_arabic_words(21)
    assert "وَ" in number_to_arabic_words(215)
    assert "وَ" in number_to_arabic_words(1234)
    # Round tens/hundreds/thousands need no internal conjunction.
    assert "وَ" not in number_to_arabic_words(20)
    assert "وَ" not in number_to_arabic_words(100)
    assert "وَ" not in number_to_arabic_words(1000)


@pytest.mark.parametrize("bad", [0, -1, 10000, 100000])
def test_out_of_range_raises(bad):
    with pytest.raises(ValueError):
        number_to_arabic_words(bad)


@pytest.mark.parametrize("bad", ["5", 5.0, None, True, False])
def test_non_int_raises(bad):
    with pytest.raises(ValueError):
        number_to_arabic_words(bad)


def test_number_to_digits():
    assert number_to_digits(215) == "215"
    assert number_to_digits(24) == "24"
