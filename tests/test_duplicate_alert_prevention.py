import pytest
from sqlalchemy.exc import IntegrityError

from app.models.entities import (
    AlertSent,
    AlertType,
    Listing,
    ListingMatch,
    SavedSearch,
    SavedSearchFrequency,
    User,
)


def test_duplicate_alert_is_rejected_by_uniqueness(db_session) -> None:
    user = User(email="dup@example.com", name="Dup")
    db_session.add(user)
    db_session.flush()

    search = SavedSearch(
        user_id=user.id,
        brand="honda",
        model=None,
        min_price=None,
        max_price=None,
        min_year=None,
        max_mileage=None,
        location_text=None,
        min_score=0,
        min_confidence=0,
        alert_frequency=SavedSearchFrequency.INSTANT,
    )
    db_session.add(search)
    db_session.flush()

    listing = Listing(
        source="olx_pt",
        external_id="DUP1",
        title="Honda",
        url="https://example.com/l1",
        brand="honda",
        model=None,
        price=1000,
        year=2010,
        mileage=10000,
        location="Porto",
        description="ok",
        raw_payload={},
    )
    db_session.add(listing)
    db_session.flush()

    match = ListingMatch(listing_id=listing.id, saved_search_id=search.id)
    db_session.add(match)
    db_session.flush()

    first = AlertSent(
        user_id=user.id,
        saved_search_id=search.id,
        listing_id=listing.id,
        listing_match_id=match.id,
        alert_type=AlertType.INSTANT,
        send_status="sent",
    )
    db_session.add(first)
    db_session.commit()

    duplicate = AlertSent(
        user_id=user.id,
        saved_search_id=search.id,
        listing_id=listing.id,
        listing_match_id=match.id,
        alert_type=AlertType.INSTANT,
        send_status="sent",
    )
    db_session.add(duplicate)
    with pytest.raises(IntegrityError):
        db_session.commit()
