from ast import List
import json
import asyncio
from src.scraper import Listing
from typing import Dict, Any
from dotenv import load_dotenv
from src.scraper import scrape_olx
from src.agent import analyze_deal, Deal
from src.emailer import send_email


load_dotenv()  # Load .env file

def build_search_url(filters: Dict[str, Any]) -> str:
    # Simple OLX URL builder
    brand = filters.get('brands', [])[0] if filters.get('brands') else ''
    return f"https://www.olx.pt/carros-motos-e-barcos/motociclos-scooters/{brand.lower() if brand else ''}/lisboa/"

async def main() -> None:
    with open('config.json') as f:
        config = json.load(f)
    
    url = build_search_url(config['filters'])
    listings = scrape_olx(url)
    
    good_deals: List[Listing] = []
    results: List[Deal] = []
    for listing in listings:
        result = await analyze_deal(listing)
        if result.is_good_deal and result.score >= 7:
            good_deals.append(listing)
            results.append(result)
    
    if good_deals:
        send_email(good_deals, results, config)
        print(f"Found {len(good_deals)} good deals!")
    else:
        print("No good deals found.")

if __name__ == '__main__':
    asyncio.run(main())
