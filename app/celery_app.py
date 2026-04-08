from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "moto_deals",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    beat_schedule={
        "ingest-listings-every-30-min": {
            "task": "ingest_listings",
            "schedule": 1800.0,
        },
        "daily-digest-every-24h": {
            "task": "send_daily_digest",
            "schedule": 86400.0,
        },
    },
)

celery_app.autodiscover_tasks(["app"])
