from app.models.entities import AlertSent, Listing, ListingMatch


def test_listing_has_source_external_id_unique_constraint() -> None:
    names = {constraint.name for constraint in Listing.__table__.constraints}
    assert "uq_listings_source_external_id" in names


def test_listing_match_has_uniqueness_constraint() -> None:
    names = {constraint.name for constraint in ListingMatch.__table__.constraints}
    assert "uq_listing_matches_listing_saved_search" in names


def test_alerts_sent_has_idempotency_constraint() -> None:
    names = {constraint.name for constraint in AlertSent.__table__.constraints}
    assert "uq_alerts_sent_user_search_listing_type" in names
