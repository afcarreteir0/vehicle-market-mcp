# Moto Deals Backend (V1)

Production-oriented backend for second-hand motorcycle deal discovery focused on OLX Portugal.

## Stack

- Python + FastAPI
- SQLAlchemy 2.0 + PostgreSQL
- Redis + Celery worker/beat
- SMTP alerts
- OLX scraper using requests + BeautifulSoup

## Implemented Components

- FastAPI endpoints:
  - `GET /health`
  - `POST /users`
  - `POST /saved-searches`
  - `GET /saved-searches/{id}`
  - `GET /saved-searches/{id}/results`
  - Admin triggers:
    - `POST /admin/ingest`
    - `POST /admin/score/{listing_id}`
    - `POST /admin/match/{listing_id}`
    - `POST /admin/alerts/instant`
    - `POST /admin/alerts/daily`
- SQLAlchemy models and constraints:
  - `users`, `saved_searches`, `listings`, `listing_scores`, `listing_matches`, `alerts_sent`
  - Unique constraints for dedupe/idempotency:
    - `(source, external_id)` on listings
    - `(listing_id, saved_search_id)` on listing matches
    - `(user_id, saved_search_id, listing_id, alert_type)` on alerts sent
- Scraper ingestion service with normalization and upsert
- LLM scoring service abstraction with strict schema validation and retries
- Deterministic SQL matching engine
- SMTP alerting service with duplicate prevention
- Celery tasks:
  - `ingest_listings`
  - `score_listing`
  - `match_listing`
  - `send_instant_alerts`
  - `send_daily_digest`
- Docker + docker-compose for API/worker/scheduler/Postgres/Redis/SMTP sandbox

## Configuration

Copy `.env.example` to `.env` and adjust values:

```bash
cp .env.example .env
```

Important vars:

- `DATABASE_URL`
- `REDIS_URL`
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`
- `LLM_ENDPOINT`, `LLM_MODEL`, `LLM_API_KEY`
- `SCRAPING_SEGMENT_URL`

## Local Run (without Docker)

1. Install dependencies:

```bash
python -m pip install -r requirements.txt
```

2. Start API:

```bash
uvicorn app.main:app --reload
```

3. Start Celery worker:

```bash
celery -A app.celery_app.celery_app worker -l info
```

4. Start Celery beat scheduler:

```bash
celery -A app.celery_app.celery_app beat -l info
```

## Docker Run

```bash
docker compose up --build
```

Services:

- API: `http://localhost:8000`
- Postgres: `localhost:5432`
- Redis: `localhost:6379`
- Mailpit UI: `http://localhost:8025`

## Seed Example Data

```bash
python scripts/seed_data.py
```

## Tests

```bash
pytest -q
```
