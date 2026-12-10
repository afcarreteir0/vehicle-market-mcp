import asyncio

import pytest

from app import pipeline, store
from app.models import Criteria
from tests.conftest import make_deal, make_listing


@pytest.fixture
def fake_world(monkeypatch):
    """Replace network / LLM / SMTP with fakes; record what happens."""
    calls = {"enrich": [], "analyze": [], "emails": []}
    cards = [
        make_listing(link="https://olx.pt/a", price=5000),
        make_listing(link="https://olx.pt/b", price=5200),
        make_listing(link="https://olx.pt/expensive", price=99999),  # fails price filter on the card
    ]

    monkeypatch.setattr(pipeline, "search_olx", lambda c: list(cards))

    def fake_enrich(listing):
        calls["enrich"].append(listing.link)
        return listing

    async def fake_analyze(listing):
        calls["analyze"].append(listing.link)
        if listing.link.endswith("/b"):
            return make_deal(score=50, is_good_deal=False)
        return make_deal(score=90)

    monkeypatch.setattr(pipeline, "enrich", fake_enrich)
    monkeypatch.setattr(pipeline, "analyze", fake_analyze)
    monkeypatch.setattr(pipeline, "smtp_configured", lambda: True)
    monkeypatch.setattr(pipeline, "send_deals_email", lambda to, deals: calls["emails"].append((to, len(deals))))
    return calls


def _create(**kw) -> int:
    return store.create_search(Criteria(brand="Yamaha", price_max=10000, **kw))


def test_full_run_saves_good_and_weak_results(fake_world):
    sid = _create()
    asyncio.run(pipeline.run_search(sid))

    search = store.get_search(sid)
    assert search["status"] == "done"
    assert "2 analysed, 1 good deals" in search["message"]
    assert fake_world["enrich"] == ["https://olx.pt/a", "https://olx.pt/b"]  # expensive one never opened
    assert len(store.get_results(sid)) == 1
    assert len(store.get_results(sid, only_qualifying=False)) == 2


def test_second_run_does_not_reanalyse_or_reemail(fake_world):
    sid = _create(email="me@x.pt")
    asyncio.run(pipeline.run_search(sid))
    asyncio.run(pipeline.run_search(sid))

    assert fake_world["analyze"].count("https://olx.pt/a") == 1  # scored once
    assert fake_world["emails"] == [("me@x.pt", 1)]  # alerted once


def test_no_email_without_address(fake_world):
    asyncio.run(pipeline.run_search(_create()))
    assert fake_world["emails"] == []


def test_llm_failing_for_every_listing_is_reported_as_error(fake_world, monkeypatch):
    async def boom(listing):
        raise RuntimeError("model not served")

    monkeypatch.setattr(pipeline, "analyze", boom)
    sid = _create()
    asyncio.run(pipeline.run_search(sid))

    search = store.get_search(sid)
    assert search["status"] == "error"
    assert "model not served" in search["message"] and "LLM_MODEL" in search["message"]
    assert store.get_results(sid, only_qualifying=False) == []  # nothing saved -> retried next run


def test_partial_llm_failure_keeps_the_rest_and_retries_failed_ones(fake_world, monkeypatch):
    async def flaky(listing):
        if listing.link.endswith("/b"):
            raise RuntimeError("timeout")
        return make_deal(score=90)

    monkeypatch.setattr(pipeline, "analyze", flaky)
    sid = _create()
    asyncio.run(pipeline.run_search(sid))

    search = store.get_search(sid)
    assert search["status"] == "done" and "1 failed" in search["message"]
    assert store.known_links(sid) == {"https://olx.pt/a"}  # /b not saved -> will be retried


def test_crash_is_reported_as_error_status(monkeypatch):
    def boom(c):
        raise RuntimeError("OLX unreachable")

    monkeypatch.setattr(pipeline, "search_olx", boom)
    sid = _create()
    asyncio.run(pipeline.run_search(sid))
    search = store.get_search(sid)
    assert search["status"] == "error" and "OLX unreachable" in search["message"]
    assert not pipeline.is_running(sid)


def test_qualifies_applies_thresholds():
    c = Criteria(brand="x", min_score=70, min_confidence=65)
    assert pipeline.qualifies(make_deal(score=70, confidence=65), c)
    assert not pipeline.qualifies(make_deal(score=69), c)
    assert not pipeline.qualifies(make_deal(confidence=64), c)
    assert not pipeline.qualifies(make_deal(is_good_deal=False), c)
