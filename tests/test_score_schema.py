import pytest
from pydantic import ValidationError

from app.schemas.scoring import ListingScoreLLMResponse


def test_score_schema_accepts_valid_payload() -> None:
    payload = {
        "is_good_deal": True,
        "deal_score": 88,
        "confidence": 79,
        "estimated_market_price_low": 3200,
        "estimated_market_price_high": 3900,
        "reasoning_summary": "Preco abaixo do mercado.",
        "risk_flags": ["kilometragem_media"],
        "positive_flags": ["preco_competitivo"],
    }
    result = ListingScoreLLMResponse.model_validate(payload)
    assert result.deal_score == 88


def test_score_schema_rejects_invalid_range() -> None:
    payload = {
        "is_good_deal": True,
        "deal_score": 110,
        "confidence": 79,
        "estimated_market_price_low": 3200,
        "estimated_market_price_high": 3900,
        "reasoning_summary": "Preco abaixo do mercado.",
        "risk_flags": [],
        "positive_flags": [],
    }
    with pytest.raises(ValidationError):
        ListingScoreLLMResponse.model_validate(payload)
