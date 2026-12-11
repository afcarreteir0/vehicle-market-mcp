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

# Email (optional). Needs SMTP_PASSWORD and a from-address; otherwise nothing is emailed.
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = os.getenv("SMTP_USER") or os.getenv("SMTP_FROM_EMAIL", "")  # Gmail: login == from-address
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM_EMAIL", "") or SMTP_USER

# Scraping
SCRAPE_PAGES = _int("SCRAPE_PAGES", 3)  # result pages read per search and site (OLX ~50 ads each, Standvirtual 32)
SCRAPE_DELAY_SECONDS = float(os.getenv("SCRAPE_DELAY_SECONDS", "1.0"))  # pause between requests to the same site
CACHE_TTL_MINUTES = _int("CACHE_TTL_MINUTES", 15)  # the same search is not scraped again within this time
MAX_AGE_HOURS = _int("MAX_AGE_HOURS", 24)  # ads not seen online for longer are left out of results

# Optional automatic runs. 0 = disabled (use the "Run" button instead).
AUTO_RUN_HOURS = _int("AUTO_RUN_HOURS", 0)
