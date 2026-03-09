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
    score: int  # 1-10
    confidence: float # 0-1
    deal_type: str | None = None
    risk_flags: List[str] = []

# Load config for Ollama base_url
with open('config.json') as f:
    config = json.load(f)

model = HuggingFaceModel(
    model_name=config['hf']['model']
)

agent = Agent(
    model=model,
    deps_type=Listing,
    system_prompt='''You are an expert second-hand motorcycle deal analyzer. Evaluate listings against user criteria and market standards.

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
- score: 1-10 based on overall value proposition
- confidence: 0-1 
- deal_type: classify the listing in one word
- risk_flags: what the user must look into and might be a red flag

Be strict - only mark as good deal if it's genuinely worth recommending.
Scores above 8 should be rare.
Most listings should score between 4 and 7.''',
    output_type=Deal
)


@agent.system_prompt
async def add_listing_prompt(ctx: RunContext[Listing]) -> str:
    return f"## Listing details: {to_markdown(ctx.deps)}"


async def analyze_deal(listing: Listing) -> Deal:
    """Analisar a listagem com o LLM"""
    user_prompt = "Evaluate the listing above."
    response = await agent.run(user_prompt=user_prompt, deps=listing)
    return listing, response.output