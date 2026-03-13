from ast import List
import json
import asyncio
from src.scraper import Listing
from typing import Dict, Any
from dotenv import load_dotenv
from src.scraper import scrape_olx
from src.agent import analyze_deal, Deal
from src.emailer import send_email
from src.filtering import passes_user_criteria


load_dotenv()  # Load .env file

with open("config.json") as f:
    config = json.load(f)


def build_search_url(filters: Dict[str, Any]) -> str:
    # Simple OLX URL builder
    brand = filters.get("brands", []) if filters.get("brands") else ""
    return f"https://www.olx.pt/carros-motos-e-barcos/motociclos-scooters/{brand.lower() if brand else ''}/lisboa/"


async def main() -> None:

    url = build_search_url(config["filters"])
    listings = scrape_olx(url)

    print(len(listings))

    # Filtrar as listagens
    filtered_listings = [l for l in listings if passes_user_criteria(l)]

    # Paralelizar as chamadas ao modelo
    tasks = [analyze_deal(listing) for listing in filtered_listings]
    pairs = await asyncio.gather(*tasks)
    # Fazer o rank das listagens
    ranked = sorted(pairs, key=lambda x: x[1].score, reverse=True)

    good_deals: List[Listing] = []
    results: List[Deal] = []

    for listing, result in ranked:
        if result.is_good_deal and result.score >= 70 and result.confidence >= 0.65:
            good_deals.append(listing)
            results.append(result)

    if good_deals:
        # Se existirem mais de 10, cortar apenas para 10
        if len(good_deals) > 10:
            good_deals = good_deals[:10]
            results = results[:10]
        send_email(good_deals, results, config)
        print(f"Found {len(good_deals)} good deals!")
    else:
        print("No good deals found.")


if __name__ == "__main__":
    asyncio.run(main())
