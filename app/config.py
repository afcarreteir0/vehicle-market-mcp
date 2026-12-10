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

# LLM: any OpenAI-compatible chat endpoint.
#  - default: HuggingFace router (uses HF_TOKEN) which picks a provider for the model
#  - local Ollama: LLM_BASE_URL=http://localhost:11434/v1  LLM_API_KEY=ollama  LLM_MODEL=qwen2.5:7b
# With no key the app falls back to a simple rule-based score.
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://router.huggingface.co/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "meta-llama/Llama-3.1-8B-Instruct").strip('"')
LLM_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("HF_TOKEN", "")
LLM_TIMEOUT_SECONDS = _int("LLM_TIMEOUT_SECONDS", 30)  # per attempt; one retry on timeout

# Email (optional). Needs SMTP_PASSWORD and a from-address; otherwise nothing is emailed.
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 587)
SMTP_USER = os.getenv("SMTP_USER") or os.getenv("SMTP_FROM_EMAIL", "")  # Gmail: login == from-address
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM_EMAIL", "") or SMTP_USER

# Scraping
SCRAPE_PAGES = _int("SCRAPE_PAGES", 3)  # search result pages per run
SCRAPE_MAX_ADS = _int("SCRAPE_MAX_ADS", 40)  # new ads opened + analysed per run
SCRAPE_DELAY_SECONDS =float(os.getenv("SCRAPE_DELAY_SECONDS", "0.5"))

# Optional automatic runs. 0 = disabled (use the "Run" button instead).
AUTO_RUN_HOURS = _int("AUTO_RUN_HOURS", 0)
