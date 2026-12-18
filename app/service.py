"""What the product does, independent of how it is called.

The REST API, the MCP server and the saved searches are thin layers over these functions,
so they always behave the same.

Flow of a search:  resolve names -> scrape if our copy is old -> query our database.
"""

import logging
import re
import threading
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app import catalog, config, listings
from app.schema import (
    ApiError,
    ListingResponse,
    Refresh,
    SearchMeta,
    SearchQuery,
    SearchResponse,
    SortBy,
    SourceReport,
    VehicleListing,
    VehicleType,
)
from app.sources import autopt, olx, piscapisca, standvirtual
from app.sources.http import NotFound, NotListed, SourceError
from app.textutil import fold

logger = logging.getLogger(__name__)

COMPACT_DESCRIPTION = 280
SOURCES = {source.NAME: source for source in (olx, standvirtual, piscapisca, autopt)}
TITLES_ONLY = (standvirtual, piscapisca, autopt)  # their search results have no descriptions
_scrape_locks = {name: threading.Lock() for name in SOURCES}


# ---------------------------------------------------------------- scraping
def resolve(q: SearchQuery) -> dict[VehicleType, SearchQuery]:
    """One query per vehicle type, with brand / model / region turned into slugs.

    "BMW" without a vehicle type means cars and motorcycles; "Audi" can only mean cars.
    """
    region = catalog.resolve_region(q.region).slug if q.region else None
    targets: dict[VehicleType, SearchQuery] = {}
    error: ApiError | None = None
    for vehicle_type in [q.vehicle_type] if q.vehicle_type else list(VehicleType):
        update: dict = {"vehicle_type": vehicle_type, "region": region}
        try:
            if q.brand:
                brand = catalog.resolve_brand(vehicle_type, q.brand)
                update["brand"] = brand.slug
                if q.model:
                    update["model"] = catalog.resolve_model(vehicle_type, brand, q.model).slug
        except ApiError as exc:
            if error is None or (error.code, exc.code) == ("unknown_brand", "unknown_model"):
                error = exc  # "no such model" says more than "no such brand" (from the other vehicle type)
            elif error.code == exc.code:
                error = ApiError(exc.code, f"{error.message} {exc.message}", suggestions=error.suggestions + exc.suggestions)
            continue
        targets[vehicle_type] = q.model_copy(update=update)
    if not targets:
        raise error
    return targets


def update_from_source(source, vehicle_type: VehicleType, q: SearchQuery, warnings: list[str]) -> SourceReport | None:
    """Bring our copy of this search on one site up to date (``q`` must be resolved).

    Problems become warnings rather than errors: the ads we already have, or the other sites, may still be useful.
    None = the site doesn't have that brand or model at all.
    """
    location = q.region or (re.sub(r"[^a-z0-9]+", "-", fold(q.city)).strip("-") if q.city else None)
    models = catalog.expand_model(vehicle_type, q.brand, q.model) if q.brand and q.model else []
    try:
        url = source.build_url(vehicle_type, q, location, models)
    except NotListed as exc:
        hint = f" Para o incluir, usa text='{q.model}' em vez de 'model'." if "modelo" in str(exc) else ""
        warnings.append(f"{exc}, por isso não foi pesquisado.{hint}")
        return None

    def cached() -> SourceReport | None:
        report = listings.get_fetch(url)
        if report and (q.refresh is Refresh.never or (q.refresh is Refresh.auto and listings.is_fresh(report))):
            return report.model_copy(update={"from_cache": True})
        return None

    nothing = SourceReport(source=source.NAME, vehicle_type=vehicle_type)
    if report := cached():
        return report
    if q.refresh is Refresh.never:
        return nothing

    with _scrape_locks[source.NAME]:
        if report := cached():  # another request scraped it while we waited
            return report
        try:
            try:
                result = source.fetch(url, vehicle_type, config.SCRAPE_PAGES)
            except NotFound:
                if q.region or not q.city:
                    raise
                # No page for that city: read the whole country and filter on our side.
                warnings.append(
                    f"A {source.LABEL} não tem página para a cidade '{q.city}': os resultados podem estar incompletos. Experimenta acrescentar 'region'."
                )
                whole_country = source.build_url(vehicle_type, q, None, models)
                result = source.fetch(whole_country, vehicle_type, config.SCRAPE_PAGES)
        except SourceError as exc:
            logger.warning("Refresh failed: %s", exc)
            warnings.append(f"Não foi possível ler a {source.LABEL}, por isso só inclui os anúncios que já tínhamos. {exc}")
            return nothing
        listings.upsert(result.listings)
        report = SourceReport(
            source=source.NAME,
            vehicle_type=vehicle_type,
            ads_on_site=result.ads_on_site,
            pages_read=result.pages_read,
            pages_total=result.pages_total,
            complete=result.complete,
            fetched_at=datetime.now(timezone.utc),
        )
        listings.save_fetch(url, report)
        return report


def update_from_sources(
    targets: dict[VehicleType, SearchQuery], q: SearchQuery
) -> tuple[list[SourceReport], list[str]]:
    """Read every site at the same time; within a site, one search after the other."""

    def read(source) -> tuple[list[SourceReport | None], list[str]]:
        warnings: list[str] = []
        # "Cars only" is worth saying when the caller insists; otherwise the other sites have it covered.
        wanted = {vt: target for vt, target in targets.items() if vt in source.CATEGORIES or (q.source and len(targets) == 1)}
        return [update_from_source(source, vt, target, warnings) for vt, target in wanted.items()], warnings

    sources = [SOURCES[q.source.value]] if q.source else list(SOURCES.values())
    with ThreadPoolExecutor(len(sources)) as pool:
        answers = list(pool.map(read, sources))
    reports = [report for found, _ in answers for report in found if report]
    return reports, [warning for _, warnings in answers for warning in warnings]


# ---------------------------------------------------------------- search
@dataclass
class Found:
    ids: list[str]  # in order
    sources: list[SourceReport]
    warnings: list[str]
    query: dict  # the query as understood


def _sort(rows: list[Mapping], sort: SortBy) -> list[Mapping]:
    """Ads that don't state the value being sorted on go last."""
    column = {
        SortBy.newest: "published_at",
        SortBy.price_asc: "price",
        SortBy.price_desc: "price",
        SortBy.mileage_asc: "mileage_km",
        SortBy.year_desc: "year",
    }[sort]
    descending = sort in (SortBy.newest, SortBy.price_desc, SortBy.year_desc)
    known = sorted((r for r in rows if r[column] is not None), key=lambda r: r[column], reverse=descending)
    return known + [r for r in rows if r[column] is None]


_STANDVIRTUAL_AD = re.compile(r"standvirtual\.com/.*-(ID\w+)\.html")


def _without_duplicates(rows: list[Mapping]) -> list[Mapping]:
    """Many Standvirtual ads are also posted on OLX: return those once.

    We keep OLX's copy, whose description we have read; its ``syndicated_url`` links to the original.
    """

    def ad(url: str | None) -> str | None:
        match = _STANDVIRTUAL_AD.search(url or "")
        return match and match.group(1)

    copied = {ad(row["syndicated_url"]) for row in rows} - {None}
    return [row for row in rows if ad(row["url"]) not in copied]


def find(q: SearchQuery) -> Found:
    """Every ad matching a search (``limit`` / ``offset`` are ignored)."""
    targets = resolve(q)
    sources, warnings = update_from_sources(targets, q)

    rows = [row for vehicle_type, target in targets.items() for row in listings.query(vehicle_type, target)]
    if not rows and sources and q.refresh is not Refresh.never and all(s.fetched_at is None for s in sources):
        raise ApiError("source_unavailable", " ".join(warnings), status=502)
    read = {source.source for source in sources}
    if q.text and (titles_only := [source.LABEL for source in TITLES_ONLY if source.NAME in read]):
        warnings.append(f"Na {' e na '.join(titles_only)}, 'text' só procurou nos títulos: os resultados da pesquisa não têm descrições.")
    rows = _sort(_without_duplicates(rows), q.sort)

    understood = next(iter(targets.values())) if len(targets) == 1 else q
    return Found(
        ids=[row["id"] for row in rows],
        sources=sources,
        warnings=list(dict.fromkeys(warnings)),
        query=understood.model_dump(mode="json", exclude_none=True),
    )


def search(q: SearchQuery) -> SearchResponse:
    found = find(q)
    page = found.ids[q.offset : q.offset + q.limit]
    end = q.offset + len(page)
    results = listings.get_many(page)
    if q.detail == "compact":
        for item in results:
            _compact(item)
    return SearchResponse(
        query=found.query,
        meta=SearchMeta(
            total=len(found.ids),
            returned=len(page),
            offset=q.offset,
            next_offset=end if page and end < len(found.ids) else None,
            sources=found.sources,
            warnings=found.warnings,
        ),
        results=results,
    )


def _compact(item: VehicleListing) -> None:
    if len(item.description) > COMPACT_DESCRIPTION:
        item.description = item.description[:COMPACT_DESCRIPTION].rsplit(" ", 1)[0] + "…"
        item.description_truncated = True
    item.media.photos = item.media.photos[:1]


# ---------------------------------------------------------------- one listing
def get_listing(listing_id: str, refresh: Refresh = Refresh.auto) -> ListingResponse:
    """One ad in full. Unless ``refresh`` is never, first makes sure it is still online."""
    item = listings.get(listing_id)
    if item is None:
        raise ApiError("listing_not_found", f"Não existe nenhum anúncio com o id '{listing_id}'. Encontra ids pesquisando.", status=404)

    warnings: list[str] = []
    age = datetime.now(timezone.utc) - item.dates.last_seen_at
    is_old = age > timedelta(minutes=config.CACHE_TTL_MINUTES) and item.status == "active"
    if refresh is Refresh.force or (refresh is Refresh.auto and (is_old or item.summary_only)):
        source = SOURCES[item.source.name]
        try:
            with _scrape_locks[source.NAME]:
                listings.upsert([source.fetch_one(item.source.url, item.vehicle_type)])
        except NotFound:
            listings.mark_removed(listing_id)
        except SourceError as exc:
            warnings.append(f"Não foi possível confirmar se o anúncio ainda está online. {exc}")
        item = listings.get(listing_id)

    return ListingResponse(listing=item, price_history=listings.price_history(listing_id), warnings=warnings)
