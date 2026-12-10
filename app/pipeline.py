"""The whole job in one readable function: scrape -> filter -> analyse -> save -> email.

This replaces the old Celery tasks (ingest / score / match / alert). It is a plain
async function that FastAPI runs in the background.
"""

import asyncio
import logging

from app import config, store
from app.analysis import analyze
from app.emailer import send_deals_email, smtp_configured
from app.filters import passes_basic, passes_criteria
from app.models import Criteria, Deal, Listing
from app.scraper import enrich, search_olx

logger = logging.getLogger(__name__)

LLM_CONCURRENCY = 4
_running: set[int] = set()  # search ids currently running (single process)


def is_running(search_id: int) -> bool:
    return search_id in _running


def qualifies(deal: Deal, c: Criteria) -> bool:
    return deal.is_good_deal and deal.score >= c.min_score and deal.confidence >= c.min_confidence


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

    # 1. Scrape the search-result pages
    store.set_status(search_id, "running", "Reading OLX search pages…")
    cards = await asyncio.to_thread(search_olx, c)

    # 2. Cheap filter on card data; skip ads we already analysed in a previous run
    seen = store.known_links(search_id)
    candidates = [
        listing
        for listing in cards
        if listing.link not in seen and passes_basic(listing, c, strict=False)
    ][: config.SCRAPE_MAX_ADS]

    # 3. Open each remaining ad for description + engine size, then filter strictly
    full: list[Listing] = []
    for i, card in enumerate(candidates, 1):
        store.set_status(search_id, "running", f"Opening ads… {i}/{len(candidates)}")
        listing = await asyncio.to_thread(enrich, card)
        if listing is not None and passes_criteria(listing, c):
            full.append(listing)

    # 4. Analyse with the LLM (a few at a time)
    store.set_status(search_id, "running", f"Analysing {len(full)} listings…")
    sem = asyncio.Semaphore(LLM_CONCURRENCY)

    errors: list[str] = []

    async def score(listing: Listing) -> tuple[Listing, Deal] | None:
        async with sem:
            try:
                return listing, await analyze(listing)
            except Exception as exc:  # noqa: BLE001
                # Not saved, so the next run retries this listing.
                logger.warning("Analysis failed for %s: %r", listing.link, exc)
                errors.append(f"{type(exc).__name__}: {exc}")
                return None

    scored = [r for r in await asyncio.gather(*(score(item) for item in full)) if r]
    if full and not scored:
        # Every single call failed -> almost certainly a config problem (model, token, network).
        raise RuntimeError(
            f"LLM analysis failed for all {len(full)} listings. First error: {errors[0]}. "
            f"Check LLM_MODEL ({config.LLM_MODEL}), LLM_BASE_URL and your API key."
        )

    # 5. Save (unique per search+link: a listing is analysed once)
    good = 0
    for listing, deal in scored:
        ok = qualifies(deal, c)
        good += ok
        store.save_result(search_id, listing, deal, ok)

    # 6. Email the best deals not emailed yet
    email_note = ""
    if c.email:
        pending = store.unemailed_qualifying(search_id, c.max_results)
        if pending and smtp_configured():
            try:
                await asyncio.to_thread(send_deals_email, c.email, pending)
                store.mark_emailed(search_id, [item.link for item, _ in pending])
                email_note = f", emailed {len(pending)} to {c.email}"
            except Exception as exc:  # noqa: BLE001
                logger.exception("Email failed")
                email_note = f", email FAILED ({exc})"
        elif pending:
            email_note = ", email skipped (SMTP not configured)"

    failed_note = f" ({len(errors)} failed, will retry next run)" if errors else ""
    return (
        f"{len(cards)} listings on OLX, {len(full)} matched your filters, "
        f"{len(scored)} analysed{failed_note}, {good} good deals{email_note}"
    )
