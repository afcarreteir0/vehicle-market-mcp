from __future__ import annotations

from dataclasses import dataclass
import re

import requests
from bs4 import BeautifulSoup


@dataclass
class OlxRawListing:
    title: str
    year: str
    price: str
    link: str
    description: str
    cc_min: str
    cc_max: str
    kms: str = ""


def get_html(url: str | None) -> BeautifulSoup | None:
    if url is None:
        return None
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        return BeautifulSoup(response.text, "html.parser")
    except requests.RequestException:
        return None


def scrape_olx(search_url: str) -> list[OlxRawListing]:
    listings: list[OlxRawListing] = []

    for page in range(1, 4):
        page_url = search_url if page == 1 else f"{search_url}?page={page}"
        soup = get_html(page_url)
        if soup is None:
            continue

        for card in soup.find_all("div", class_="css-1r93q13")[:50]:
            title_elem = card.find("h4")
            title = title_elem.text.strip() if title_elem else "N/A"

            link_elem = card.find("a")
            link = link_elem.get("href") if link_elem else None
            if not link:
                continue
            if not link.startswith("http"):
                link = f"https://www.olx.pt{link}"

            ad = get_html(link)
            if ad is None:
                continue

            price_elem = ad.find("h3", class_="css-yauxmy")
            price = price_elem.text.strip() if price_elem else "N/A"

            description_elem = ad.find("div", class_="css-fl29zg")
            description = description_elem.text.strip() if description_elem else "N/A"

            kms = ""
            cc_min = ""
            cc_max = ""
            year = ""

            for info in ad.find_all("p", class_="css-odhutu"):
                full_information = info.text.strip()
                if "Quilómetros" in full_information:
                    match = re.search(r"([\d\. ]+)", full_information)
                    if match:
                        kms = match.group(1).replace(" ", "")
                if "Cilindrada" in full_information:
                    cc_match = re.search(r"(\d+)\s*-\s*(\d+)", full_information)
                    if cc_match:
                        cc_min = cc_match.group(1).replace(" ", "")
                        cc_max = cc_match.group(2).replace(" ", "")
                    else:
                        cc_single = re.search(r"(\d+)", full_information)
                        if cc_single:
                            cc_min = cc_single.group(1).replace(" ", "")
                if "Ano" in full_information:
                    match = re.search(r"(\d{4})", full_information)
                    if match:
                        year = match.group(1).replace(" ", "")

            listings.append(
                OlxRawListing(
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

    return listings
