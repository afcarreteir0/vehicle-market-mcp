"""Standvirtual (cars and motorcycles).

Every page embeds its data as JSON in ``<script id="__NEXT_DATA__">``, so we read that instead of the visible HTML.

* A results page has a *summary* of 32 ads: everything we search on, but no description and one photo.
  Those ads are marked ``summary_only``; the rest is read when somebody asks for that ad (``fetch_one``).
* Standvirtual silently drops the parts of a search it doesn't understand and shows everything else
  instead. It does say which filters it applied, so we check them (``_check_applied``).
* Its brand and model names differ a little from OLX's ("VW" / "Volkswagen"). We use OLX's slugs where both
  have the same thing, so one search finds the ads of both (``_Names``).

robots.txt disallows /api/ and /ajax/: we only use the public search and ad pages.
"""

import json
import logging
import math
import re
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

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
from app.sources import http, olx
from app.sources.http import NotFound, NotListed, SourceError
from app.sources.olx import FetchResult
from app.textutil import clean_description, key, redact

logger = logging.getLogger(__name__)

NAME = "standvirtual"
LABEL = "Standvirtual"
BASE_URL = "https://www.standvirtual.com"
CATALOG_FILE = Path(__file__).with_name("standvirtual_catalog.json")
CATEGORIES = {VehicleType.car: "carros", VehicleType.motorcycle: "motos"}
CITY_RADIUS_KM = 15  # a city search is "around the city"; the exact name is checked on our side

# ---------------------------------------------------------------- Standvirtual vocabulary -> ours
FUEL = {
    "gaz": Fuel.petrol,
    "diesel": Fuel.diesel,
    "electric": Fuel.electric,
    "hibride-gaz": Fuel.hybrid,
    "hibride-diesel": Fuel.hybrid,
    "plugin-hybrid": Fuel.plugin_hybrid,
    "gpl": Fuel.lpg,
    "gnc": Fuel.cng,
    "hidrogen": Fuel.hydrogen,
}
TRANSMISSION = {
    "manual": Transmission.manual,
    "automatic": Transmission.automatic,
    "automatic-dct": Transmission.automatic_dct,
    "automatic-cvt": Transmission.automatic_cvt,
}
BODY_TYPE = olx.BODY_TYPE  # same slugs on both sites
COLOR = {"gray": "grey", "golden": "gold"}  # the others are already in our English
CONDITION = {"used": "used", "new": "new"}
SELLER_TYPE = {
    "ProfessionalSeller": SellerType.dealer,  # in results pages
    "PrivateSeller": SellerType.private,
    "PROFESSIONAL": SellerType.dealer,  # in ad pages
    "STAND": SellerType.dealer,
    "PRIVATE": SellerType.private,
}
SORT = {
    SortBy.price_asc: "filter_float_price:asc",
    SortBy.price_desc: "filter_float_price:desc",
    SortBy.mileage_asc: "filter_float_mileage:asc",
}
NEWEST = "created_at_first:desc"  # "created_at:desc" also counts ads the seller bumped

# Same structure as OLX's catalogue, plus "families": {"slug": "serie-3", ..., "models": ["316", "318", "320"...]}
CATALOG: dict[str, list[dict]] = (
    json.loads(CATALOG_FILE.read_text(encoding="utf-8")) if CATALOG_FILE.exists() else {}
)


# ---------------------------------------------------------------- names
class _Brand:
    """One brand: its name on Standvirtual, and the slugs of its models on both sides."""

    def __init__(self, ours: dict | None, theirs: dict):
        self.slug, self.name = (ours or theirs)["slug"], (ours or theirs)["name"]  # what we call it
        self.their_slug = theirs["slug"]
        known: dict[str, dict] = {}  # comparison key -> OLX's model
        for model in (ours or {}).get("models", []):
            known.setdefault(key(model["name"]), model)
            known.setdefault(key(model["slug"]), model)

        self.models: dict[str, tuple[str, str]] = {}  # their slug -> (our slug, our name)
        self.their_model: dict[str, str] = {}  # our slug -> their slug
        self.families: dict[str, list[str]] = {}  # our slug of a family -> our slugs of its models
        self.family_of: dict[str, str] = {}  # their slug of a model -> their slug of its family
        families = theirs.get("families", [])
        for model in theirs["models"] + families:
            match = known.get(key(model["name"])) or known.get(key(model["slug"])) or model
            self.models[model["slug"]] = match["slug"], match["name"]
            self.their_model.setdefault(match["slug"], model["slug"])
        self._their_families = {f["slug"] for f in families}
        for family in families:
            self.families[self.models[family["slug"]][0]] = [self.models[m][0] for m in family["models"]]
            for model in family["models"]:
                self.family_of.setdefault(model, family["slug"])

    def is_family(self, their_slug: str) -> bool:
        return their_slug in self._their_families


BRAND_ALIASES = {"vw": "volkswagen"}


def _load_names() -> dict[VehicleType, list[_Brand]]:
    names = {}
    for vehicle_type in VehicleType:
        ours: dict[str, dict] = {}
        for brand in olx.CATALOG.get(vehicle_type.value, []):
            ours.setdefault(key(brand["name"]), brand)
            ours.setdefault(key(brand["slug"]), brand)
        names[vehicle_type] = []
        for brand in CATALOG.get(vehicle_type.value, []):
            wanted = BRAND_ALIASES.get(brand["slug"], key(brand["name"]))
            names[vehicle_type].append(_Brand(ours.get(wanted) or ours.get(key(brand["slug"])), brand))
    return names


NAMES = _load_names()
_BY_OUR_SLUG = {vt: {b.slug: b for b in brands} for vt, brands in NAMES.items()}
_BY_THEIR_SLUG = {vt: {b.their_slug: b for b in brands} for vt, brands in NAMES.items()}


def brand_names(vehicle_type: VehicleType, brand_slug: str) -> _Brand | None:
    """A brand by our slug. None if Standvirtual doesn't have it."""
    return _BY_OUR_SLUG[vehicle_type].get(brand_slug)


# ---------------------------------------------------------------- parsing (pure functions)
_NEXT_DATA = re.compile(r'<script[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


def extract_props(html: str) -> dict:
    """The JSON Standvirtual embeds in the page."""
    match = _NEXT_DATA.search(html)
    if not match:
        raise SourceError(
            "Standvirtual page has no embedded data: its layout probably changed (see app/sources/standvirtual.py)"
        )
    try:
        return json.loads(match.group(1))["props"]["pageProps"]
    except (ValueError, KeyError, TypeError) as exc:
        raise SourceError(f"Standvirtual embedded data is not readable: {exc!r}") from exc


def _queries(props: dict) -> list[dict]:
    """The answers of the queries the page was made from. Their keys are meaningless, so look at what is inside."""
    found = []
    for entry in (props.get("urqlState") or {}).values():
        try:
            data = entry.get("data")
            data = json.loads(data) if isinstance(data, str) else data
        except (ValueError, AttributeError) as exc:
            raise SourceError(f"Standvirtual embedded data is not readable: {exc!r}") from exc
        if isinstance(data, dict):
            found.append(data)
    return found


def extract_query(html: str, name: str) -> dict:
    found = [data for data in _queries(extract_props(html)) if data.get(name)]
    if not found:
        raise SourceError(f"Standvirtual page has no '{name}': its layout probably changed")
    return found[0]


def _int(value: str | float | None) -> int | None:
    """'8750' / '8750.00' -> 8750. Not textutil.to_int, which is for text meant for people ('8.750 €')."""
    try:
        return round(float(value))
    except (TypeError, ValueError):
        return None


def _vehicle(vehicle_type: VehicleType, param) -> Vehicle:
    """``param(name)`` -> (value, label) of one of the ad's parameters, or (None, None)."""

    def slug(name: str) -> str | None:
        return param(name)[0] or None

    def number(name: str) -> int | None:
        return _int(slug(name))

    make, make_label = param("make")
    brand = _BY_THEIR_SLUG[vehicle_type].get(make)
    brand_slug, brand_name = (brand.slug, brand.name) if brand else (make, make_label)

    # In a family ("Série 3"), "model" is the precise model (320) and "engine_code" the family.
    model, model_label = param("model")
    if not model:
        model, model_label = param("engine_code")
    model_slug, model_name = (brand.models.get(model) if brand else None) or (model, model_label)

    cc = number("engine_capacity") or None  # 0 for electric vehicles
    month = number("first_registration_month")
    version = param("version")[1]
    color = slug("color")
    return Vehicle(
        brand=brand_name or None,
        brand_slug=brand_slug or None,
        model=model_name or None,
        model_slug=model_slug or None,
        version=redact(unescape(version)).strip() or None if version else None,
        year=number("first_registration_year"),
        registration_month=month if month and 1 <= month <= 12 else None,
        mileage_km=number("mileage"),
        condition=CONDITION.get(slug("new_used")),
        body_type=BODY_TYPE.get(slug("body_type")),
        fuel=FUEL.get(slug("fuel_type")),
        transmission=TRANSMISSION.get(slug("gearbox")),
        engine=Engine(
            displacement_cc=cc, displacement_min_cc=cc, displacement_max_cc=cc, power_hp=number("engine_power") or None
        ),
        color=COLOR.get(color, color),
        doors=slug("door_count"),
        seats=number("nr_seats"),
        origin=slug("origin") if slug("origin") in ("national", "imported") else None,
        co2_g_km=number("co2_emissions"),
    )


def _source(ad: dict) -> Source:
    return Source(name=NAME, listing_id=str(ad["id"]), url=ad["url"].split("?")[0])


def _title(ad: dict) -> str:
    return re.sub(r"\s+", " ", redact(unescape(ad["title"]))).strip()


def parse_card(edge: dict, vehicle_type: VehicleType) -> VehicleListing:
    """Convert one ad of a results page: a summary. Left out: seller name / id / links / logo."""
    ad = edge["node"]
    params = {p["key"]: (p.get("value"), p.get("displayValue")) for p in ad.get("parameters") or []}
    place = ad.get("location") or {}
    region, city = ((place.get(level) or {}).get("name") or None for level in ("region", "city"))
    amount = (ad.get("price") or {}).get("amount") or {}
    thumbnail = ad.get("thumbnail") or {}
    photo = thumbnail.get("x2") or thumbnail.get("x1")
    return VehicleListing(
        id=f"{NAME}:{ad['id']}",
        vehicle_type=vehicle_type,
        title=_title(ad),
        summary_only=True,
        vehicle=_vehicle(vehicle_type, lambda name: params.get(name, (None, None))),
        price=Price(amount=_int(amount.get("value")), currency=amount.get("currencyCode") or "EUR"),
        location=Location(region=region, region_slug=key(region) if region else None, city=city),
        seller=Seller(type=SELLER_TYPE[ad["seller"]["__typename"]]),
        media=Media(photo_count=1 if photo else 0, photos=[photo] if photo else []),
        source=_source(ad),
        dates=Dates(published_at=ad.get("createdAt"), refreshed_at=(edge.get("vas") or {}).get("bumpDate")),
    )


def parse_ad(ad: dict, vehicle_type: VehicleType) -> VehicleListing:
    """Convert the full record of an ad page.

    Deliberately left out: seller name / id / links, phone numbers, plate, VIN, coordinates.
    """
    params = ad.get("parametersDict") or {}

    def param(name: str) -> tuple[str | None, str | None]:
        values = (params.get(name) or {}).get("values") or [{}]
        return values[0].get("value"), values[0].get("label")

    place = (ad.get("seller") or {}).get("location") or {}
    region = place.get("region") or None
    price = ad.get("price") or {}
    labels = {key(label) for label in price.get("labels") or []}
    photos = [p["url"] for p in (ad.get("images") or {}).get("photos") or [] if p.get("url")]
    return VehicleListing(
        id=f"{NAME}:{ad['id']}",
        vehicle_type=vehicle_type,
        status="active" if ad.get("status", "ACTIVE") == "ACTIVE" else "removed",
        title=_title(ad),
        description=clean_description(ad.get("description") or ""),
        vehicle=_vehicle(vehicle_type, param),
        price=Price(
            amount=_int(price.get("value")),
            currency=price.get("currency") or "EUR",
            negotiable=True if "negociavel" in labels else False if "valorfixo" in labels else None,
        ),
        location=Location(
            region=region,
            region_slug=(place.get("canonicals") or {}).get("region") or (key(region) if region else None),
            city=place.get("city") or None,
        ),
        seller=Seller(type=SELLER_TYPE[ad["seller"]["type"]]),
        media=Media(photo_count=len(photos), photos=photos),
        source=_source(ad),
        dates=Dates(published_at=ad.get("originalCreatedAt") or ad.get("createdAt"), refreshed_at=ad.get("createdAt")),
    )


def _only_value(applied: dict[str, set[str]], name: str, vocabulary: dict):
    """What every ad on the page has in common, when the search was filtered on it."""
    values = {vocabulary.get(value) for value in applied.get(name, ())}
    if len(values) > 1 and vocabulary is TRANSMISSION and Transmission.manual not in values:
        return Transmission.automatic
    return values.pop() if len(values) == 1 else None


@dataclass
class SearchPage:
    listings: list[VehicleListing]
    total: int  # ads matching on Standvirtual
    pages: int
    applied: dict[str, set[str]] = field(default_factory=dict)  # filter -> values Standvirtual says it used


def parse_search_page(html: str, vehicle_type: VehicleType) -> SearchPage:
    search = extract_query(html, "advertSearch")["advertSearch"]
    try:
        edges, total = search["edges"], search["totalCount"]
        page_size = search["pageInfo"]["pageSize"] or 32
        applied: dict[str, set[str]] = {}
        for item in search["appliedFilters"]:
            applied.setdefault(item["name"], set()).add(item["canonical"])
        relaxed = (search.get("relaxation") or {}).get("applied")
    except (KeyError, TypeError, AttributeError) as exc:
        raise SourceError(f"Standvirtual results page has an unexpected structure (missing {exc})") from exc
    if relaxed:  # nothing matches, so it shows ads of a broader search
        return SearchPage([], total=0, pages=0, applied=applied)

    # Summaries don't mention these, but when the search was filtered on them we know.
    common = {
        "body_type": _only_value(applied, "filter_enum_body_type", BODY_TYPE),
        "fuel": _only_value(applied, "filter_enum_fuel_type", FUEL),
        "transmission": _only_value(applied, "filter_enum_gearbox", TRANSMISSION),
    }
    listings = []
    for edge in edges:
        try:
            listing = parse_card(edge, vehicle_type)
        except Exception as exc:  # noqa: BLE001 - one odd ad must not lose the others
            logger.warning("Skipped a Standvirtual ad: %r", exc)
            continue
        for name, value in common.items():
            if value and getattr(listing.vehicle, name) is None:
                setattr(listing.vehicle, name, value)
        listings.append(listing)
    if edges and not listings:
        raise SourceError("None of the ads on the Standvirtual page could be parsed: its data format probably changed")
    return SearchPage(listings, total=total, pages=math.ceil(total / page_size), applied=applied)


# ---------------------------------------------------------------- requests
def _slugs_for(vocabulary: dict, wanted) -> list[str]:
    return [slug for slug, value in vocabulary.items() if value is wanted]


def build_url(
    vehicle_type: VehicleType, q: SearchQuery, location: str | None = None, models: list[str] | None = None
) -> str:
    """Search URL. ``q.brand`` / ``q.model`` must already be (our) slugs.

    ``models`` is not needed: Standvirtual knows families of models.
    """
    path = [CATEGORIES[vehicle_type]]
    params: dict[str, object] = {}
    if q.brand:
        brand = brand_names(vehicle_type, q.brand)
        if brand is None:
            raise NotListed(f"A Standvirtual não tem a marca '{q.brand}'")
        path.append(brand.their_slug)
        if q.model:
            model = brand.their_model.get(q.model)
            if model is None:
                raise NotListed(f"A Standvirtual não tem o modelo '{q.model}'")
            if brand.is_family(model):  # the site calls "Série 3" an engine code, and 320 a model
                params["search[filter_enum_engine_code]"] = model
            else:
                path.append(model)
                params["search[filter_enum_engine_code]"] = brand.family_of.get(model)
    if location:
        path.append(location)
        if not q.region:
            params["search[dist]"] = CITY_RADIUS_KM

    params |= {
        "search[filter_float_price:from]": q.price_min,
        "search[filter_float_price:to]": q.price_max,
        "search[filter_float_first_registration_year:from]": q.year_min,
        "search[filter_float_first_registration_year:to]": q.year_max,
        "search[filter_float_mileage:to]": q.mileage_max,
        "search[filter_float_engine_capacity:from]": q.displacement_min,
        "search[filter_float_engine_capacity:to]": q.displacement_max,
        "search[filter_float_engine_power:from]": q.power_min,
        "search[private_business]": {SellerType.private: "private", SellerType.dealer: "business"}.get(q.seller_type),
    }
    gearboxes = _slugs_for(TRANSMISSION, q.transmission)
    if vehicle_type is VehicleType.motorcycle and q.transmission is Transmission.automatic:
        gearboxes = ["automatic-dct", "automatic-cvt"]
    for name, slugs in (
        ("fuel_type", _slugs_for(FUEL, q.fuel)),
        ("gearbox", gearboxes),
        ("body_type", _slugs_for(BODY_TYPE, q.body_type)),
    ):
        for i, slug in enumerate(slugs):
            params[f"search[filter_enum_{name}][{i}]"] = slug
    params["search[order]"] = SORT.get(q.sort, NEWEST)
    query = urlencode({k: v for k, v in params.items() if v is not None}, safe=":")
    return f"{BASE_URL}/{'/'.join(path)}?{query}"


def _check_applied(url: str, applied: dict[str, set[str]]) -> None:
    """Make sure Standvirtual used every part of the search: what it doesn't understand, it ignores."""
    parts = urlsplit(url)
    names = {name for value in applied.get("make_model_engine_code", ()) for name in value.split("|")}
    places = {value for name in ("category_id", "region_id", "subregion_id", "city_id") for value in applied.get(name, ())}
    for segment in parts.path.strip("/").split("/"):
        if segment not in names | places:
            raise NotFound(f"Standvirtual has no page for '{segment}'")
    for name, value in parse_qsl(parts.query):
        name = re.sub(r"^search\[([^\]]+)\](\[\d+\])?$", r"\1", name)
        if name in ("order", "dist", "page"):
            continue
        used = names if name == "filter_enum_engine_code" else applied.get(name, set())
        if value not in used:
            raise SourceError(f"Standvirtual ignored part of the search ({name}={value})")


def fetch(url: str, vehicle_type: VehicleType, max_pages: int) -> FetchResult:
    """Read up to ``max_pages`` result pages."""
    found: dict[str, VehicleListing] = {}
    result = FetchResult()
    page_number = 1
    while True:
        page = parse_search_page(http.get(url if page_number == 1 else f"{url}&page={page_number}"), vehicle_type)
        _check_applied(url, page.applied)
        for listing in page.listings:
            found[listing.id] = listing
        result.pages_read = page_number
        if page_number == 1:
            result.ads_on_site, result.pages_total = page.total, page.pages
        if page_number >= min(page.pages, max_pages):
            break
        page_number += 1

    result.listings = list(found.values())
    result.complete = result.pages_read >= result.pages_total
    logger.info("Standvirtual %s -> %d ads (%d/%d pages)", url, len(found), result.pages_read, result.pages_total)
    return result


def fetch_one(url: str, vehicle_type: VehicleType) -> VehicleListing:
    """Read a single ad's page. Raises NotFound when the ad is gone."""
    ad = extract_props(http.get(url)).get("advert")
    if not ad:
        raise SourceError("Standvirtual ad page has an unexpected structure (missing 'advert')")
    try:
        return parse_ad(ad, vehicle_type)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise SourceError(f"Standvirtual ad page has an unexpected structure ({exc!r})") from exc
