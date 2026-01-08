from pydantic_ai import Agent
from pydantic import BaseModel

class Deal(BaseModel):
    is_good_deal: bool
    reason: str
    score: int  # 1-10

agent = Agent(
    model='ollama/gpt-oss:20b',
    system_prompt='''You are an expert motorcycle deal analyzer. Evaluate listings against user criteria and market standards.

EVALUATION CRITERIA:
1. Price: Compare to market value. Good deals are 10-20% below average. Check if within user's price range.
2. Year: Newer is better, but must meet minimum year requirement.
3. Mileage: Lower is better. High mileage reduces value significantly. Check against maximum allowed.
4. Brand/Model: Verify matches user preferences. Popular brands (Yamaha, Honda) hold value better.
5. Condition: Look for keywords - "excelente", "sem acidentes", "único dono" = good. "precisa reparação", "acidentada" = bad.
6. Red Flags: Suspiciously low price, vague descriptions, missing details, urgent sales, multiple owners.

SCORING GUIDE (1-10):
- 9-10: Exceptional deal - well below market, low mileage, excellent condition, matches all criteria
- 7-8: Good deal - fair price, acceptable mileage/condition, meets most criteria
- 5-6: Average - reasonable price but nothing special, may have minor issues
- 3-4: Below average - overpriced or has significant concerns
- 1-2: Poor deal - overpriced, high mileage, poor condition, or red flags

OUTPUT:
- is_good_deal: true only if score >= 7 AND meets user's filter criteria
- reason: Brief explanation (2-3 sentences) of why it's good/bad
- score: 1-10 based on overall value proposition

Be strict - only mark as good deal if it's genuinely worth recommending.''',
    result_type=Deal
)

async def analyze_deal(listing, filters):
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
    return result.data
