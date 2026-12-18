"""PiscaPisca (cars only).

Every page embeds its data as JSON in ``<script id="ng-state">``, so we read that instead of the visible HTML.

* A results page has a *summary* of 20 ads: everything we search on, but no description, one photo and no date.
  Those ads are marked ``summary_only``; the rest is read when somebody asks for that ad (``fetch_one``).
* A model or place PiscaPisca doesn't know is silently dropped: it shows the rest of the search instead. Each page
  does say which address it is the answer to, so we check it (``_check_applied``).
* A BMW 320 is the model "Série 3" with the version "320 d Exclusive". We use OLX's slugs where both have the same
  thing, so one search finds the ads of every site (``_Brand``).

robots.txt disallows /mgmt/, /eum/ and /cdn-cgi/: we only use the public search and ad pages.
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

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
from app.sources import http, olx, standvirtual
from app.sources.http import NotFound, NotListed, SourceError
from app.sources.olx import FetchResult
from app.textutil import clean_description, fold, key, redact, to_int

logger = logging.getLogger(__name__)

NAME = "piscapisca"
LABEL = "PiscaPisca"
BASE_URL = "https://www.piscapisca.pt"
CATALOG_FILE = Path(__file__).with_name("piscapisca_catalog.json")
CATEGORIES = {VehicleType.car: "carros"}
PLACES = {  # the only ones with pages
    "acores", "aveiro", "beja", "braga", "braganca", "castelo-branco", "coimbra", "evora", "faro", "guarda", "leiria",
    "lisboa", "madeira", "portalegre", "porto", "santarem", "setubal", "viana-do-castelo", "vila-real", "viseu",
}  # fmt: skip
_PLACE_OF_REGION = {place.replace("-", ""): place for place in PLACES}  # our slugs have no hyphens

# ---------------------------------------------------------------- PiscaPisca vocabulary -> ours
FUEL = {
    "Gasolina": Fuel.petrol,
    "Diesel": Fuel.diesel,
    "Elétrico": Fuel.electric,
    "Híbrido a gasolina": Fuel.hybrid,
    "Híbrido a diesel": Fuel.hybrid,
    "Híbrido Plug-In": Fuel.plugin_hybrid,
    "GPL": Fuel.lpg,
    "GNC": Fuel.cng,
    "Hidrogénio": Fuel.hydrogen,
}
TRANSMISSION = {"Manual": Transmission.manual, "Automática": Transmission.automatic}
# Left out because they are market segments, not shapes: "Familiar" (a Golf, but also a 2008), "Executivo",
# "Desportivo" and "Comerciais".
BODY_TYPE = {
    "Citadino": BodyType.city_car,
    "Carrinha": BodyType.estate,
    "SUV e TT": BodyType.suv,
    "Monovolume": BodyType.mpv,
    "Coupé": BodyType.coupe,
    "Cabrio": BodyType.convertible,
}
COLOR = {**olx.COLOR, "antracite": "anthracite", "outra cor": "other"}
ORIGIN = {"Nacional": "national", "Importado": "imported"}
SELLER_TYPE = {"Profissional": SellerType.dealer, "Particular": SellerType.private}
SORT = {
    SortBy.newest: "publish_at|DESC",
    SortBy.price_asc: "price|ASC",
    SortBy.price_desc: "price|DESC",
    SortBy.mileage_asc: "kms|ASC",
    SortBy.year_desc: "register_year|DESC",
}

# {"car": [{"slug": "bmw", "name": "BMW", "models": [{"slug": "serie-3", "name": "Serie 3", "versions": ["320"...]}]}]}
CATALOG: dict[str, list[dict]] = (
    json.loads(CATALOG_FILE.read_text(encoding="utf-8")) if CATALOG_FILE.exists() else {}
)


# ---------------------------------------------------------------- names
def _version_pattern(slug: str) -> str:
    """How a model of a family is written in PiscaPisca's versions: 'a-180' -> 'A 180', 'A180' or just '180'."""
    parts = slug.split("-")
    prefix = ""
    if len(parts) > 1 and parts[0].isalpha() and len(parts[0]) <= 3 and parts[1][0].isdigit():
        prefix = rf"(?:{parts.pop(0)}[\s-]*)?"
    if len(parts) > 1 and parts[-1] == "amg":
        parts.pop()
    return prefix + r"[\s-]*".join(map(re.escape, parts))


FAMILY_ALIASES = {"ml": "classem"}


class _Brand:
    """One brand: its name on PiscaPisca, and the slugs of its models on both sides."""

    def __init__(self, theirs: dict, ours: dict | None, models: dict[str, str], families: dict[str, list[str]]):
        """``models``: our slug -> our name. ``families``: our slug of a family -> our slugs of its models."""
        self.slug, self.name = (ours or theirs)["slug"], (ours or theirs)["name"]  # what we call it
        self.their_slug = theirs["slug"]
        known: dict[str, str] = {}  # comparison key -> our slug
        for slug, name in models.items():
            known.setdefault(key(name), slug)
            known.setdefault(key(slug), slug)

        self._models: dict[str, tuple[str, str]] = {}  # comparison key of their name -> (our slug, our name)
        self._members: dict[str, list[tuple[re.Pattern, str, str]]] = {}  # family -> (how it's written, slug, name)
        self._paths: dict[str, str] = {}  # our slug -> their path, e.g. "serie-3/320"
        self._by_path: dict[str, str] = {}

        # Exact names first, then "GLA" (which is "Classe GLA" elsewhere).
        their_models = sorted(theirs["models"], key=lambda m: (key(m["slug"]) not in known, len(m["slug"])))
        for model in their_models:
            their_key = key(model["slug"])
            slug = known.get(their_key) or known.get(FAMILY_ALIASES.get(their_key, "classe" + their_key)) or model["slug"]
            self._models[their_key] = slug, models.get(slug, model["name"])
        for model in their_models:
            family = self._models[key(model["slug"])][0]
            members = []
            for slug in families.get(family, []):
                pattern = _version_pattern(slug)
                members.append((re.compile(rf"{pattern}(?!\d|[.,]\d)"), slug, models.get(slug, slug)))
                pages = [v for v in model.get("versions", []) if re.fullmatch(rf"{pattern}(?:-amg)?", v)]
                if pages:
                    page = min(pages, key=lambda v: (v.endswith("amg") != slug.endswith("amg"), len(v)))
                    self._paths.setdefault(slug, f"{model['slug']}/{page}")
                    self._by_path.setdefault(f"{model['slug']}/{page}", slug)
            self._members[family] = sorted(members, key=lambda m: len(m[1]), reverse=True)  # "318 Gran Turismo" first
        for model in their_models:
            self._paths.setdefault(self._models[key(model["slug"])][0], model["slug"])
        for family, members in self._members.items():
            for _, slug, _ in members:  # no page of its own: read the family's, and keep those of this model
                self._paths.setdefault(slug, self._paths[family])
        self._names = {**models, **dict(self._models.values())}

    @property
    def models(self) -> dict[str, str]:
        """Our slug -> our name, of every model that has a page on PiscaPisca."""
        return dict(self._models.values())

    def pages(self) -> list[str]:
        return [self.their_slug, *(f"{self.their_slug}/{path}" for path in self._paths.values())]

    def path(self, model_slug: str) -> str | None:
        return self._paths.get(model_slug)

    def model(self, name: str, version: str) -> tuple[str, str]:
        """(slug, name) of an ad's model: ("Série 3", "320 d Auto") -> 320."""
        slug, our_name = self._models.get(key(name)) or (_slug(name), name)
        for pattern, member, member_name in self._members.get(slug, ()):
            if pattern.match(fold(version).strip()):
                return member, member_name
        return slug, our_name

    def member_at(self, path: str) -> tuple[str, str] | None:
        """(slug, name) of the model of a family whose ads are listed at this path."""
        slug = self._by_path.get(path)
        return (slug, self._names.get(slug, slug)) if slug else None

    def is_family(self, slug: str | None) -> bool:
        return bool(self._members.get(slug))


def _slug(name: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", fold(name)))


def _load_names() -> list[_Brand]:
    ours: dict[str, dict] = {}
    for brand in olx.CATALOG.get("car", []):
        ours.setdefault(key(brand["slug"]), brand)
        ours.setdefault(key(brand["name"]), brand)
    from_sv = {brand.slug: brand for brand in standvirtual.NAMES[VehicleType.car]}
    for brand in from_sv.values():
        item = {"slug": brand.slug, "name": brand.name, "models": []}
        ours.setdefault(key(brand.slug), item)
        ours.setdefault(key(brand.name), item)

    names = []
    for theirs in CATALOG.get("car", []):
        brand = ours.get(key(theirs["slug"]))
        sv = from_sv.get(brand["slug"]) if brand else None
        models = {m["slug"]: m["name"] for m in brand["models"]} if brand else {}
        for slug, name in sv.models.values() if sv else ():
            models.setdefault(slug, name)
        names.append(_Brand(theirs, brand, models, sv.families if sv else {}))
    return names


NAMES: dict[VehicleType, list[_Brand]] = {VehicleType.car: _load_names(), VehicleType.motorcycle: []}
_BY_OUR_SLUG = {brand.slug: brand for brand in NAMES[VehicleType.car]}
_PAGES = {""} | {page for brand in NAMES[VehicleType.car] for page in brand.pages()}
_BY_THEIR_KEY = {key(brand.their_slug): brand for brand in NAMES[VehicleType.car]}


def brand_names(vehicle_type: VehicleType, brand_slug: str) -> _Brand | None:
    """A brand by our slug. None if PiscaPisca doesn't have it."""
    return _BY_OUR_SLUG.get(brand_slug) if vehicle_type in CATEGORIES else None


# ---------------------------------------------------------------- parsing (pure functions)
_STATE = re.compile(r'<script[^>]*\bid="ng-state"[^>]*>(.*?)</script>', re.DOTALL)


def extract_state(html: str) -> dict:
    """The JSON PiscaPisca embeds in the page."""
    match = _STATE.search(html)
    if not match:
        raise SourceError(
            "PiscaPisca page has no embedded data: its layout probably changed (see app/sources/piscapisca.py)"
        )
    try:
        state = json.loads(match.group(1))
    except ValueError as exc:
        raise SourceError(f"PiscaPisca embedded data is not readable: {exc!r}") from exc
    if not isinstance(state, dict):
        raise SourceError("PiscaPisca embedded data has an unexpected structure")
    return state


def _text(value: str | None) -> str | None:
    """One line, without contact details. None when blank."""
    return re.sub(r"\s+", " ", redact(value or "")).strip() or None


def _vehicle(ad: dict, *, year, month, cc, power, color, **details) -> Vehicle:
    name, version = ad.get("brand") or "", ad.get("serie") or ""
    brand = _BY_THEIR_KEY.get(key(name))
    model = ad.get("model") or ""
    model_slug, model_name = brand.model(model, version) if brand else (_slug(model), model)
    color = fold(color or "")
    cc = to_int(cc) or None  # 0 or missing for electric cars
    return Vehicle(
        brand=brand.name if brand else name or None,
        brand_slug=brand.slug if brand else _slug(name) or None,
        model=model_name or None,
        model_slug=model_slug or None,
        version=_text(version),
        year=int(year) if year else None,
        registration_month=month if month and 1 <= month <= 12 else None,
        # "In validation" = PiscaPisca itself doesn't trust the number (43 km for 43 000), and doesn't show it.
        mileage_km=None if ad.get("kmsInValidation") else to_int(ad.get("kms")),
        body_type=BODY_TYPE.get(ad.get("vehicleType")),
        fuel=FUEL.get(ad.get("fuel")),
        transmission=TRANSMISSION.get(ad.get("transmission")),
        engine=Engine(displacement_cc=cc, displacement_min_cc=cc, displacement_max_cc=cc, power_hp=to_int(power) or None),
        color=COLOR.get(color, color) or None,
        origin=ORIGIN.get(ad.get("origin")),
        **details,
    )


def _location(place: dict | None) -> Location:
    """City: "Ramada, Odivelas" (locality, municipality), so that a search for either finds it."""
    place = place or {}
    region = _text(place.get("district"))
    parts = [_text(place.get("city")), _text(place.get("county"))]
    return Location(
        region=region,
        region_slug=key(region) if region else None,
        city=", ".join(dict.fromkeys(part for part in parts if part)) or None,
    )


def _source(ad: dict) -> Source:
    path = urlsplit(ad["link"]).path  # without tracking parameters
    if not path.startswith("/carros/"):
        raise ValueError(f"unexpected link {ad['link']!r}")
    return Source(name=NAME, listing_id=str(ad["id"]), url=BASE_URL + path)


_PHOTO_TIME = re.compile(r"-(20\d{12})\d*\.\w+$")


def _photo_time(url: str | None) -> datetime | None:
    """When a photo was uploaded, which is in its name: '...-2891cc-20260421102651721.jpg'."""
    match = _PHOTO_TIME.search(url or "")
    try:
        return datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc) if match else None
    except ValueError:
        return None


def parse_card(ad: dict) -> VehicleListing:
    """Convert one ad of a results page: a summary. Left out: seller name / links / logo, street address."""
    photo = ad.get("thumbnail") or None
    listing = VehicleListing(
        id=f"{NAME}:{ad['id']}",
        vehicle_type=VehicleType.car,
        title=_text(ad["title"]) or "",
        summary_only=True,
        vehicle=_vehicle(
            ad,
            year=ad.get("year"),
            month=ad.get("registerMonth"),
            cc=ad.get("engineDisplacementCc"),
            power=ad.get("powerHp"),
            color=ad.get("color"),
        ),
        price=Price(amount=to_int(ad["prices"]["private"]) or None),
        location=_location(ad.get("standLocation")),
        seller=Seller(type=SellerType.dealer if ad.get("stand") else SellerType.private),
        media=Media(photo_count=1 if photo else 0, photos=[photo] if photo else []),
        source=_source(ad),
    )
    # Summaries don't say when the ad was published. This is usually right to the minute, but months off when photos
    # are added later or an ad is renewed: good enough to sort by, not to state as a fact.
    listing._sort_date = _photo_time(photo)
    return listing


def parse_ad(ad: dict) -> VehicleListing:
    """Convert the full record of an ad page.

    Deliberately left out: seller name / id / links, phone numbers, WhatsApp, street address, coordinates.
    """
    photos = [p["url"] for p in ad.get("images") or [] if p.get("url") and p.get("type", "IMAGE_TYPE") == "IMAGE_TYPE"]
    notes = re.sub(r"</(?:li|ul|ol|div|tr|h\d)>", "<br>", (ad.get("notes") or "").replace("\r", ""))
    notes = re.sub(r"^\s*Anotações:\s*(?:<br\s*/?>\s*)*", "", notes)
    doors, seats = ad.get("doors"), ad.get("seatsCapacity")
    return VehicleListing(
        id=f"{NAME}:{ad['id']}",
        vehicle_type=VehicleType.car,
        title=_text(" ".join(ad.get(part) or "" for part in ("brand", "model", "serie"))) or "",
        description=clean_description(notes),
        vehicle=_vehicle(
            ad,
            year=ad.get("registerYear"),
            month=ad.get("registerMonth"),
            cc=ad.get("cylinderCapacity"),
            power=ad.get("powerCv"),
            color=(ad.get("exteriorColor") or {}).get("name"),
            doors=str(doors) if doors else None,
            seats=seats or None,
            co2_g_km=to_int(ad.get("co2Emissions")) or None,
        ),
        price=Price(amount=to_int(ad["pricePrivate"]) or None),
        location=_location((ad.get("sellerInfo") or {}).get("address")),
        seller=Seller(type=SELLER_TYPE[ad["sellerType"]]),
        media=Media(photo_count=len(photos), photos=photos),
        source=_source(ad),
        dates=Dates(published_at=ad.get("publishAt")),
    )


@dataclass
class SearchPage:
    listings: list[VehicleListing]
    total: int  # ads matching on PiscaPisca
    pages: int  # pages PiscaPisca will show us
    reachable: int  # ads within those pages (10 000 at most)
    path: str  # the search it is the answer to, e.g. "/carros/bmw/serie-3/lisboa"


def _fill_in(listing: VehicleListing, path: str, place: str | None) -> None:
    """What an ad doesn't say itself, but we know because the search was limited to it."""
    parts = path.strip("/").split("/")  # carros / bmw / serie-3 / 320 / lisboa
    if place and key(place) == key(parts[-1]) and listing.location.region is None:
        listing.location.region, listing.location.region_slug = place, key(place)
    brand = _BY_THEIR_KEY.get(key(parts[1])) if len(parts) >= 4 else None
    member = brand.member_at("/".join(parts[2:4])) if brand else None
    if member and brand.slug == listing.vehicle.brand_slug and brand.is_family(listing.vehicle.model_slug):
        listing.vehicle.model_slug, listing.vehicle.model = member


def parse_search_page(html: str) -> SearchPage:
    state = extract_state(html)
    try:
        ads, pager = state["SEARCH_VEHICLES"], state["VEHICLES_PAGINATION"]  # promoted ads are in other lists
        pages, reachable = pager["total_pages"], pager["total_elements"]
        path = urlsplit(state["SEO_META_TAGS"]["url"]).path
        place = re.search(r" - ([^-]+)$", state.get("SUFFIX_TEXT") or "")
    except (KeyError, TypeError) as exc:
        raise SourceError(f"PiscaPisca results page has an unexpected structure (missing {exc})") from exc
    total = state.get("COUNT_VEHICLES")
    if total is None:  # as opposed to 0
        raise SourceError("PiscaPisca did not understand the search")

    listings = []
    for ad in ads:
        try:
            listing = parse_card(ad)
        except Exception as exc:  # noqa: BLE001 - one odd ad must not lose the others
            logger.warning("Skipped a PiscaPisca ad: %r", exc)
            continue
        _fill_in(listing, path, place and place.group(1).strip())
        listings.append(listing)
    if ads and not listings:
        raise SourceError("None of the ads on the PiscaPisca page could be parsed: its data format probably changed")
    return SearchPage(listings, total=total, pages=pages, reachable=reachable, path=path)


# ---------------------------------------------------------------- requests
def _labels_for(vocabulary: dict, wanted) -> list[str]:
    return [label for label, value in vocabulary.items() if value is wanted]


def build_url(
    vehicle_type: VehicleType, q: SearchQuery, location: str | None = None, models: list[str] | None = None
) -> str:
    """Search URL. ``q.brand`` / ``q.model`` must already be (our) slugs.

    ``models`` is not needed: PiscaPisca knows families of models.
    """
    if vehicle_type not in CATEGORIES:
        raise NotListed("A PiscaPisca só tem carros")
    if q.body_type and q.body_type not in BODY_TYPE.values():
        raise NotListed(f"A PiscaPisca não indica quais dos seus anúncios são '{q.body_type.value}'")
    path = [CATEGORIES[vehicle_type]]
    if q.brand:
        brand = brand_names(vehicle_type, q.brand)
        if brand is None:
            raise NotListed(f"A PiscaPisca não tem a marca '{q.brand}'")
        path.append(brand.their_slug)
        if q.model:
            model = brand.path(q.model)
            if model is None:
                raise NotListed(f"A PiscaPisca não tem o modelo '{q.model}'")
            path.append(model)
    if location:
        path.append(_PLACE_OF_REGION.get(location, location))

    seller = {SellerType.private: "PRIVATE", SellerType.dealer: "PROFESSIONAL"}.get(q.seller_type)
    params: list[tuple[str, object]] = [
        ("preco-de", q.price_min),
        ("preco-ate", q.price_max),
        ("ano-de", q.year_min),
        ("ano-ate", q.year_max),
        ("km-ate", q.mileage_max),
        ("cilindrada-de", q.displacement_min),
        ("cilindrada-ate", q.displacement_max),
        ("potencia-de", q.power_min),
        ("negociar-com", seller),
        *(("combustivel", label) for label in _labels_for(FUEL, q.fuel)),
        *(("caixa", label) for label in _labels_for(TRANSMISSION, q.transmission)),
        *(("tipo-veiculo", label) for label in _labels_for(BODY_TYPE, q.body_type)),
        ("ordem", SORT[q.sort]),
    ]
    query = urlencode([(name, value) for name, value in params if value is not None], quote_via=quote)
    return f"{BASE_URL}/{'/'.join(path)}?{query}"


def _check_place(url: str) -> None:
    """Addresses made by ``build_url`` end in a page we know of, or in a place. PiscaPisca has few places, and
    doesn't always admit to ignoring the others (as in /carros/bmw/serie-3/320/estoril)."""
    path = urlsplit(url).path.removeprefix(f"/{CATEGORIES[VehicleType.car]}").strip("/")
    before, _, last = path.rpartition("/")
    if not (path in _PAGES or (last in PLACES and before in _PAGES)):
        raise NotFound(f"PiscaPisca has no page for '{last}'")


def _check_applied(url: str, applied: str) -> None:
    """Make sure PiscaPisca used every part of the address: what it doesn't know, it drops."""
    asked = urlsplit(url).path
    if asked.rstrip("/") != applied.rstrip("/"):
        raise NotFound(f"PiscaPisca has no page for '{asked}'")


def fetch(url: str, vehicle_type: VehicleType, max_pages: int) -> FetchResult:
    """Read up to ``max_pages`` result pages."""
    _check_place(url)
    found: dict[str, VehicleListing] = {}
    result = FetchResult()
    page_number = 1
    while True:
        page = parse_search_page(http.get(url if page_number == 1 else f"{url}&page={page_number}"))
        _check_applied(url, page.path)
        for listing in page.listings:
            found[listing.id] = listing
        result.pages_read = page_number
        if page_number == 1:
            result.ads_on_site, result.pages_total = page.total, page.pages
            result.complete = page.total <= page.reachable
            if page.total and not page.listings:
                raise SourceError("PiscaPisca says there are ads but shows none: its data format probably changed")
        if page_number >= min(page.pages, max_pages):
            break
        page_number += 1

    result.listings = list(found.values())
    result.complete = result.complete and result.pages_read >= result.pages_total
    logger.info("PiscaPisca %s -> %d ads (%d/%d pages)", url, len(found), result.pages_read, result.pages_total)
    return result


def fetch_one(url: str, vehicle_type: VehicleType) -> VehicleListing:
    """Read a single ad's page. Raises NotFound when the ad is gone."""
    state = extract_state(http.get(url))
    ad = state.get("VEHICLE_DETAIL")
    if not ad:
        if "SEARCH_VEHICLES" in state:  # redirected to a search
            raise NotFound(f"Ad no longer exists: {url}")
        raise SourceError("PiscaPisca ad page has an unexpected structure (missing 'VEHICLE_DETAIL')")
    try:
        listing = parse_ad(ad)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise SourceError(f"PiscaPisca ad page has an unexpected structure ({exc!r})") from exc
    if listing.source.listing_id != urlsplit(url).path.rsplit("/", 1)[-1]:
        raise SourceError(f"PiscaPisca answered with a different ad than {url}")
    return listing
