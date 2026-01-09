import requests
from bs4 import BeautifulSoup
from typing import List, Dict
import time

def scrape_olx(search_url: str) -> List[Dict[str, str]]:
    """Simple OLX scraper - returns list of listings"""
    headers = {'User-Agent': 'Mozilla/5.0'}
    try:
        r = requests.get(search_url, headers=headers, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, 'html.parser')
        
        listings = []
        for item in soup.find_all('div', class_='css-1sw7q4x')[:20]:  # Limit to 20
            try:
                title = item.find('h6').text.strip() if item.find('h6') else 'N/A'
                price = item.find('p', class_='css-10b0gli').text.strip() if item.find('p', class_='css-10b0gli') else 'N/A'
                link = item.find('a')['href'] if item.find('a') else ''
                if link and not link.startswith('http'):
                    link = 'https://www.olx.pt' + link
                listings.append({'title': title, 'price': price, 'link': link})
            except:
                continue
        time.sleep(1)  # Rate limiting
        return listings
    except Exception as e:
        print(f"Scraping error: {e}")
        return []
