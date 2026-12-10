import pytest

from app import config, store
from app.models import Criteria, Deal, Listing


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file."""
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    store.init_db()


@pytest.fixture
def criteria() -> Criteria:
    return Criteria(brand="Yamaha", location="Lisboa", price_min=2000, price_max=10000, year_min=2005)


def make_listing(**kw) -> Listing:
    base = dict(
        title="Yamaha MT-07",
        link="https://www.olx.pt/d/anuncio/yamaha-mt-07-IDabc.html",
        price=5000,
        year=2018,
        kms=20000,
        cc_min=501,
        cc_max=1000,
        location="Lisboa",
        description="Mota em excelente estado, único dono, sem acidentes, revisões feitas.",
    )
    base.update(kw)
    return Listing(**base)


def make_deal(**kw) -> Deal:
    base = dict(is_good_deal=True, score=85, confidence=80, reason="Bom preço.", risk_flags=[])
    base.update(kw)
    return Deal(**base)
