from app.models.entities import (
    Listing,
    ListingScore,
    SavedSearch,
    SavedSearchFrequency,
    User,
)
from app.services.matching import match_listing_to_saved_searches


def test_match_listing_applies_filters_and_is_idempotent(db_session) -> None:
    user = User(email="u@example.com", name="User")
    db_session.add(user)
    db_session.flush()

    search = SavedSearch(
        user_id=user.id,
        brand="honda",
        model="cb",
        min_price=3000,
        max_price=5000,
        min_year=2015,
        max_mileage=30000,
        location_text=None,
        min_score=70,
        min_confidence=60,
        alert_frequency=SavedSearchFrequency.INSTANT,
    )
    db_session.add(search)

    listing = Listing(
        source="olx_pt",
        external_id="A1",
        title="Honda CB 500",
        url="https://example.com/listing/A1",
        brand="honda",
        model="cb",
        price=4200,
        year=2018,
        mileage=19000,
        location="Lisboa",
        description="ok",
        raw_payload={},
    )
    db_session.add(listing)
    db_session.flush()

    score = ListingScore(
        listing_id=listing.id,
        is_good_deal=True,
        deal_score=82,
        confidence=77,
        estimated_market_price_low=4500,
        estimated_market_price_high=5200,
        reasoning_summary="good",
        risk_flags=[],
        positive_flags=["price"],
        prompt_version="v1",
    )
    db_session.add(score)
    db_session.commit()

    first = match_listing_to_saved_searches(db_session, listing.id)
    second = match_listing_to_saved_searches(db_session, listing.id)

    assert first["candidate_searches"] == 1
    assert first["inserted_matches"] == 1
    assert second["inserted_matches"] == 0
