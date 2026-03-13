import requests
from bs4 import BeautifulSoup
from typing import List
from dataclasses import dataclass
import time
import re


@dataclass
class Listing:
    title: str
    year: str
    price: str
    link: str
    description: str
    cc_min: str
    cc_max: str
    kms: str = ""


def get_html(url: str | None) -> BeautifulSoup | None:
    """
    Get the html objects via BeautifulSoup
    """
    if url is None:
        return None
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        r = requests.get(url, headers=headers, timeout=10)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        return soup
    except Exception as e:
        print(f"Error while getting the html: {e}")
        return None


def scrape_olx(search_url: str) -> List[Listing]:
    """Simple OLX scraper - returns list of listings"""
    try:
        listings = []
        for page in range(1, 4):
            page_url = search_url if page == 1 else f"{search_url}?page={page}"
            soup = get_html(page_url)
            if soup is None:
                continue
            # Iterar sobre as listagens
            for card in soup.find_all("div", class_="css-1r93q13")[:50]:
                try:
                    title_elem = card.find("h4")
                    title = title_elem.text.strip() if title_elem else "N/A"
                    link_elem = card.find("a")
                    link = link_elem.get("href") if link_elem else None
                    if not link:
                        continue
                    if not link.startswith("http"):
                        link = f"https://www.olx.pt{link}"
                    else:
                        continue

                    # Ir para dentro do anúncio
                    ad = get_html(link)
                    if ad is None:
                        continue

                    price_elem = ad.find("h3", class_="css-yauxmy")
                    price = price_elem.text.strip() if price_elem else "N/A"

                    description_elem = ad.find("div", class_="css-fl29zg")
                    description = (
                        description_elem.text.strip() if description_elem else "N/A"
                    )

                    kms = ""
                    cc_min = ""
                    cc_max = ""
                    year = ""

                    for info in ad.find_all("p", class_="css-odhutu"):
                        full_information = info.text.strip()
                        if "Quilómetros" in full_information and full_information:
                            match = re.search(r"([\d\. ]+)", full_information)
                            if match:
                                kms += match.group(1).replace(" ", "")
                        if "Cilindrada" in full_information and full_information:
                            cc_match = re.search(r"(\d+)\s*-\s*(\d+)", full_information)
                            if cc_match:
                                cc_min += cc_match.group(1).replace(" ", "")
                                cc_max += cc_match.group(2).replace(" ", "")
                            else:
                                # Single value (no dash/range)
                                cc_single = re.search(r"(\d+)", full_information)
                                if cc_single:
                                    cc_min += cc_single.group(1).replace(" ", "")
                        if "Ano" in full_information and full_information:
                            match = re.search(r"(\d{4})", full_information)
                            if match:
                                year += match.group(1).replace(" ", "")

                    listings.append(
                        Listing(
                            title=title,
                            year=year,
                            price=price,
                            link=link,
                            description=description,
                            cc_min=cc_min,
                            cc_max=cc_max,
                            kms=kms,
                        )
                    )
                except:
                    continue

        return listings
    except Exception as e:
        print(f"Scraping error: {e}")
        return []
