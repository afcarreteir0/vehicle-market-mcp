from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from src.scraper import Listing
from pydantic_ai.models.huggingface import HuggingFaceModel
from typing import List
from src.pydantic_markdown import to_markdown
import json
from dotenv import load_dotenv

load_dotenv()

class Deal(BaseModel):
    is_good_deal: bool
    reason: str
    score: int  # 1-10


class UserFilters(BaseModel):
    min_price: int
    max_price: int
    min_year: int
    max_mileage: int
    brands: List[str]
    location: str


# Load config for Ollama base_url
with open('config.json') as f:
    config = json.load(f)

model = HuggingFaceModel(
    model_name=config['hf']['model']
)

agent = Agent(
    model=model,
    deps_type=UserFilters,
    system_prompt='''You are an expert motorcycle deal analyzer. Evaluate listings against user criteria and market standards.

## EVALUATION CRITERIA:
1. Price: Compare to market value. Good deals are 10-20% below average. Check if within user's price range.
2. Year: Newer is better, but must meet minimum year requirement.
3. Mileage: Lower is better. High mileage reduces value significantly. Check against maximum allowed.
4. Brand/Model: Verify matches user preferences. Popular brands (Yamaha, Honda) hold value better.
5. Cubic Centimeters: Verify if the motorcycle has the correct cubic centimeters and if it is bigger than 1000 and less than 300 discard it. 
5. Condition: Look for keywords - "excelente", "sem acidentes", "único dono" = good. "precisa reparação", "acidentada", "acidente", "caiu" = bad.
6. Red Flags: Suspiciously low price, vague descriptions, missing details, urgent sales, multiple owners.

## SCORING GUIDE (1-10):
- 9-10: Exceptional deal - well below market, low mileage, excellent condition, matches all criteria
- 7-8: Good deal - fair price, acceptable mileage/condition, meets most criteria
- 5-6: Average - reasonable price but nothing special, may have minor issues
- 3-4: Below average - overpriced or has significant concerns
- 1-2: Poor deal - overpriced, high mileage, poor condition, or red flags

## **OUTPUT**:
- is_good_deal: true only if score >= 7 AND meets user's filter criteria
- reason: Brief explanation (1-2 sentences) of why it's good/bad
- score: 1-10 based on overall value proposition

Be strict - only mark as good deal if it's genuinely worth recommending.''',
    output_type=Deal
)


@agent.system_prompt
async def add_listing_prompt(ctx: RunContext[UserFilters]) -> str:
    return f"## User filters details: {to_markdown(ctx.deps)}"


async def analyze_deal(listing: Listing) -> Deal:

    filters = config["filters"]

    user_deps = UserFilters(
        min_price=filters.get("price_min"),
        max_price=filters.get("price_max"),
        min_year=filters.get("year_min"),
        max_mileage=filters.get("mileage_max"),
        brands=filters.get("brands"),
        location=filters.get("location")
    )

    listing_prompt = f"""
## LISTING DETAILS:

- Title: {listing.title}
- Price: {listing.price}
- Link: {listing.link}
- Description: {listing.description}
- CC: {listing.cilindrada}
- Kms: {listing.kms}
    """
    response = await agent.run(user_prompt=listing_prompt, deps=user_deps)
    return response.output