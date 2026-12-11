"""A saved search, end to end: find ads -> save -> email the new ones.

A plain async function that FastAPI runs in the background.
"""

import asyncio
import logging

from app import catalog, listings, service, store
from app.emailer import send_ads_email, smtp_configured
from app.models import Criteria, Listing
from app.schema import SearchQuery, SortBy, VehicleType

logger = logging.getLogger(__name__)

_running: set[int] = set()  # search ids currently running (single process)


def is_running(search_id: int) -> bool:
    return search_id in _running


def find_listings(c: Criteria) -> list[Listing]:
    """Ads matching the criteria, newest first."""
    # cc: cars advertise the exact size (1968 for a "2000"), motorcycles a range that has to contain it.
    tolerance = 60 if c.vehicle_type is VehicleType.car else 0
    is_region = bool(c.location) and catalog.find_region(c.location) is not None
    q = SearchQuery(
        vehicle_type=c.vehicle_type,
        brand=c.brand,
        model=c.model or None,
        price_min=c.price_min,
        price_max=c.price_max,
        year_min=c.year_min,
        mileage_max=c.mileage_max,
        displacement_min=max(0, c.cc - tolerance) if c.cc else None,
        displacement_max=c.cc + tolerance if c.cc else None,
        region=c.location if is_region else None,
        city=c.location if c.location and not is_region else None,
        sort=SortBy.newest,
    )
    return [Listing.from_vehicle(item) for item in listings.get_many(service.find(q).ids)]


async def run_search(search_id: int) -> None:
    """Run one saved search end to end. Never raises: problems go into the search status."""
    if search_id in _running:
        return
    _running.add(search_id)
    try:
        message = await _run(search_id)
        store.set_status(search_id, "done", message, finished=True)
    except Exception as exc:  # noqa: BLE001 - surface any failure in the UI
        logger.exception("Search %s failed", search_id)
        store.set_status(search_id, "error", f"{type(exc).__name__}: {exc}", finished=True)
    finally:
        _running.discard(search_id)


async def _run(search_id: int) -> str:
    search = store.get_search(search_id)
    if search is None:
        raise ValueError(f"Search {search_id} not found")
    c = Criteria(**search["criteria"])

    # 1. Find the ads
    store.set_status(search_id, "running", "Reading OLX and Standvirtual…")
    found = await asyncio.to_thread(find_listings, c)

    # 2. Save them
    new = store.save_matches(search_id, found)

    # 3. Email the ones not emailed yet
    email_note = ""
    if c.email:
        pending = store.unemailed(search_id, c.max_results)
        if pending and smtp_configured():
            try:
                await asyncio.to_thread(send_ads_email, c.email, pending)
                store.mark_emailed(search_id, [item.link for item in pending])
                email_note = f", emailed {len(pending)} to {c.email}"
            except Exception as exc:  # noqa: BLE001
                logger.exception("Email failed")
                email_note = f", email FAILED ({exc})"
        elif pending:
            email_note = ", email skipped (SMTP not configured)"

    return f"{len(found)} ads matched your filters, {new} new{email_note}"
