from fastapi import APIRouter, HTTPException, status

from app.core.config import get_settings
from app.tasks import (
    ingest_listings,
    match_listing,
    score_listing,
    send_daily_digest_task,
    send_instant_alerts_task,
)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def trigger_ingest() -> dict:
    settings = get_settings()
    if not settings.scraping_segment_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SCRAPING_SEGMENT_URL is not configured",
        )

    task = ingest_listings.delay()
    return {"status": "queued", "task": "ingest_listings", "task_id": task.id}


@router.post("/alerts/instant", status_code=status.HTTP_202_ACCEPTED)
def trigger_instant_alerts() -> dict:
    task = send_instant_alerts_task.delay()
    return {"status": "queued", "task": "send_instant_alerts", "task_id": task.id}


@router.post("/alerts/daily", status_code=status.HTTP_202_ACCEPTED)
def trigger_daily_digest() -> dict:
    task = send_daily_digest_task.delay()
    return {"status": "queued", "task": "send_daily_digest", "task_id": task.id}


@router.post("/score/{listing_id}", status_code=status.HTTP_202_ACCEPTED)
def trigger_score_listing(listing_id: int) -> dict:
    task = score_listing.delay(listing_id)
    return {
        "status": "queued",
        "task": "score_listing",
        "listing_id": listing_id,
        "task_id": task.id,
    }


@router.post("/match/{listing_id}", status_code=status.HTTP_202_ACCEPTED)
def trigger_match_listing(listing_id: int) -> dict:
    task = match_listing.delay(listing_id)
    return {
        "status": "queued",
        "task": "match_listing",
        "listing_id": listing_id,
        "task_id": task.id,
    }
