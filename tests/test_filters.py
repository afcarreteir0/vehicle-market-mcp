from app.filters import passes_basic, passes_criteria, passes_engine
from app.models import Criteria
from tests.conftest import make_listing


def test_price_bounds():
    c = Criteria(brand="x", price_min=2000, price_max=6000)
    assert passes_basic(make_listing(price=5000), c)
    assert not passes_basic(make_listing(price=1500), c)
    assert not passes_basic(make_listing(price=6500), c)


def test_year_and_mileage():
    c = Criteria(brand="x", year_min=2010, mileage_max=30000)
    assert passes_basic(make_listing(year=2018, kms=20000), c)
    assert not passes_basic(make_listing(year=2005), c)
    assert not passes_basic(make_listing(kms=45000), c)


def test_unknown_values_strict_vs_lenient():
    c = Criteria(brand="x", year_min=2010, mileage_max=30000)
    card = make_listing(year=None, kms=None)
    assert passes_basic(card, c, strict=False)  # stage 1: can't reject what we don't know
    assert not passes_basic(card, c, strict=True)  # stage 2: can't verify -> reject


def test_no_criteria_set_accepts_everything():
    assert passes_criteria(make_listing(price=None, year=None, kms=None, cc_min=None), Criteria(brand="x"))


def test_engine_range_must_contain_cc():
    c = Criteria(brand="x", cc=600)
    assert passes_engine(make_listing(cc_min=501, cc_max=1000), c)
    assert not passes_engine(make_listing(cc_min=126, cc_max=500), c)
    assert not passes_engine(make_listing(cc_min=None, cc_max=None), c)
    assert passes_engine(make_listing(cc_min=600, cc_max=None), c)  # single value
