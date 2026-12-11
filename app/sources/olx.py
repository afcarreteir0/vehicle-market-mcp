"""OLX Portugal.

Every OLX results page embeds the complete record of each ad (description, engine, fuel,
photos...) as JSON in ``window.__PRERENDERED_STATE__``. Reading that is faster and far more
reliable than the visible HTML, and there is no need to open each ad: one request = ~50 ads.

Two traps this module handles:
* When nothing matches, OLX fills the page with unrelated ads (clothes, flats...) under
  ``expansionListing``. Only ``listing.ads`` contains real matches.
* Asking for a page after the last one redirects to page 1, so we stop at ``totalPages``.

robots.txt disallows /api/ and ?q=, so we only use category pages.
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlencode

from app.schema import (
    BodyType,
    Dates,
    Engine,
    Fuel,
    Location,
    Media,
    Price,
    SearchQuery,
    Seller,
    SellerType,
    SortBy,
    Source,
    Transmission,
    Vehicle,
    VehicleListing,
    VehicleType,
)
from app.sources import http
from app.sources.http import NotListed, SourceError
from app.textutil import clean_description, redact, to_int

logger = logging.getLogger(__name__)

NAME = "olx"
LABEL = "OLX"
BASE_URL = "https://www.olx.pt"
CATALOG_FILE = Path(__file__).with_name("olx_catalog.json")
CATEGORIES = {  # vehicle type -> (OLX category id, URL path)
    VehicleType.car: (378, "/carros-motos-e-barcos/carros/"),
    VehicleType.motorcycle: (379, "/carros-motos-e-barcos/motociclos-scooters/"),
}

# ---------------------------------------------------------------- OLX vocabulary -> ours
FUEL = {
    "gasolina": Fuel.petrol,
    "diesel": Fuel.diesel,
    "electrico": Fuel.electric,
    "hibrido": Fuel.hybrid,
    "plugin-hybrid": Fuel.plugin_hybrid,
    "gpl": Fuel.lpg,
    "gnc": Fuel.cng,
    "hidrogen": Fuel.hydrogen,
}
TRANSMISSION = {
    "manual": Transmission.manual,
    "automatic": Transmission.automatic,
    "caixa-manual": Transmission.manual,
    "caixa-automatica": Transmission.automatic_dct,
    "semi-automatica": Transmission.automatic_cvt,  # sic: OLX labels this slug "sem mudanças (CVT)"
}
BODY_TYPE = {
    "city-car": BodyType.city_car,
    "mini": BodyType.small_city_car,
    "compact": BodyType.hatchback,
    "sedan": BodyType.sedan,
    "combi": BodyType.estate,
    "suv": BodyType.suv,
    "minivan": BodyType.mpv,
    "coupe": BodyType.coupe,
    "cabrio": BodyType.convertible,
    "naked": BodyType.naked,
    "supersport": BodyType.supersport,
    "sport-tourism": BodyType.sport_touring,
    "grand-tourism": BodyType.touring,
    "trail": BodyType.trail,
    "enduro-allterrain": BodyType.enduro,
    "chopper-cruiser": BodyType.cruiser,
    "scooter-above-125": BodyType.scooter,
    "scooter-up-to-125": BodyType.scooter,
    "motor-125": BodyType.motorcycle_125,
    "domestic-motorcycles": BodyType.classic_national,
    "quadricycles": BodyType.quad,
    "tricycle": BodyType.trike,
    "utilitarian": BodyType.utility,
}
COLOR = {
    "amarelo": "yellow",
    "azul": "blue",
    "bege": "beige",
    "branco": "white",
    "castanho": "brown",
    "cinzento": "grey",
    "dourado": "gold",
    "laranja": "orange",
    "prata": "silver",
    "preto": "black",
    "roxo": "purple",
    "verde": "green",
    "vermelho": "red",
    "outra": "other",
}
MOTO_DISPLACEMENT = {  # (min, max); None = open-ended
    "ate-50-cc": (0, 50),
    "51-125-cc": (51, 125),
    "126-500-cc": (126, 500),
    "501-1000-cc": (501, 1000),
    "mais-de-1000-cc": (1001, None),
}
CONDITION = {"usado": "used", "novo": "new"}
SORT = {
    SortBy.newest: "created_at:desc",
    SortBy.price_asc: "filter_float_price:asc",
    SortBy.price_desc: "filter_float_price:desc",
}

# OLX category id -> (vehicle type, brand slug, brand name)
CATALOG: dict[str, list[dict]] = (
    json.loads(CATALOG_FILE.read_text(encoding="utf-8")) if CATALOG_FILE.exists() else {}
)
_BRAND_BY_CATEGORY = {
    brand["id"]: (VehicleType(vehicle_type), brand["slug"], brand["name"])
    for vehicle_type, brands in CATALOG.items()
    for brand in brands
}
_NO_BRAND = {"other", "outra-nao-listada"}


# ---------------------------------------------------------------- parsing (pure functions)
def extract_state(html: str) -> dict:
    """The JSON OLX embeds in the page (a JSON document inside a JSON string)."""
    marker = html.find("window.__PRERENDERED_STATE__")
    start = html.find('"', marker)
    if marker < 0 or start < 0:
        raise SourceError("OLX page has no embedded data: its layout probably changed (see app/sources/olx.py)")
    try:
        text, _ = json.JSONDecoder().raw_decode(html, start)
        return json.loads(text)
    except (ValueError, TypeError) as exc:
        raise SourceError(f"OLX embedded data is not readable: {exc}") from exc


def parse_ad(ad: dict, vehicle_type: VehicleType | None = None) -> VehicleListing:
    """Convert one OLX ad record into our canonical shape.

    Deliberately left out: seller name / id / photo, contact details, plate, VIN, coordinates.
    """
    params = {p["key"]: (p.get("value"), p.get("normalizedValue")) for p in ad.get("params") or []}

    def slug(name: str) -> str | None:
        return (params.get(name) or (None, None))[1] or None

    def number(name: str) -> int | None:
        return to_int(slug(name))

    category = _BRAND_BY_CATEGORY.get((ad.get("category") or {}).get("id"))
    if category:
        vehicle_type, brand_slug, brand = category
        if brand_slug in _NO_BRAND:
            brand = brand_slug = None
    else:
        brand = brand_slug = None
    if vehicle_type is None:
        raise ValueError(f"ad {ad.get('id')} is not a car or a motorcycle")

    if vehicle_type is VehicleType.motorcycle:
        low, high = MOTO_DISPLACEMENT.get(slug("cilindrada"), (None, None))
        engine = Engine(displacement_min_cc=low, displacement_max_cc=high, power_hp=number("engine_power"))
    else:
        # OLX writes 0 for electric cars
        cc = number("engine_capacity") or None
        engine = Engine(
            displacement_cc=cc, displacement_min_cc=cc, displacement_max_cc=cc, power_hp=number("engine_power") or None
        )

    month = number("first_registration_month") or number("mes")
    regular = (ad.get("price") or {}).get("regularPrice") or {}
    place = ad.get("location") or {}
    photos = [str(url).replace(":443/", "/") for url in ad.get("photos") or []]
    # Redact in the title too: some sellers put their phone number there.
    title = redact(unescape(ad["title"]).strip())
    description = clean_description(ad.get("description") or "")
    partner = (ad.get("partner") or {}).get("code") or None

    return VehicleListing(
        id=f"{NAME}:{ad['id']}",
        vehicle_type=vehicle_type,
        status="active" if ad.get("isActive", True) else "removed",
        title=title,
        description=description,
        vehicle=Vehicle(
            brand=brand,
            brand_slug=brand_slug,
            model=(params.get("modelo") or (None,))[0] or None,
            model_slug=slug("modelo"),
            year=number("year"),
            registration_month=month if month and 1 <= month <= 12 else None,
            mileage_km=number("quilometros"),
            condition=CONDITION.get(slug("condicao")),
            body_type=BODY_TYPE.get(slug("body_type")),
            fuel=FUEL.get(slug("combustivel")),
            transmission=TRANSMISSION.get(slug("gearbox") or slug("tipo_de_caixa")),
            engine=engine,
            color=COLOR.get(slug("cor"), slug("cor")),
            doors=slug("portas"),
            seats=number("nr_seats"),
            origin=slug("origin") if slug("origin") in ("national", "imported") else None,
            co2_g_km=number("co2_emissions"),
        ),
        price=Price(
            amount=to_int(regular.get("value")),
            currency=regular.get("currencyCode") or "EUR",
            negotiable=regular.get("negotiable"),
        ),
        location=Location(
            region=place.get("regionName"), region_slug=place.get("regionNormalizedName"), city=place.get("cityName")
        ),
        seller=Seller(type=SellerType.dealer if ad.get("isBusiness") else SellerType.private),
        media=Media(photo_count=len(photos), photos=photos),
        source=Source(
            name=NAME,
            listing_id=str(ad["id"]),
            url=ad["url"].split("?")[0],
            syndicated_from=partner,
            syndicated_url=(ad.get("externalUrl") or "").split("?")[0] or None,
        ),
        dates=Dates(
            published_at=_date(ad.get("createdTime")),
            refreshed_at=_date(ad.get("lastRefreshTime")),
            expires_at=_date(ad.get("validToTime")),
        ),
    )


def _date(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value).astimezone(timezone.utc) if value else None


@dataclass
class SearchPage:
    listings: list[VehicleListing]
    total: int  # ads matching on OLX
    pages: int  # pages OLX will show us (it caps at 25)
    reachable: int  # ads within those pages


def parse_search_page(html: str, vehicle_type: VehicleType) -> SearchPage:
    state = extract_state(html)
    try:
        page = state["listing"]["listing"]
        ads = page["ads"]
    except (KeyError, TypeError) as exc:
        raise SourceError(f"OLX results page has an unexpected structure (missing {exc})") from exc

    listings = []
    for ad in ads:
        try:
            listings.append(parse_ad(ad, vehicle_type))
        except Exception as exc:  # noqa: BLE001 - one odd ad must not lose the other fifty
            logger.warning("Skipped OLX ad %s: %r", ad.get("id"), exc)
    if ads and not listings:
        raise SourceError("None of the ads on the OLX page could be parsed: its data format probably changed")
    total, reachable = page.get("visibleElements") or 0, page.get("totalElements") or 0
    return SearchPage(listings, total=total, pages=page.get("totalPages") or 0, reachable=reachable)


# ---------------------------------------------------------------- requests
def _known_models(vehicle_type: VehicleType, brand: str, models: list[str]) -> list[str]:
    """Those of ``models`` that OLX has too. Raises NotListed if it has none of them, or not the brand."""
    item = next((b for b in CATALOG[vehicle_type.value] if b["slug"] == brand), None)
    if item is None:
        raise NotListed(f"OLX does not list the brand '{brand}'")
    slugs = {m["slug"] for m in item["models"]}
    known = [m for m in models if m in slugs]
    if models and not known:
        raise NotListed(f"OLX does not list the model '{models[0]}'")
    return known


def build_url(
    vehicle_type: VehicleType, q: SearchQuery, location: str | None = None, models: list[str] | None = None
) -> str:
    """Search URL. ``q.brand`` / ``q.model`` must already be slugs.

    ``models``: what ``q.model`` stands for, when it is a family of models ("Série 3" -> 316, 318, 320...).
    """
    if q.brand:
        models = _known_models(vehicle_type, q.brand, models or ([q.model] if q.model else []))
    path = CATEGORIES[vehicle_type][1] + "".join(f"{part}/" for part in (q.brand, location) if part)

    params: dict[str, object] = {
        "search[filter_float_price:from]": q.price_min,
        "search[filter_float_price:to]": q.price_max,
        "search[filter_float_year:from]": q.year_min,
        "search[filter_float_year:to]": q.year_max,
        "search[filter_float_quilometros:to]": q.mileage_max,
        "search[private_business]": {SellerType.private: "private", SellerType.dealer: "business"}.get(q.seller_type),
        "search[order]": SORT.get(q.sort),
    }
    for i, model in enumerate(models or []):
        params[f"search[filter_enum_modelo][{i}]"] = model
    if q.fuel:
        for i, value in enumerate(k for k, v in FUEL.items() if v is q.fuel):
            params[f"search[filter_enum_combustivel][{i}]"] = value
    query = urlencode({k: v for k, v in params.items() if v is not None}, safe=":")
    return BASE_URL + path + (f"?{query}" if query else "")


@dataclass
class FetchResult:
    listings: list[VehicleListing] = field(default_factory=list)
    ads_on_site: int = 0
    pages_read: int = 0
    pages_total: int = 0
    complete: bool = False


def fetch(url: str, vehicle_type: VehicleType, max_pages: int) -> FetchResult:
    """Read up to ``max_pages`` result pages."""
    found: dict[str, VehicleListing] = {}
    result = FetchResult()
    page_number = 1
    while True:
        page_url = url if page_number == 1 else f"{url}{'&' if '?' in url else '?'}page={page_number}"
        page = parse_search_page(http.get(page_url), vehicle_type)
        for listing in page.listings:
            found[listing.id] = listing
        result.pages_read = page_number
        if page_number == 1:
            result.ads_on_site, result.pages_total = page.total, page.pages
            result.complete = page.total <= page.reachable
        if page_number >= min(page.pages, max_pages):
            break
        page_number += 1

    result.listings = list(found.values())
    result.complete = result.complete and result.pages_read >= result.pages_total
    logger.info("OLX %s -> %d ads (%d/%d pages)", url, len(found), result.pages_read, result.pages_total)
    return result


def fetch_one(url: str, vehicle_type: VehicleType) -> VehicleListing:
    """Read a single ad's page. Raises NotFound when the ad is gone."""
    state = extract_state(http.get(url))
    try:
        ad = state["ad"]["ad"]
    except (KeyError, TypeError) as exc:
        raise SourceError(f"OLX ad page has an unexpected structure (missing {exc})") from exc
    if not ad:
        raise http.NotFound(f"Ad no longer exists: {url}")
    return parse_ad(ad, vehicle_type)
