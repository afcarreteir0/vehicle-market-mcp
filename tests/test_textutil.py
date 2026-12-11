import pytest

from app.textutil import key, redact, to_int


def test_to_int():
    assert [to_int(x) for x in ("10.450 €", "20.000 km", "N/A", None, 12.0)] == [10450, 20000, None, None, 12]


def test_key_ignores_case_accents_and_punctuation():
    assert key("MT-07") == key("mt 07") and key("Citroën") == "citroen"


@pytest.mark.parametrize("text", ["912345678", "912 345 678", "912-345-678", "+351 912 345 678", "00351912345678", "214 567 890"])
def test_phone_numbers_are_removed(text):
    assert redact(f"Ligue {text}.") == "Ligue [phone removed]."


@pytest.mark.parametrize("text", ["Preço 12.500 €", "228 000 km", "Ano 2015, 150 000 km, 1995 cc", "93.000 km 2015"])
def test_prices_and_mileage_are_not_mistaken_for_phones(text):
    assert redact(text) == text
