from pydantic_ai import Agent, RunContext
from pydantic import BaseModel, Field
from src.scraper import Listing
from pydantic_ai.models.huggingface import HuggingFaceModel
from typing import List
from src.pydantic_markdown import to_markdown
import json
from dotenv import load_dotenv

load_dotenv()


class Deal(BaseModel):
    is_good_deal: bool
    reason: str = Field(description="Brief explanation in European Portuguese (pt-PT)")
    score: int  # 1-100
    confidence: float  # 0-1
    deal_type: str | None = None
    risk_flags: List[str] = []


class RerankResult(BaseModel):
    ordered_ids: List[int] = Field(
        description="Candidate ids sorted from best to worst deal"
    )


# Load config for Ollama base_url
with open("config.json") as f:
    config = json.load(f)

model = HuggingFaceModel(model_name=config["hf"]["model"])

agent = Agent(
    model=model,
    deps_type=Listing,
    system_prompt="""You are an expert second-hand motorcycle deal analyzer. Evaluate listings against user criteria and market standards.

## Evaluate:
1. Price vs market
2. Mileage: Lower is better.
3. Condition: Look for keywords - "excelente", "sem acidentes", "único dono" = good. "precisa reparação", "acidentada", "acidente", "caiu" = bad.
4. Red Flags: Suspiciously low price, vague descriptions, missing details, urgent sales, multiple owners.

## Scoring: 

Scale: 1-10

## **OUTPUT**:
- is_good_deal: true or false
- reason: Brief explanation (1-2 sentences) of why it's good/bad
- score: 1-100 based on overall value proposition
- confidence: 0-1 
- deal_type: classify the listing in one word
- risk_flags: what the user must look into and might be a red flag

Be strict - only mark as good deal if it's genuinely worth recommending.""",
    output_type=Deal,
)

reranker = Agent(
    model=model,
    system_prompt="""You are an expert motorcycle listing reranker.

You receive already pre-filtered candidates with deal analysis.
Your job is to rank candidates from best to worst for the buyer.

Prioritize:
1. Overall value (price vs model/year/kms)
2. Lower risk and higher confidence
3. Listing quality and trustworthiness

Output only ordered candidate ids from best to worst.""",
    output_type=RerankResult,
)


@agent.system_prompt
async def add_listing_prompt(ctx: RunContext[Listing]) -> str:
    return f"## Listing details: {to_markdown(ctx.deps)}"


async def analyze_deal(listing: Listing) -> tuple[Listing, Deal]:
    """Analisar a listagem com o LLM"""
    user_prompt = "Evaluate the listing above."
    response = await agent.run(user_prompt=user_prompt, deps=listing)
    return listing, response.output


def _build_rerank_prompt(candidates: List[tuple[Listing, Deal]]) -> str:
    serialized_candidates = []
    for idx, (listing, deal) in enumerate(candidates):
        serialized_candidates.append(
            {
                "id": idx,
                "title": listing.title,
                "price": listing.price,
                "year": listing.year,
                "kms": listing.kms,
                "cc_min": listing.cc_min,
                "cc_max": listing.cc_max,
                "description": listing.description[:700],
                "score": deal.score,
                "confidence": deal.confidence,
                "deal_type": deal.deal_type,
                "reason": deal.reason,
                "risk_flags": deal.risk_flags,
            }
        )

    return (
        "Rank these candidates from best to worst. Return ordered ids only.\n\n"
        f"Candidates:\n{json.dumps(serialized_candidates, ensure_ascii=False)}"
    )


async def rerank_deals(
    candidates: List[tuple[Listing, Deal]], top_k: int
) -> List[tuple[Listing, Deal]]:
    if not candidates:
        return []

    if len(candidates) == 1:
        return candidates[:top_k]

    try:
        prompt = _build_rerank_prompt(candidates)
        response = await reranker.run(user_prompt=prompt)
        ordered_ids = response.output.ordered_ids

        seen = set()
        valid_ids = []

        for candidate_id in ordered_ids:
            if 0 <= candidate_id < len(candidates) and candidate_id not in seen:
                valid_ids.append(candidate_id)
                seen.add(candidate_id)

        for idx in range(len(candidates)):
            if idx not in seen:
                valid_ids.append(idx)

        reranked = [candidates[idx] for idx in valid_ids]
        return reranked[:top_k]
    except Exception:
        fallback = sorted(candidates, key=lambda x: x[1].score, reverse=True)
        return fallback[:top_k]
