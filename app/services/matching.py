from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import Listing, ListingMatch, ListingScore, SavedSearch


def match_listing_to_saved_searches(db: Session, listing_id: int) -> dict[str, int]:
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise ValueError(f"Listing {listing_id} not found")

    score = db.execute(
        select(ListingScore).where(ListingScore.listing_id == listing_id)
    ).scalar_one_or_none()
    if score is None:
        return {
            "listing_id": listing_id,
            "candidate_searches": 0,
            "inserted_matches": 0,
        }

    filters = [
        SavedSearch.is_active.is_(True),
        func.lower(SavedSearch.brand) == listing.brand.lower(),
    ]

    if listing.model:
        filters.append(or_compatible_model(listing.model))

    if listing.price is not None:
        filters.append(
            SavedSearch.min_price.is_(None) | (SavedSearch.min_price <= listing.price)
        )
        filters.append(
            SavedSearch.max_price.is_(None) | (SavedSearch.max_price >= listing.price)
        )

    if listing.year is not None:
        filters.append(
            SavedSearch.min_year.is_(None) | (SavedSearch.min_year <= listing.year)
        )

    if listing.mileage is not None:
        filters.append(
            SavedSearch.max_mileage.is_(None)
            | (SavedSearch.max_mileage >= listing.mileage)
        )

    filters.append(SavedSearch.min_score <= score.deal_score)
    filters.append(SavedSearch.min_confidence <= score.confidence)

    if listing.location:
        filters.append(
            SavedSearch.location_text.is_(None)
            | func.lower(listing.location).contains(
                func.lower(SavedSearch.location_text)
            )
        )

    stmt = select(SavedSearch.id).where(*filters)
    candidate_search_ids = [row[0] for row in db.execute(stmt).all()]

    inserted = 0
    for saved_search_id in candidate_search_ids:
        exists_stmt = select(ListingMatch.id).where(
            ListingMatch.listing_id == listing_id,
            ListingMatch.saved_search_id == saved_search_id,
        )
        exists = db.execute(exists_stmt).scalar_one_or_none()
        if exists is None:
            db.add(ListingMatch(listing_id=listing_id, saved_search_id=saved_search_id))
            inserted += 1

    db.commit()
    return {
        "listing_id": listing_id,
        "candidate_searches": len(candidate_search_ids),
        "inserted_matches": inserted,
    }


def or_compatible_model(listing_model: str):
    return SavedSearch.model.is_(None) | (
        func.lower(SavedSearch.model) == listing_model.lower()
    )
