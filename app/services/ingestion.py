from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.entities import Listing
from app.schemas.listing import ListingIn
from app.sources.olx_scraper import scrape_olx

logger = logging.getLogger(__name__)

EXTERNAL_ID_PATTERN = re.compile(r"ID([A-Za-z0-9]+)")
NUMERIC_PATTERN = re.compile(r"(\d+)")


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    digits = "".join(NUMERIC_PATTERN.findall(value))
    return int(digits) if digits else None


def _extract_external_id(url: str) -> str | None:
    match = EXTERNAL_ID_PATTERN.search(url)
    if match:
        return match.group(1)
    return None


def _extract_brand_model(title: str) -> tuple[str, str | None]:
    words = [w for w in title.split() if w]
    brand = words[0].lower() if words else "unknown"
    model = words[1].lower() if len(words) > 1 else None
    return brand, model


def normalize_scraped_listing(raw_listing) -> ListingIn | None:
    url = raw_listing.link.strip()
    external_id = _extract_external_id(url)
    if not external_id:
        return None

    title = raw_listing.title.strip() or "Sem titulo"
    brand, model = _extract_brand_model(title)
    normalized = ListingIn(
        external_id=external_id,
        title=title,
        url=url,
        brand=brand,
        model=model,
        price=_parse_int(raw_listing.price),
        year=_parse_int(raw_listing.year),
        mileage=_parse_int(raw_listing.kms),
        description=raw_listing.description.strip()
        if raw_listing.description
        else None,
        raw_payload=asdict(raw_listing),
    )
    return normalized


def _listing_fingerprint(listing: ListingIn) -> str:
    signature = "|".join(
        [
            listing.title,
            str(listing.price),
            str(listing.year),
            str(listing.mileage),
            listing.description or "",
        ]
    )
    return hashlib.sha256(signature.encode("utf-8")).hexdigest()


def ingest_olx_listings(db: Session, search_url: str) -> dict[str, int | list[int]]:
    scraped_listings = scrape_olx(search_url)
    processed = 0
    inserted = 0
    updated = 0
    skipped = 0
    listings_to_score: list[int] = []

    for raw_listing in scraped_listings:
        normalized = normalize_scraped_listing(raw_listing)
        if normalized is None:
            skipped += 1
            continue

        processed += 1
        existing_stmt = select(Listing).where(
            Listing.source == normalized.source,
            Listing.external_id == normalized.external_id,
        )
        existing = db.execute(existing_stmt).scalar_one_or_none()
        fingerprint = _listing_fingerprint(normalized)

        insert_stmt = insert(Listing).values(
            source=normalized.source,
            external_id=normalized.external_id,
            title=normalized.title,
            url=normalized.url,
            brand=normalized.brand,
            model=normalized.model,
            price=normalized.price,
            year=normalized.year,
            mileage=normalized.mileage,
            location=normalized.location,
            description=normalized.description,
            raw_payload={**normalized.raw_payload, "fingerprint": fingerprint},
        )
        upsert_stmt = insert_stmt.on_conflict_do_update(
            index_elements=["source", "external_id"],
            set_={
                "title": normalized.title,
                "url": normalized.url,
                "brand": normalized.brand,
                "model": normalized.model,
                "price": normalized.price,
                "year": normalized.year,
                "mileage": normalized.mileage,
                "location": normalized.location,
                "description": normalized.description,
                "raw_payload": {**normalized.raw_payload, "fingerprint": fingerprint},
            },
        ).returning(Listing.id)
        listing_id = db.execute(upsert_stmt).scalar_one()

        if existing is None:
            inserted += 1
            listings_to_score.append(listing_id)
            continue

        previous_fingerprint = None
        if existing.raw_payload:
            previous_fingerprint = existing.raw_payload.get("fingerprint")

        if previous_fingerprint != fingerprint:
            updated += 1
            listings_to_score.append(listing_id)

    db.commit()
    logger.info(
        "Ingestion finished processed=%s inserted=%s updated=%s skipped=%s to_score=%s",
        processed,
        inserted,
        updated,
        skipped,
        len(listings_to_score),
    )
    return {
        "processed": processed,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "to_score": listings_to_score,
    }
