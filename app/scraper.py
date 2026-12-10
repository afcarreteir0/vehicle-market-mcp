"""OLX Portugal scraper.

Two steps, so we only open the ads we actually care about:

1. ``search_olx``  - read the search-result pages. Each card already has title,
   price, location, year and mileage.
2. ``enrich``      - open one ad to get the description and engine size.

HTML parsing lives in pure functions (``parse_search_page`` / ``parse_ad_page``)
so it can be tested without network access. If OLX changes its markup, those
two functions (and the selectors at the top) are the only things to fix.
"""

import logging
import re
import time
import unicodedata
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from app import config
from app.models import Criteria, Listing

logger = logging.getLogger(__name__)

BASE_URL = "https://www.olx.pt"
CATEGORY_PATH = "/carros-motos-e-barcos/motociclos-scooters/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; MotoDeals/1.0)"}

# --- CSS selectors (OLX's stable data-* attributes, not the generated css-xxxx classes)
CARD = '[data-cy="l-card"]'
CARD_PRICE = '[data-testid="ad-price"]'
CARD_LOCATION = '[data-testid="location-date"]'
AD_DESCRIPTION = '[data-cy="ad_description"]'
AD_PARAMS = '[data-testid="ad-parameters-container"] p'


# ---------------------------------------------------------------- helpers
def slugify(text: str) -> str:
    """'São João' -> 'sao-joao' (OLX URL style)."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def build_search_url(c: Criteria) -> str:
    """https://www.olx.pt/carros-motos-e-barcos/motociclos-scooters/<brand>/<location>/"""
    parts = [slugify(c.brand), slugify(c.location)]
    return BASE_URL + CATEGORY_PATH + "".join(p + "/" for p in parts if p)


def to_int(text: str | None) -> int | None:
    """'10.450 €' -> 10450, '20.000 km' -> 20000, anything without digits -> None."""
    if not text:
        return None
    digits = re.sub(r"[^\d]", "", text)
    return int(digits) if digits else None


def clean_link(href: str) -> str:
    """Absolute URL without tracking query string (also dedupes promoted ads)."""
    return urljoin(BASE_URL, href).split("?")[0]


# ---------------------------------------------------------------- parsing
def parse_search_page(html: str) -> list[Listing]:
    """Parse one search-results page into partial listings (no description / cc)."""
    soup = BeautifulSoup(html, "html.parser")
    listings: list[Listing] = []

    for card in soup.select(CARD):
        link_el = card.find("a", href=True)
        title_el = card.find(["h4", "h6"])
        if not link_el or not title_el:
            continue

        price_el = card.select_one(CARD_PRICE)
        price_match = re.search(r"(\d[\d.\s]*)\s*€", price_el.get_text(" ")) if price_el else None

        loc_el = card.select_one(CARD_LOCATION)
        # "Odivelas - Para o topo a 09 de dezembro" -> "Odivelas"
        location = loc_el.get_text(" ", strip=True).rsplit(" - ", 1)[0] if loc_el else ""

        # The last line of the card is "2023 - 20.000 km" (or just "2016").
        year = kms = None
        lines = [ln.strip() for ln in card.get_text("\n").split("\n") if ln.strip()]
        if lines:
            m = re.fullmatch(r"((?:19|20)\d{2})(?:\s*-\s*([\d.\s]+)\s*km)?", lines[-1])
            if m:
                year, kms = int(m.group(1)), to_int(m.group(2))

        listings.append(
            Listing(
                title=title_el.get_text(strip=True),
                link=clean_link(link_el["href"]),
                price=to_int(price_match.group(1)) if price_match else None,
                year=year,
                kms=kms,
                location=location,
            )
        )
    return listings


def parse_ad_page(html: str, listing: Listing) -> Listing:
    """Fill description, engine size (and any missing year / kms) from the full ad."""
    soup = BeautifulSoup(html, "html.parser")
    data = listing.model_dump()

    desc_el = soup.select_one(AD_DESCRIPTION)
    if desc_el:
        text = desc_el.get_text("\n", strip=True)
        data["description"] = re.sub(r"^Descrição\s*", "", text)[:2000]

    for p in soup.select(AD_PARAMS):
        text = p.get_text(" ", strip=True)
        if text.startswith("Ano:") and data["year"] is None:
            data["year"] = to_int(text)
        elif text.startswith("Quilómetros:") and data["kms"] is None:
            data["kms"] = to_int(text)
        elif text.startswith("Cilindrada:"):
            # "Cilindrada: 501 - 1000 cc" -> (501, 1000); a single number -> (n, n)
            nums = re.findall(r"\d+", text.split(":", 1)[1].replace(".", ""))
            if len(nums) >= 2:
                data["cc_min"], data["cc_max"] = int(nums[0]), int(nums[1])
            elif len(nums) == 1:
                data["cc_min"] = data["cc_max"] = int(nums[0])

    return Listing(**data)


# ---------------------------------------------------------------- network
_session = requests.Session()
_session.headers.update(HEADERS)


def _get(url: str) -> str | None:
    try:
        r = _session.get(url, timeout=15)
        r.raise_for_status()
        return r.text
    except requests.RequestException as exc:
        logger.warning("GET %s failed: %s", url, exc)
        return None


def search_olx(c: Criteria, pages: int | None = None) -> list[Listing]:
    """Read the search-result pages for the criteria's brand/location."""
    base = build_search_url(c)
    found: dict[str, Listing] = {}  # keyed by link -> de-duplicated

    for page in range(1, (pages or config.SCRAPE_PAGES) + 1):
        html = _get(base if page == 1 else f"{base}?page={page}")
        if html is None:
            break
        page_listings = parse_search_page(html)
        if not page_listings:
            break  # past the last page
        for listing in page_listings:
            found.setdefault(listing.link, listing)
        time.sleep(config.SCRAPE_DELAY_SECONDS)

    logger.info("Search %s -> %d listings", base, len(found))
    return list(found.values())


def enrich(listing: Listing) -> Listing | None:
    """Open the ad page and fill in the details. None if the ad can't be loaded."""
    html = _get(listing.link)
    time.sleep(config.SCRAPE_DELAY_SECONDS)
    return parse_ad_page(html, listing) if html else None
