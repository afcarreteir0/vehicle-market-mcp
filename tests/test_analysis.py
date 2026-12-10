import asyncio

import pytest
from pydantic import ValidationError

from app import analysis, config
from app.models import Deal
from tests.conftest import make_listing


def test_deal_schema_accepts_valid_and_rejects_out_of_range():
    Deal(is_good_deal=True, score=90, confidence=70, reason="ok")
    with pytest.raises(ValidationError):
        Deal(is_good_deal=True, score=101, confidence=70, reason="ok")
    with pytest.raises(ValidationError):
        Deal(is_good_deal=True, score=50, confidence=-1, reason="ok")
    with pytest.raises(ValidationError):
        Deal(is_good_deal=True, score=50, confidence=50)  # reason missing


def test_prompt_contains_listing_facts():
    prompt = analysis.listing_to_prompt(make_listing(price=4200, kms=None))
    assert "4200 EUR" in prompt and "Mileage: unknown" in prompt and "Yamaha MT-07" in prompt


def test_heuristic_penalises_old_high_mileage_bikes():
    old = analysis.heuristic_deal(make_listing(year=1998, kms=120000, price=4000, description=""))
    new = analysis.heuristic_deal(make_listing(year=2020, kms=10000, price=4000))
    assert old.score < new.score
    assert "quilometragem elevada" in old.risk_flags


def test_analyze_uses_heuristic_without_token(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    deal = asyncio.run(analysis.analyze(make_listing()))
    assert deal.deal_type == "heuristic"


def test_hanging_llm_times_out_and_is_retried_once(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "key")
    monkeypatch.setattr(config, "LLM_TIMEOUT_SECONDS", 0.05)
    calls = {"n": 0}

    class HangingAgent:
        async def run(self, prompt):
            calls["n"] += 1
            await asyncio.sleep(5)

    monkeypatch.setattr(analysis, "_get_agent", lambda: HangingAgent())
    with pytest.raises(TimeoutError):
        asyncio.run(analysis.analyze(make_listing()))
    assert calls["n"] == 2


def test_timeout_then_success(monkeypatch):
    monkeypatch.setattr(config, "LLM_API_KEY", "key")
    monkeypatch.setattr(config, "LLM_TIMEOUT_SECONDS", 0.05)
    calls = {"n": 0}

    class Result:
        output = Deal(is_good_deal=True, score=80, confidence=70, reason="ok")

    class FlakyAgent:
        async def run(self, prompt):
            calls["n"] += 1
            if calls["n"] == 1:
                await asyncio.sleep(5)
            return Result()

    monkeypatch.setattr(analysis, "_get_agent", lambda: FlakyAgent())
    assert asyncio.run(analysis.analyze(make_listing())).score == 80
