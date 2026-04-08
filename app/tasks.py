from app.celery_app import celery_app
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.services.alerting import send_daily_digest, send_instant_alerts
from app.services.ingestion import ingest_olx_listings
from app.services.matching import match_listing_to_saved_searches
from app.services.scoring import score_listing_once


@celery_app.task(name="ingest_listings")
def ingest_listings() -> dict:
    settings = get_settings()
    with SessionLocal() as db:
        result = ingest_olx_listings(db, settings.scraping_segment_url)
    return result


@celery_app.task(name="score_listing")
def score_listing(listing_id: int) -> dict:
    with SessionLocal() as db:
        score = score_listing_once(db, listing_id)
        return {
            "listing_id": listing_id,
            "deal_score": score.deal_score,
            "confidence": score.confidence,
        }


@celery_app.task(name="match_listing")
def match_listing(listing_id: int) -> dict:
    with SessionLocal() as db:
        return match_listing_to_saved_searches(db, listing_id)


@celery_app.task(name="send_instant_alerts")
def send_instant_alerts_task() -> dict:
    with SessionLocal() as db:
        return send_instant_alerts(db)


@celery_app.task(name="send_daily_digest")
def send_daily_digest_task() -> dict:
    with SessionLocal() as db:
        return send_daily_digest(db)
