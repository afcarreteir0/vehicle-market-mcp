from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from pydantic_ai import Agent
from pydantic_ai.models.huggingface import HuggingFaceModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Listing, ListingScore
from app.schemas.scoring import ListingScoreLLMResponse

logger = logging.getLogger(__name__)


@dataclass
class LLMScoringClient:
    endpoint: str
    model: str
    api_key: str | None = None
    timeout_seconds: float = 30.0
    _agent: Agent[None, ListingScoreLLMResponse] | None = field(
        default=None, init=False, repr=False
    )

    def _get_agent(self) -> Agent[None, ListingScoreLLMResponse]:
        if self._agent is None:
            self._agent = Agent(
                model=HuggingFaceModel(model_name=self.model),
                system_prompt=(
                    "You are evaluating whether a second-hand motorcycle listing is a good deal. "
                    "Return a structured assessment using the required output fields."
                ),
                output_type=ListingScoreLLMResponse,
            )
        return self._agent

    def _build_prompt(self, listing: Listing) -> str:
        listing_payload = {
            "title": listing.title,
            "description": listing.description,
            "brand": listing.brand,
            "model": listing.model,
            "price": listing.price,
            "year": listing.year,
            "mileage": listing.mileage,
            "location": listing.location,
            "url": listing.url,
        }
        return (
            "You are evaluating whether a second-hand motorcycle listing is a good deal. "
            "Reply with strict JSON only, no markdown, no extra text. "
            "Use this exact schema keys and types: "
            "{"
            '"is_good_deal": boolean, '
            '"deal_score": integer 0-100, '
            '"confidence": integer 0-100, '
            '"estimated_market_price_low": integer, '
            '"estimated_market_price_high": integer, '
            '"reasoning_summary": string, '
            '"risk_flags": array of strings, '
            '"positive_flags": array of strings'
            "}. "
            f"Listing: {json.dumps(listing_payload, ensure_ascii=True)}"
        )

    def _extract_json(self, content: str) -> dict:
        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("No JSON object found in model output")
        return json.loads(content[start : end + 1])

    def score(self, listing: Listing, retries: int = 2) -> ListingScoreLLMResponse:
        if not self.model:
            return self._heuristic_score(listing)

        prompt = self._build_prompt(listing)
        last_error: Exception | None = None

        agent = self._get_agent()
        for attempt in range(0, retries + 1):
            try:
                response = agent.run_sync(user_prompt=prompt)
                return response.output
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Scoring attempt %s failed for listing_id=%s",
                    attempt + 1,
                    listing.id,
                )

        raise RuntimeError(f"Could not score listing {listing.id}: {last_error}")

    def _heuristic_score(self, listing: Listing) -> ListingScoreLLMResponse:
        price = listing.price or 0
        base_score = 50
        if price and price < 3000:
            base_score = 85
        elif price and price < 5000:
            base_score = 70

        if listing.year and listing.year < 2005:
            base_score -= 15
        if listing.mileage and listing.mileage > 70000:
            base_score -= 20

        base_score = max(0, min(100, base_score))
        confidence = 60 if listing.description else 45
        estimated_low = int(price * 0.95) if price else 0
        estimated_high = int(price * 1.2) if price else 0
        return ListingScoreLLMResponse(
            is_good_deal=base_score >= 70,
            deal_score=base_score,
            confidence=confidence,
            estimated_market_price_low=estimated_low,
            estimated_market_price_high=estimated_high,
            reasoning_summary="Heuristic score used because LLM endpoint is not configured.",
            risk_flags=["limited_data"] if not listing.description else [],
            positive_flags=["low_price"] if price and price < 3000 else [],
        )


def score_listing_once(
    db: Session, listing_id: int, prompt_version: str = "v1"
) -> ListingScore:
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise ValueError(f"Listing {listing_id} not found")

    existing = db.execute(
        select(ListingScore).where(ListingScore.listing_id == listing_id)
    ).scalar_one_or_none()
    if existing:
        return existing

    settings = get_settings()
    client = LLMScoringClient(
        endpoint=settings.llm_endpoint,
        model=settings.llm_model,
        api_key=settings.llm_api_key,
    )
    result = client.score(listing)

    score = ListingScore(
        listing_id=listing_id,
        is_good_deal=result.is_good_deal,
        deal_score=result.deal_score,
        confidence=result.confidence,
        estimated_market_price_low=result.estimated_market_price_low,
        estimated_market_price_high=result.estimated_market_price_high,
        reasoning_summary=result.reasoning_summary,
        risk_flags=result.risk_flags,
        positive_flags=result.positive_flags,
        prompt_version=prompt_version,
    )
    db.add(score)
    db.commit()
    db.refresh(score)
    return score
