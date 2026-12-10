"""Deal analysis: ask an LLM whether a listing is a good deal.

With an API key configured (``HF_TOKEN`` or ``LLM_API_KEY``) a PydanticAI agent
calls the model through an OpenAI-compatible endpoint and returns a validated
``Deal`` (PydanticAI retries when the output is malformed). Without a key we use
a rough rule-based score so the app still works end to end.
"""

import asyncio
import logging

from app import config
from app.models import Deal, Listing

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert second-hand motorcycle deal analyzer for the Portuguese market.
Judge ONE listing on its own merits (not for a specific buyer).

Evaluate:
1. Price vs. what this model/year/mileage normally sells for.
2. Mileage: lower is better.
3. Condition keywords: "excelente", "sem acidentes", "único dono" = good;
   "precisa reparação", "acidentada", "caiu" = bad.
4. Red flags: suspiciously low price, vague description, missing details,
   urgent sale, many owners.

Output:
- is_good_deal: true only if it is genuinely worth recommending. Be strict:
  most listings are NOT good deals; a normal market-price bike is a 50-60, not a 85
- score: 0-100 overall value
- confidence: 0-100, how sure you are given the information available
- reason: 1-2 sentences in European Portuguese (pt-PT)
- deal_type: one word classifying the listing
- risk_flags: short things the buyer must check, in European Portuguese (pt-PT);
  empty list if there are none. Do not list good things as risks.
"""


def listing_to_prompt(listing: Listing) -> str:
    """Plain-text description of the listing for the LLM."""

    def fmt(value, unit: str = "") -> str:
        return f"{value}{unit}" if value is not None else "unknown"

    cc = "unknown"
    if listing.cc_min is not None:
        cc = f"{listing.cc_min}-{listing.cc_max}" if listing.cc_max != listing.cc_min else str(listing.cc_min)
    return (
        f"Title: {listing.title}\n"
        f"Price: {fmt(listing.price, ' EUR')}\n"
        f"Year: {fmt(listing.year)}\n"
        f"Mileage: {fmt(listing.kms, ' km')}\n"
        f"Engine size (cc): {cc}\n"
        f"Location: {listing.location or 'unknown'}\n"
        f"Description:\n{listing.description or '(none)'}\n"
    )


def heuristic_deal(listing: Listing) -> Deal:
    """Rough rule-based fallback used when no LLM token is configured."""
    score = 50
    risks: list[str] = []

    if listing.price is not None:
        if listing.price < 3000:
            score += 20
        elif listing.price < 5000:
            score += 10
    if listing.year is not None and listing.year < 2005:
        score -= 15
        risks.append("mota antiga")
    if listing.kms is not None:
        if listing.kms > 70000:
            score -= 20
            risks.append("quilometragem elevada")
        elif listing.kms < 20000:
            score += 10
    if len(listing.description) < 40:
        score -= 5
        risks.append("descrição vaga")

    score = max(0, min(100, score))
    return Deal(
        is_good_deal=score >= 70,
        score=score,
        confidence=40,  # low on purpose: this is not a real analysis
        reason="Pontuação estimada por regras simples (LLM não configurado: defina HF_TOKEN).",
        deal_type="heuristic",
        risk_flags=risks,
    )


_agent = None


def _get_agent():
    """Build the PydanticAI agent lazily (so importing this module stays cheap)."""
    global _agent
    if _agent is None:
        from pydantic_ai import Agent
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        provider = OpenAIProvider(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)
        _agent = Agent(
            model=OpenAIChatModel(config.LLM_MODEL, provider=provider),
            system_prompt=SYSTEM_PROMPT,
            output_type=Deal,
            retries=2,
        )
    return _agent


async def analyze(listing: Listing) -> Deal:
    """Score one listing. Raises if the LLM keeps failing (the caller decides what to do).

    Free LLM endpoints occasionally hang, so each attempt has a timeout and a
    timed-out attempt is retried once.
    """
    if not config.LLM_API_KEY:
        return heuristic_deal(listing)

    prompt = f"Evaluate this listing:\n\n{listing_to_prompt(listing)}"
    for attempt in (1, 2):
        try:
            result = await asyncio.wait_for(_get_agent().run(prompt), config.LLM_TIMEOUT_SECONDS)
            return result.output
        except asyncio.TimeoutError:
            logger.warning("LLM timed out after %ss (attempt %d)", config.LLM_TIMEOUT_SECONDS, attempt)
    raise TimeoutError(f"LLM did not answer within {config.LLM_TIMEOUT_SECONDS}s (2 attempts)")
