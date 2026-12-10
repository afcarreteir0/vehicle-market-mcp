You are a senior backend engineer. Build version 1 of a production-oriented backend system for a second-hand motorcycle deal finder focused on OLX Portugal listings.

## Product requirements

The system must do the following:

1. Ingest second-hand motorcycle listings from OLX Portugal on a recurring basis.
2. Normalize and store listings in PostgreSQL.
3. Deduplicate listings using source + external listing ID.
4. Score each listing once using an LLM for:

   * is_good_deal: boolean
   * deal_score: integer 0-100
   * confidence: integer 0-100
   * estimated_market_price_low: integer
   * estimated_market_price_high: integer
   * reasoning_summary: string
   * risk_flags: list[str]
   * positive_flags: list[str]
5. Store scoring results in the database.
6. Allow users to create saved searches with criteria such as:

   * brand
   * model optional
   * minimum price optional
   * maximum price optional
   * minimum year optional
   * maximum mileage optional
   * location text optional
   * minimum score
   * minimum confidence
   * alert frequency: instant or daily
7. Match scored listings against saved searches using deterministic SQL filtering, not embeddings.
8. Send email alerts through SMTP for newly matched listings.
9. Prevent duplicate alerts for the same user/search/listing combination.
10. Provide API endpoints to manage saved searches and inspect matched listings.
11. Be containerized with Docker Compose.

## Non-goals for V1

Do not build:

* mobile app
* frontend UI
* vector database
* chatbot interface
* recommendation embeddings
* advanced re-ranking models
* multi-marketplace ingestion beyond OLX
* browser automation unless absolutely necessary

## Tech constraints

Use:

* Python
* FastAPI
* Pydantic
* SQLAlchemy 2.0
* PostgreSQL
* Redis
* Celery
* SMTP for email
* httpx + BeautifulSoup or lxml for scraping

Prefer simple, maintainable code over clever abstractions.

## Architecture to implement

Create the following components:

### 1. FastAPI application

Include:

* health endpoint
* create user endpoint
* create saved search endpoint
* get saved search endpoint
* list results for saved search endpoint
* optional admin endpoints to trigger ingestion/scoring/alerting manually

### 2. PostgreSQL schema

Implement models/tables for:

* users
* saved_searches
* listings
* listing_scores
* listing_matches
* alerts_sent

Important constraints:

* listings must be unique on (source, external_id)
* listing_matches should prevent duplicate rows for the same (listing_id, saved_search_id)
* alerts_sent should support idempotent duplicate prevention

### 3. Scraper service

Implement a scraper module for OLX Portugal motorcycle listings.
Requirements:

* fetch listing pages for a configured segment such as brand/location
* parse listing cards
* normalize listing fields into a structured internal schema
* upsert into database
* if a listing is new or changed, queue it for scoring
* store raw payload JSON for debugging

Do not hardcode one user’s preferences into scraping logic.

### 4. LLM scoring service

Implement an LLM client abstraction that can call a configurable model endpoint.
Requirements:

* prompt must request strict JSON output only
* define a Pydantic schema for the score response
* validate parsed output
* retry on malformed JSON a small number of times
* persist score results
* support prompt versioning

The scoring should evaluate the intrinsic deal quality of the listing, not whether it matches one specific user.

### 5. Matching engine

Implement deterministic matching using SQL/database filters.
Match against:

* brand
* model optional
* price bounds
* mileage bound
* year bound
* location text if provided
* minimum score
* minimum confidence

When a listing matches a saved search, insert a row into listing_matches if it does not already exist.

### 6. Alerting service

Implement SMTP email sending for:

* instant alerts
* daily digests

Requirements:

* do not send duplicates
* record send status in alerts_sent
* include key listing info in email body:
  title, price, mileage, year, location, deal score, confidence, reasoning summary, URL

### 7. Celery tasks

Implement Celery tasks for:

* ingest_listings
* score_listing
* match_listing
* send_instant_alerts
* send_daily_digest

### 8. Configuration

Use environment variables for:

* database URL
* Redis URL
* SMTP credentials
* LLM endpoint/model settings
* scraping segment config
* app environment

### 9. Docker

Provide:

* Dockerfile
* docker-compose.yml
  Services:
* api
* worker
* scheduler if needed
* postgres
* redis

### 10. Tests

Add tests for:

* listing normalization
* score schema validation
* database uniqueness constraints
* matching logic
* duplicate alert prevention

## Code quality requirements

* Use typed Python throughout.
* Use clear module boundaries.
* Add docstrings where useful.
* Add logging for ingestion counts, scoring failures, and alert sending.
* Make tasks idempotent.
* Avoid overengineering.
* Keep the implementation practical and production-oriented.

## Deliverables

Generate:

1. full project structure
2. core source files
3. SQLAlchemy models
4. Pydantic schemas
5. API routes
6. Celery setup
7. example scraper implementation
8. example LLM prompt and validator
9. email service
10. docker-compose setup
11. seed/example data script
12. README with local setup and run instructions

## Important implementation notes

* Use PostgreSQL queries and indexes for filtering; do not use a vector DB.
* Score each listing once and reuse the result for all users.
* Design the code so more marketplaces can be added later via source adapters.
* Keep V1 simple and working end-to-end.

Start by generating the project folder structure and the database models, then implement the rest of the system in a coherent order.
