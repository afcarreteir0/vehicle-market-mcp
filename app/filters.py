"""Deterministic filtering of listings against the user's criteria.

Filtering happens twice in the pipeline:

1. On the search-results *card* (cheap, some fields may be missing) with
   ``strict=False``: only reject when a known value breaks a criterion.
2. After opening the full ad (all fields filled in) with ``strict=True``:
   a criterion that is set but whose listing value is unknown rejects the
   listing - we don't recommend a bike we can't verify.
"""

from app.models import Criteria, Listing


def passes_basic(listing: Listing, c: Criteria, strict: bool = True) -> bool:
    """Price / year / mileage checks."""

    def violates(value: int | None, ok) -> bool:
        if value is None:
            return strict
        return not ok(value)

    if c.price_min is not None and violates(listing.price, lambda v: v >= c.price_min):
        return False
    if c.price_max is not None and violates(listing.price, lambda v: v <= c.price_max):
        return False
    if c.year_min is not None and violates(listing.year, lambda v: v >= c.year_min):
        return False
    if c.mileage_max is not None and violates(listing.kms, lambda v: v <= c.mileage_max):
        return False
    return True


def passes_engine(listing: Listing, c: Criteria) -> bool:
    """Engine-size check. Needs the full ad (OLX shows a range, e.g. '501 - 1000 cc')."""
    if c.cc is None:
        return True
    if listing.cc_min is None:
        return False
    cc_max = listing.cc_max if listing.cc_max is not None else listing.cc_min
    return listing.cc_min <= c.cc <= cc_max


def passes_criteria(listing: Listing, c: Criteria) -> bool:
    """Full, strict check (use on fully-loaded listings)."""
    return passes_basic(listing, c, strict=True) and passes_engine(listing, c)
