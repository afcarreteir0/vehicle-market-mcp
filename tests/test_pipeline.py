import asyncio

import pytest

from app import pipeline, service, store
from app.models import Criteria
from app.schema import VehicleType
from tests.conftest import make_ad, make_listing, search_page


@pytest.fixture
def world(monkeypatch):
    """Replaces OLX and SMTP with fakes: ``world["ads"]`` is what OLX has, ``world["emails"]`` what was sent."""
    state = {"ads": [make_listing(link="https://olx.pt/a"), make_listing(link="https://olx.pt/b")], "emails": []}
    monkeypatch.setattr(pipeline, "find_listings", lambda c: list(state["ads"]))
    monkeypatch.setattr(pipeline, "smtp_configured", lambda: True)
    monkeypatch.setattr(
        pipeline, "send_ads_email", lambda to, ads: state["emails"].append((to, [ad.link for ad in ads]))
    )
    return state


def _run(**kw) -> int:
    sid = store.create_search(Criteria(brand="Yamaha", **kw))
    asyncio.run(pipeline.run_search(sid))
    return sid


def test_every_matching_ad_is_saved(world):
    sid = _run()
    search = store.get_search(sid)
    assert (search["status"], search["message"], search["total_results"]) == ("done", "2 ads matched your filters, 2 new", 2)
    assert [m["listing"]["link"] for m in store.get_matches(sid)] == ["https://olx.pt/a", "https://olx.pt/b"]


def test_ads_are_emailed_once(world):
    sid = _run(email="me@x.pt")
    world["ads"].insert(0, make_listing(link="https://olx.pt/new"))
    asyncio.run(pipeline.run_search(sid))
    asyncio.run(pipeline.run_search(sid))
    assert world["emails"] == [
        ("me@x.pt", ["https://olx.pt/a", "https://olx.pt/b"]),
        ("me@x.pt", ["https://olx.pt/new"]),
    ]
    assert "0 new" in store.get_search(sid)["message"]


def test_email_is_limited_to_max_results(world):
    _run(email="me@x.pt", max_results=1)
    assert world["emails"] == [("me@x.pt", ["https://olx.pt/a"])]


def test_no_email_without_address(world):
    _run()
    assert world["emails"] == []


def test_failed_email_is_reported_and_retried(world, monkeypatch):
    def boom(to, ads):
        raise RuntimeError("bad password")

    with monkeypatch.context() as m:
        m.setattr(pipeline, "send_ads_email", boom)
        sid = _run(email="me@x.pt")
    assert "email FAILED (bad password)" in store.get_search(sid)["message"]
    asyncio.run(pipeline.run_search(sid))
    assert len(world["emails"]) == 1


def test_crash_is_reported_as_error_status(monkeypatch):
    def boom(c):
        raise RuntimeError("OLX unreachable")

    monkeypatch.setattr(pipeline, "find_listings", boom)
    sid = _run()
    search = store.get_search(sid)
    assert search["status"] == "error" and "OLX unreachable" in search["message"]
    assert not pipeline.is_running(sid)


# ---------------------------------------------------------------- from saved criteria to ads
def test_find_cars(fake_olx):
    fake_olx.pages = {"/carros/bmw/lisboa/": search_page([make_ad(1), make_ad(2, price=50000)])}
    found = pipeline.find_listings(Criteria(vehicle_type="car", brand="BMW", location="Lisboa", price_max=20000, cc=2000))
    assert [(i.vehicle_type, i.price, i.fuel, i.power_hp) for i in found] == [(VehicleType.car, 15000, "diesel", 184)]


def test_searches_saved_before_cars_existed_are_motorcycle_searches(fake_olx):
    fake_olx.pages = {"/motociclos-scooters/yamaha/": search_page([make_ad(1, kind="moto")])}
    found = pipeline.find_listings(Criteria(brand="Yamaha", cc=700))
    assert [i.title for i in found] == ["Yamaha MT-07"]


def test_location_can_be_a_region_or_a_city(fake_olx, monkeypatch):
    queries = []
    monkeypatch.setattr(service, "find", lambda q: queries.append(q) or service.Found([], [], [], {}))
    pipeline.find_listings(Criteria(brand="BMW", location="Castelo Branco"))
    pipeline.find_listings(Criteria(brand="BMW", location="Cascais"))
    assert [(q.region, q.city) for q in queries] == [("Castelo Branco", None), (None, "Cascais")]


def test_misspelt_brand_is_reported_instead_of_zero_results():
    sid = store.create_search(Criteria(brand="Yamha"))
    asyncio.run(pipeline.run_search(sid))
    search = store.get_search(sid)
    assert search["status"] == "error" and "Yamaha" in search["message"]
