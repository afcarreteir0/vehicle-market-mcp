# MotAlert — motorcycle deal finder (OLX Portugal)

Save a search (brand, location, price, year, km, engine size) → the app scrapes OLX,
filters the ads, asks an LLM whether each one is a good deal, shows the best ones in a
web page, and can email you the new good deals.

**One process, no Docker, no Celery, no Redis, no Postgres.**

```
Browser (HTML + TypeScript)  ──►  FastAPI  ──►  scraper → filters → LLM → SQLite → email
```

## Quick start

```bash
# 1. Create a virtualenv and install (Windows PowerShell: venv\Scripts\activate)
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. Configure (everything is optional - see below)
cp .env.example .env              # Windows: copy .env.example .env

# 3. Run
uvicorn app.main:app --reload
```

Open <http://localhost:8000>.

## Configuration (`.env`)

| Variable | What it does |
|---|---|
| `HF_TOKEN` | HuggingFace token → enables the real LLM analysis. **Empty = rule-based fallback score** (the app still works). |
| `LLM_MODEL` | Model name. Default `meta-llama/Llama-3.1-8B-Instruct`. Must be one HuggingFace actually serves (see note). |
| `LLM_BASE_URL`, `LLM_API_KEY` | Use any OpenAI-compatible endpoint instead, e.g. local Ollama: `http://localhost:11434/v1`, key `ollama`, model `qwen2.5:7b`. |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_PASSWORD` / `SMTP_FROM_EMAIL` | Email. Gmail: `smtp.gmail.com` / `587` / an **App Password** / your address. `SMTP_USER` defaults to `SMTP_FROM_EMAIL`. |
| `AUTO_RUN_HOURS` | `0` = run only when you press **Run**. `24` = also re-run every saved search daily while the server is up. |
| `SCRAPE_PAGES`, `SCRAPE_MAX_ADS` | How many OLX result pages to read (3) and new ads to open/analyse per run (40). |
| `DB_PATH` | SQLite file (default `data/motodeals.db`). |

> **Model note:** `Qwen/Qwen2.5-7B-Instruct` is currently not served by any HuggingFace inference
> provider, so calls to it fail. Check a model before using it:
> `https://huggingface.co/api/models/<name>?expand[]=inferenceProviderMapping` must list a provider.

## How a run works (`app/pipeline.py`)

1. Read up to 3 OLX search pages for the brand/location (title, price, year, km are on the card).
2. Drop ads that already break your price/year/km filters, and ads analysed in an earlier run.
3. Open each remaining ad for the description and engine size; apply the strict filters.
4. LLM scores each ad: `is_good_deal`, `score 0-100`, `confidence 0-100`, reason (pt-PT), risk flags.
5. Save to SQLite — unique per (search, ad link), so an ad is **scored once and emailed once**.
6. An ad *qualifies* if the LLM says good deal **and** score ≥ your minimum **and** confidence ≥ your minimum.
7. If you gave an email address: send the qualifying ads that haven't been emailed yet.

## Project layout

```
app/
  main.py       FastAPI routes + serves the UI
  pipeline.py   the whole job (replaces the Celery tasks)
  scraper.py    OLX scraping; parsing is pure functions (easy to test / fix)
  filters.py    price / year / km / engine-size rules
  analysis.py   LLM call (PydanticAI) + rule-based fallback
  emailer.py    SMTP email
  store.py      SQLite (searches, results)
  models.py     Listing, Deal, Criteria
  config.py     environment settings
static/         index.html, style.css, app.ts → app.js
tests/          pytest suite (no network needed)
docs/           original idea + the old (obsolete) V1 spec
```

## API

| | |
|---|---|
| `GET /api/health` | status, which model, whether email is configured |
| `GET/POST /api/searches` | list / create a saved search |
| `GET/DELETE /api/searches/{id}` | read (with run status) / delete |
| `POST /api/searches/{id}/run` | start a run in the background (`409` if already running) |
| `GET /api/searches/{id}/results[?all=true]` | good deals, best first (`all` includes non-qualifying) |

Interactive docs: <http://localhost:8000/docs>.

## Tests

```bash
pytest -q
```

## Editing the UI

`static/app.js` is compiled from `static/app.ts` and committed, so you **don't need Node to run**.
To change the UI: `npm install` once, then `npm run build` (or `npm run watch`).

## If OLX changes its page layout

All CSS selectors are constants at the top of `app/scraper.py`
(`data-cy="l-card"`, `data-testid="ad-price"`, …). Fix them there; `tests/test_scraper.py` shows the expected HTML shape.
