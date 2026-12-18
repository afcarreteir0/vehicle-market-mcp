"""Settings, read from environment variables (and a local .env file)."""

import os

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# Where the SQLite file lives.
DB_PATH = os.getenv("DB_PATH", "data/motodeals.db")

# Scraping
SCRAPE_PAGES = _int("SCRAPE_PAGES", 3)  # result pages read per search and site (OLX ~50 ads each, Standvirtual 32, PiscaPisca 20, Auto.PT 20)
SCRAPE_DELAY_SECONDS = float(os.getenv("SCRAPE_DELAY_SECONDS", "1.0"))  # pause between requests to the same site
CACHE_TTL_MINUTES = _int("CACHE_TTL_MINUTES", 15)  # the same search is not scraped again within this time
MAX_AGE_HOURS = _int("MAX_AGE_HOURS", 24)  # ads not seen online for longer are left out of results
