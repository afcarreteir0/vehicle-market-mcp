import json
import asyncio
from dotenv import load_dotenv
from src.scraper import scrape_olx
from src.agent import analyze_deal
from src.emailer import send_email

load_dotenv()  # Load .env file

def build_search_url(filters):
    # Simple OLX URL builder
    brand = filters.get('brands', [])[0] if filters.get('brands') else ''
    return f"https://www.olx.pt/autos-e-motos/motos/{brand.lower() if brand else ''}"

async def main():
    with open('config.json') as f:
        config = json.load(f)
    
    url = build_search_url(config['filters'])
    listings = scrape_olx(url)
    
    good_deals = []
    for listing in listings:
        result = await analyze_deal(listing, config['filters'])
        if result.is_good_deal and result.score >= 7:
            good_deals.append(listing)
    
    if good_deals:
        send_email(good_deals, config)
        print(f"Found {len(good_deals)} good deals!")
    else:
        print("No good deals found.")

if __name__ == '__main__':
    asyncio.run(main())
