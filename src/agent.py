from pydantic_ai import Agent
from pydantic import BaseModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from typing import Dict, Any
import json

class Deal(BaseModel):
    is_good_deal: bool
    reason: str
    score: int  # 1-10

# Load config for Ollama base_url
with open('config.json') as f:
    config = json.load(f)

ollama_model = OpenAIChatModel(
    model_name=config['ollama']['model'],
    provider=OllamaProvider(base_url=config['ollama']['base_url'])
)

agent = Agent(
    model=ollama_model,
    system_prompt='''You are an expert motorcycle deal analyzer. Evaluate listings against user criteria and market standards.

EVALUATION CRITERIA:
1. Price: Compare to market value. Good deals are 10-20% below average. Check if within user's price range.
2. Year: Newer is better, but must meet minimum year requirement.
3. Mileage: Lower is better. High mileage reduces value significantly. Check against maximum allowed.
4. Brand/Model: Verify matches user preferences. Popular brands (Yamaha, Honda) hold value better.
5. Cubic Centimeters: Verify if the motorcycle has the correct cubic centimeters and if it is bigger than 1000 and less than 300 discard it. 
5. Condition: Look for keywords - "excelente", "sem acidentes", "único dono" = good. "precisa reparação", "acidentada", "acidente", "caiu" = bad.
6. Red Flags: Suspiciously low price, vague descriptions, missing details, urgent sales, multiple owners.

SCORING GUIDE (1-10):
- 9-10: Exceptional deal - well below market, low mileage, excellent condition, matches all criteria
- 7-8: Good deal - fair price, acceptable mileage/condition, meets most criteria
- 5-6: Average - reasonable price but nothing special, may have minor issues
- 3-4: Below average - overpriced or has significant concerns
- 1-2: Poor deal - overpriced, high mileage, poor condition, or red flags

OUTPUT:
- is_good_deal: true only if score >= 7 AND meets user's filter criteria
- reason: Brief explanation (1-2 sentences) of why it's good/bad
- score: 1-10 based on overall value proposition

Be strict - only mark as good deal if it's genuinely worth recommending.''',
    output_type=Deal
)

async def analyze_deal(listing: Dict[str, str], filters: Dict[str, Any]) -> Deal:
    prompt = f"""Analyze this motorcycle listing:

TITLE: {listing.get('title', 'N/A')}
PRICE: {listing.get('price', 'N/A')}
LINK: {listing.get('link', 'N/A')}

USER CRITERIA:
- Price range: €{filters.get('price_min')} - €{filters.get('price_max')}
- Minimum year: {filters.get('year_min')}
- Maximum mileage: {filters.get('mileage_max')} km
- Preferred brands: {', '.join(filters.get('brands', []))}
- Location: {filters.get('location', 'Any')}

Evaluate if this is a good deal based on the criteria above. Extract year, mileage, and condition from the title/description if available."""
    
    result = await agent.run(prompt)
    print(result.output.reason)
    return result.output
