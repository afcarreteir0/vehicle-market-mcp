"""Auto.PT (cars and motorcycles).

What the site gives us, and what it doesn't:

* A results page has 20 ad *cards*: title, price, fuel, gearbox, year, km, hp, city and the seller's kind. No
  description, one photo, no date (only "Há 4 min"). Those ads are marked ``summary_only``; the rest is read when
  somebody asks for that ad (``fetch_one``). An ad page embeds a schema.org ``Vehicle`` and lists every spec.
* Only the *path* narrows a search: ``/carros-usados/<brand>/<model>/<fuel or district>``. Price, year, mileage and
  sorting are done by a script on the page (a POST we don't make), so those filters, and the order, are applied by
  us to the ads we read. ``fetch`` therefore reads the first pages of the path: the newest ads, which is what
  ``SourceReport.complete`` / ``ads_on_site`` show.
* A path it doesn't understand is silently answered with a wider one (``/bmw/320/diesel/porto`` is
  ``/bmw/320/diesel``). Each page names the address it is the answer to, so we check it (``_check_applied``).
* Its models are "320", "A 180", "308 SW", where we have families ("Série 3"): ``_Brand`` maps them to our slugs.

robots.txt only disallows account / favourite widgets and the ``/historico`` pages: we read the public search and
ad pages. Seller names, addresses, phone numbers and e-mails are dropped when parsing.
"""

import json
import logging
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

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

NAME = "autopt"
LABEL = "Auto.PT"
BASE_URL = "https://www.auto.pt"
CATALOG_FILE = Path(__file__).with_name("autopt_catalog.json")
CATEGORIES = {VehicleType.car: "carros-usados", VehicleType.motorcycle: "motas-usadas"}
_TYPE_OF_PATH = {path: vehicle_type for vehicle_type, path in CATEGORIES.items()}
PAGE_SIZE = 20
DISTRICTS = {  # their path -> display name
    "aveiro": "Aveiro", "beja": "Beja", "braga": "Braga", "braganca": "Bragança", "castelo-branco": "Castelo Branco",
    "coimbra": "Coimbra", "evora": "Évora", "faro": "Faro", "guarda": "Guarda", "leiria": "Leiria", "lisboa": "Lisboa",
    "portalegre": "Portalegre", "porto": "Porto", "santarem": "Santarém", "setubal": "Setúbal",
    "viana-do-castelo": "Viana do Castelo", "vila-real": "Vila Real", "viseu": "Viseu", "madeira": "Madeira",
    "acores": "Açores",
}  # fmt: skip
_DISTRICT_OF_REGION = {slug.replace("-", ""): slug for slug in DISTRICTS}  # our slugs have no hyphens

# ---------------------------------------------------------------- Auto.PT vocabulary -> ours
FUEL = {
    "diesel": Fuel.diesel,
    "gasolina": Fuel.petrol,
    "eletrico": Fuel.electric,
    "hibrido": Fuel.hybrid,
    "hibrido plug-in": Fuel.plugin_hybrid,
    "gpl": Fuel.lpg,
    "gnc": Fuel.cng,
    "hidrogenio": Fuel.hydrogen,
}
FUEL_PATH = {  # only cars: for motorcycles the fuel is filtered on our side
    Fuel.diesel: "diesel",
    Fuel.petrol: "gasolina",
    Fuel.electric: "electrico",
    Fuel.hybrid: "hibrido",
    Fuel.plugin_hybrid: "hibrido-plug-in",
    Fuel.lpg: "gpl",
}
TRANSMISSION = {"manual": Transmission.manual, "automatica": Transmission.automatic}
# Left out: "SUV/Monovolume" and "Utilitário/Sedan" are two shapes in one label.
BODY_TYPE = {
    "citadino": BodyType.city_car,
    "carrinha": BodyType.estate,
    "coupe": BodyType.coupe,
    "cabrio": BodyType.convertible,
    "descapotavel": BodyType.convertible,
    "chooper/cruiser": BodyType.cruiser,
    "scooter/vespa": BodyType.scooter,
    "sport/competicao": BodyType.supersport,
    "trail": BodyType.trail,
    "naked": BodyType.naked,
    "touring": BodyType.touring,
    "enduro": BodyType.enduro,
    "quad": BodyType.quad,
    "utilitaria": BodyType.utility,
}
ORIGIN = {"nacional": "national", "importado": "imported"}
MONTHS = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]  # fmt: skip

# {"car": [{"slug": "bmw", "name": "BMW", "models": [{"slug": "320", "name": "320"}]}], "motorcycle": [...]}
CATALOG: dict[str, list[dict]] = (
    json.loads(CATALOG_FILE.read_text(encoding="utf-8")) if CATALOG_FILE.exists() else {}
)


# ---------------------------------------------------------------- names
def _slug(name: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", fold(name)))


class _Brand:
    """One brand: its slug on Auto.PT, and the slugs of its models on both sides."""

    def __init__(self, theirs: dict, ours: dict | None, models: dict[str, str]):
        """``models``: our slug -> our name, of everything the other sites know."""
        self.slug, self.name = (ours or theirs)["slug"], (ours or theirs)["name"]  # what we call it
        self.their_slug = theirs["slug"]
        known: dict[str, str] = {}  # comparison key -> our slug
        for slug, name in models.items():
            known.setdefault(key(name), slug)
            known.setdefault(key(slug), slug)
        self.models: dict[str, tuple[str, str]] = {}  # their slug -> (our slug, our name)
        self.their_model: dict[str, str] = {}  # our slug -> their slug
        for model in theirs["models"]:
            slug = known.get(key(model["slug"])) or known.get(key(model["name"])) or model["slug"]
            self.models[model["slug"]] = slug, models.get(slug, model["name"])
            self.their_model.setdefault(slug, model["slug"])
        self._known = known
        self._names = models

    def model(self, name: str, their_slug: str | None = None) -> tuple[str, str]:
        """(slug, name) of the model of an ad: "A 180" -> ("a-180", "A 180")."""
        their_slug = their_slug or _slug(name)
        if their_slug in self.models:
            return self.models[their_slug]
        slug = self._known.get(key(their_slug)) or self._known.get(key(name)) or their_slug
        return slug, self._names.get(slug, name)


def _load_names() -> dict[VehicleType, list[_Brand]]:
    names: dict[VehicleType, list[_Brand]] = {}
    for vehicle_type in VehicleType:
        ours: dict[str, dict] = {}
        for brand in olx.CATALOG.get(vehicle_type.value, []):
            ours.setdefault(key(brand["slug"]), brand)
            ours.setdefault(key(brand["name"]), brand)
        from_sv = {brand.slug: brand for brand in standvirtual.NAMES[vehicle_type]}
        names[vehicle_type] = []
        for theirs in CATALOG.get(vehicle_type.value, []):
            brand = ours.get(key(theirs["slug"])) or ours.get(key(theirs["name"]))
            models = {m["slug"]: m["name"] for m in brand["models"]} if brand else {}
            sv = from_sv.get(brand["slug"]) if brand else None
            for slug, name in sv.models.values() if sv else ():
                models.setdefault(slug, name)
            names[vehicle_type].append(_Brand(theirs, brand, models))
    return names


NAMES = _load_names()
_BY_OUR_SLUG = {vt: {b.slug: b for b in brands} for vt, brands in NAMES.items()}
_BY_THEIR_SLUG = {vt: {b.their_slug: b for b in brands} for vt, brands in NAMES.items()}


def brand_names(vehicle_type: VehicleType, brand_slug: str) -> _Brand | None:
    """A brand by our slug. None if Auto.PT doesn't have it."""
    return _BY_OUR_SLUG[vehicle_type].get(brand_slug)


def _brand_of(vehicle_type: VehicleType, path_slug: str, title: str) -> tuple[_Brand | None, str, str]:
    """(brand, brand name as in the title, rest of the title) of an ad.

    ``path_slug`` is the last part of its address, which starts with the brand: "mercedes-benz-a-200-d-id-X".
    """
    best = None
    for their_slug, brand in _BY_THEIR_SLUG[vehicle_type].items():
        if path_slug.startswith(their_slug + "-") and (best is None or len(their_slug) > len(best.their_slug)):
            best = brand
    words = title.split()
    if best:  # "Harley Davidson FLHR": as many words as make the brand's slug
        for count in range(1, len(words) + 1):
            if key(" ".join(words[:count])) == key(best.their_slug):
                return best, " ".join(words[:count]), " ".join(words[count:])
    return best, (words[0] if words else ""), " ".join(words[1:])


# ---------------------------------------------------------------- reading HTML
def _text(value: str | None) -> str | None:
    """One line, without markup or contact details. None when blank."""
    value = re.sub(r"<[^>]+>", " ", unescape(value or ""))
    return re.sub(r"\s+", " ", redact(value)).strip() or None


def _tokens(html: str) -> list[str]:
    """The visible text of a page, one string per element."""
    html = re.sub(r"<(svg|script|style|button|noscript)\b.*?</\1>", "", html, flags=re.S)
    parts = (re.sub(r"\s+", " ", unescape(part)).strip() for part in re.split(r"<[^>]+>", html))
    return [part for part in parts if part]


def _ld_json(html: str) -> list[dict]:
    blocks = []
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        try:
            data = json.loads(raw)
        except ValueError:
            continue
        blocks.extend(data if isinstance(data, list) else [data])
    return [b for b in blocks if isinstance(b, dict)]


def _canonical_path(html: str) -> str | None:
    match = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    return urlsplit(match.group(1)).path if match else None


def _color(value: str | None) -> str | None:
    """'Azul Metalizado' -> 'blue'."""
    color = fold(re.sub(r"(?i)\bmetalizad[oa]\b", "", value or "")).strip()
    return olx.COLOR.get(color, color) or None


def _ago(text: str | None, now: datetime) -> datetime | None:
    """'Há 4 min' / 'Há 3 dias' -> about when. Good enough to sort by, not to state as a fact."""
    text = fold(text or "")
    if text.startswith("hoje"):
        return now
    if text.startswith("ontem"):
        return now - timedelta(days=1)
    match = re.search(r"(\d+)\s*([a-z]+)", text)
    if not match:
        return None
    unit = match.group(2)
    for prefix, delta in (("min", timedelta(minutes=1)), ("h", timedelta(hours=1)), ("d", timedelta(days=1)),
                          ("s", timedelta(weeks=1)), ("m", timedelta(days=30)), ("a", timedelta(days=365))):  # fmt: skip
        if unit.startswith(prefix):
            return now - int(match.group(1)) * delta
    return None


def _vehicle(vehicle_type: VehicleType, path: str, title: str, version: str | None, **details) -> Vehicle:
    """Brand and model from the ad's address and title; ``details`` are the other fields."""
    brand, _, model = _brand_of(vehicle_type, path.rsplit("/", 1)[-1], title)
    their_model = details.pop("their_model", None)
    if brand:
        model_slug, model_name = brand.model(model, their_model)
        brand_slug, brand_name = brand.slug, brand.name
    else:
        words = title.split()
        brand_name = words[0] if words else None
        brand_slug, model_slug, model_name = _slug(brand_name or "") or None, _slug(model) or None, model
    return Vehicle(
        brand=brand_name,
        brand_slug=brand_slug,
        model=model_name or None,
        model_slug=model_slug or None,
        version=_text(version),
        **details,
    )


def _source(path: str, ad_id: str) -> Source:
    if path.split("/")[1] not in _TYPE_OF_PATH:
        raise ValueError(f"unexpected link {path!r}")
    return Source(name=NAME, listing_id=ad_id, url=BASE_URL + path)


def _engine(motor: str | None) -> Engine:
    """'120 cv / 1199 cc'. Motorcycles often don't give the displacement."""
    hp = re.search(r"(\d+)\s*cv", motor or "")
    cc = re.search(r"(\d+)\s*cc", motor or "")
    cc_value = int(cc.group(1)) if cc and int(cc.group(1)) else None
    return Engine(
        displacement_cc=cc_value,
        displacement_min_cc=cc_value,
        displacement_max_cc=cc_value,
        power_hp=int(hp.group(1)) if hp and int(hp.group(1)) else None,
    )


# ---------------------------------------------------------------- results page
_CARD = re.compile(
    r'<a href="(/(?:carros-usados|motas-usadas)/[^"?#]+-id-([A-Za-z0-9]+))"[^>]*data-testid="\w+_listing_entry"[^>]*>(.*?)</a>',
    re.DOTALL,
)


def parse_card(path: str, ad_id: str, html: str, now: datetime | None = None) -> VehicleListing:
    """Convert one card of a results page: a summary. Left out: the seller's name."""
    now = now or datetime.now(timezone.utc)
    vehicle_type = _TYPE_OF_PATH[path.split("/")[1]]
    heading = re.search(r"<h2[^>]*>(.*?)</h2>", html, re.S)
    title = _text(heading.group(1)) if heading else None
    if not title:
        raise ValueError("card without a title")
    version = re.search(r'<p class="mt-1[^>]*>(.*?)</p>', html, re.S)
    version = _text(version.group(1)) if version else None

    facts: dict[str, object] = {}
    for item in re.findall(r"<li[^>]*>(.*?)</li>", html, re.S):
        value = _text(item) or ""
        folded = fold(value)
        if folded in FUEL:
            facts["fuel"] = FUEL[folded]
        elif folded in TRANSMISSION:
            facts["transmission"] = TRANSMISSION[folded]
        elif re.fullmatch(r"(?:19|20)\d\d", value):
            facts["year"] = int(value)
        elif folded.endswith("km"):
            facts["mileage_km"] = to_int(value)
        elif folded.endswith("cv"):
            facts["engine"] = _engine(value)

    photo = re.search(r'<img[^>]*\ssrc="(https://[^"]+)"', html)
    price = re.search(r"(\d[\d\s.\u00a0]*)\s*€", _text(html) or "")
    city = re.search(r'text-grey-600">(?:\s*<svg.*?</svg>)?\s*([^<]+)</span>', html, re.S)
    age = re.search(r">\s*((?:Há|Hoje|Ontem)[^<]*)</span>", html)
    dealer = re.search(r'text-primary">\s*[^<\s][^<]*</span>', html)  # a private seller has no name to show

    listing = VehicleListing(
        id=f"{NAME}:{ad_id}",
        vehicle_type=vehicle_type,
        title=title if not version else f"{title} {version}",
        summary_only=True,
        vehicle=_vehicle(vehicle_type, path, title, version, **facts),
        price=Price(amount=to_int(price.group(1)) if price else None),
        location=Location(city=_text(city.group(1)) if city else None),
        seller=Seller(type=SellerType.dealer if dealer else SellerType.private),
        media=Media(photo_count=1 if photo else 0, photos=[photo.group(1)] if photo else []),
        source=_source(path, ad_id),
    )
    listing._sort_date = _ago(age.group(1) if age else None, now)
    return listing


@dataclass
class SearchPage:
    listings: list[VehicleListing]
    total: int  # ads matching on Auto.PT
    pages: int
    path: str | None  # the search it is the answer to, e.g. "/carros-usados/bmw/320"


def _fill_in(listing: VehicleListing, path: str | None) -> None:
    """What a card doesn't say, but we know because the search was limited to it: the district."""
    last = (path or "").rstrip("/").rsplit("/", 1)[-1]
    if last in DISTRICTS and listing.location.region is None:
        listing.location.region, listing.location.region_slug = DISTRICTS[last], key(DISTRICTS[last])


def parse_search_page(html: str, now: datetime | None = None) -> SearchPage:
    lists = [b for b in _ld_json(html) if b.get("@type") == "ItemList"]
    if not lists or not isinstance(lists[0].get("numberOfItems"), int):
        raise SourceError("Auto.PT results page has no list of ads: its layout probably changed (see app/sources/autopt.py)")
    total, path = lists[0]["numberOfItems"], _canonical_path(html)

    found: dict[str, VehicleListing] = {}
    seen = 0
    for match in _CARD.finditer(html):
        seen += 1
        try:
            listing = parse_card(match.group(1), match.group(2), match.group(3), now)
        except Exception as exc:  # noqa: BLE001 - one odd ad must not lose the others
            logger.warning("Skipped an Auto.PT ad: %r", exc)
            continue
        _fill_in(listing, path)
        found.setdefault(listing.id, listing)
    if seen and not found:
        raise SourceError("None of the ads on the Auto.PT page could be parsed: its layout probably changed")
    return SearchPage(list(found.values()), total=total, pages=math.ceil(total / PAGE_SIZE), path=path)


# ---------------------------------------------------------------- ad page
_SPECS = ("1º Registo", "Quilómetros", "Combustível", "Transmissão", "Motor", "Origem", "Categoria", "Portas", "Lugares", "Cor")
_SPEC_END = ("Garantia", "Equipamento", "Detalhes", "Histórico do veículo")


def _specs(tokens: list[str]) -> dict[str, str]:
    """{'Combustível': 'GPL', ...}: every label of the table is followed by its value."""
    try:
        start = tokens.index("1º Registo")
    except ValueError:
        return {}
    end = next((i for i in range(start, len(tokens)) if tokens[i] in _SPEC_END), len(tokens))
    section = tokens[start:end]
    return {label: section[i + 1] for i, label in enumerate(section) if label in _SPECS and i + 1 < len(section)}


def parse_ad(html: str, url: str) -> VehicleListing:
    """Convert the full page of an ad.

    Deliberately left out: the seller's name and address, phone numbers, e-mails (also in descriptions).
    """
    path = _canonical_path(html) or urlsplit(url).path  # the page says which ad it is, whatever we asked for
    ad_id = path.rsplit("-id-", 1)[-1]
    vehicle_type = _TYPE_OF_PATH[path.split("/")[1]]
    ld = _ld_json(html)
    vehicle = next((b for b in ld if b.get("@type") in ("Vehicle", "Car", "Motorcycle")), None)
    if vehicle is None:
        raise ValueError("no Vehicle data in the page")
    tokens = _tokens(html)
    specs = _specs(tokens)

    heading = re.search(r"<h1[^>]*>(.*?)</h1>\s*<h2[^>]*>(.*?)</h2>", html, re.S)
    title = _text(vehicle.get("name")) or ""
    version = _text(heading.group(2)) if heading else None
    their_model = None
    crumbs = next((b["itemListElement"] for b in ld if b.get("@type") == "BreadcrumbList"), [])
    if len(crumbs) >= 4:  # Carros Usados / Renault / Clio / the ad
        their_model = urlsplit(crumbs[2].get("item") or "").path.rstrip("/").rsplit("/", 1)[-1] or None

    registered = re.match(r"(\w+) (\d{4})$", fold(specs.get("1º Registo", "")))
    when = str(vehicle.get("dateVehicleFirstRegistered") or "")
    year = int(registered.group(2)) if registered else (int(when[:4]) if when[:4].isdigit() else None)
    month = MONTHS.index(registered.group(1)) + 1 if registered and registered.group(1) in MONTHS else None
    mileage = to_int(specs.get("Quilómetros")) if "Quilómetros" in specs else to_int(
        (vehicle.get("mileageFromOdometer") or {}).get("value")
    )
    doors, seats = specs.get("Portas") or vehicle.get("numberOfDoors"), to_int(specs.get("Lugares"))
    body = fold(specs.get("Categoria") or vehicle.get("bodyType") or "")

    offer = vehicle.get("offers") or {}
    seller_kind = next((t for t in tokens if t in ("Profissional", "Particular")), None)
    if seller_kind is None:
        seller_kind = "Profissional" if (offer.get("seller") or {}).get("@type") == "AutoDealer" else "Particular"

    place = re.search(r">\s*([^<>]+?)\s*</div>\s*<a\b[^>]*>\s*Ver localização", html)
    city, _, region = (_text(place.group(1)) or "").rpartition(",") if place else ("", "", "")
    if not region.strip():  # "Braga" alone, or no location: the district is also in the page's title
        in_title = re.search(r"- ([^-|]+?) \| Auto\.PT", _text(re.search(r"<title>(.*?)</title>", html, re.S).group(1)) or "")
        region = city or (in_title.group(1) if in_title else "")
        city = ""
    region, city = region.strip(), city.strip()

    photos = list(dict.fromkeys(re.findall(r"https://images\.auto\.pt/vehicle_detail_main/[0-9a-f]+\.\w+", html)))
    published = re.search(r"Data Anúncio:\s*(?:</span>)?(?:\s|&nbsp;)*(\d{2})/(\d{2})/(\d{4})", html)
    details = re.search(r"<h3[^>]*>\s*Detalhes\s*</h3>\s*<div[^>]*>(.*?)</div>", html, re.S)

    return VehicleListing(
        id=f"{NAME}:{ad_id}",
        vehicle_type=vehicle_type,
        title=title,
        description=clean_description(details.group(1) if details else vehicle.get("description") or ""),
        vehicle=_vehicle(
            vehicle_type,
            path,
            title,
            version,
            their_model=their_model,
            year=year,
            registration_month=month,
            mileage_km=mileage,
            body_type=BODY_TYPE.get(body),
            fuel=FUEL.get(fold(specs.get("Combustível") or vehicle.get("fuelType") or "")),
            transmission=TRANSMISSION.get(fold(specs.get("Transmissão", ""))),
            engine=_engine(specs.get("Motor")),
            color=_color(specs.get("Cor") or vehicle.get("color")),
            doors=str(doors) if doors else None,
            seats=seats,
            origin=ORIGIN.get(fold(specs.get("Origem", ""))),
        ),
        price=Price(amount=to_int(offer.get("price")), negotiable=True if "Negociável" in tokens else None),
        location=Location(
            region=region or None,
            region_slug=key(region) or None,
            city=city or None,
        ),
        seller=Seller(type=SellerType.dealer if seller_kind == "Profissional" else SellerType.private),
        media=Media(photo_count=len(photos), photos=photos),
        source=_source(path, ad_id),
        dates=Dates(
            published_at=datetime(int(published.group(3)), int(published.group(2)), int(published.group(1)), tzinfo=timezone.utc)
            if published
            else None
        ),
    )


# ---------------------------------------------------------------- requests
def build_url(
    vehicle_type: VehicleType, q: SearchQuery, location: str | None = None, models: list[str] | None = None
) -> str:
    """Search address. ``q.brand`` / ``q.model`` must already be (our) slugs; ``models`` is the model plus the
    members of its family ("serie-3" -> "320", "318"...).

    Only brand, model, fuel and district can be asked of the site: everything else is filtered on our side.
    """
    if q.body_type:  # only the ad's own page says it, not the results
        raise NotListed(f"A Auto.PT não indica quais dos seus anúncios são '{q.body_type.value}' nos resultados")
    if q.displacement_min or q.displacement_max:
        raise NotListed("A Auto.PT não indica a cilindrada nos resultados")
    path = [CATEGORIES[vehicle_type]]
    brand = None
    if q.brand:
        brand = brand_names(vehicle_type, q.brand)
        if brand is None:
            raise NotListed(f"A Auto.PT não tem a marca '{q.brand}'")
        path.append(brand.their_slug)
        if q.model:
            wanted = [m for m in dict.fromkeys(models or [q.model]) if m in brand.their_model]
            if not wanted:
                raise NotListed(f"A Auto.PT não tem o modelo '{q.model}'")
            if q.model in wanted:
                path.append(brand.their_model[q.model])
            elif len(wanted) == 1:
                path.append(brand.their_model[wanted[0]])
            # else: a family with many models, and only the whole brand has them all: read it and filter ours

    fuel = FUEL_PATH.get(q.fuel) if vehicle_type is VehicleType.car else None
    has_model = len(path) == 3
    # Valid addresses: brand / model / (fuel or district), and brand / fuel / district. With a model, the district wins:
    # its ads say their fuel, but not their district.
    if fuel and not (has_model and location):
        path.append(fuel)
    if location:
        path.append(_DISTRICT_OF_REGION.get(location, location))  # a city has no page: Auto.PT answers 404
    return f"{BASE_URL}/{'/'.join(path)}"


def _check_applied(url: str, applied: str | None) -> None:
    """Make sure Auto.PT used every part of the address: what it doesn't know, it drops."""
    asked = urlsplit(url).path
    if applied is None or asked.rstrip("/") != applied.rstrip("/"):
        raise NotFound(f"A Auto.PT não tem página para '{asked}'")


def fetch(url: str, vehicle_type: VehicleType, max_pages: int) -> FetchResult:
    """Read up to ``max_pages`` result pages."""
    found: dict[str, VehicleListing] = {}
    result = FetchResult()
    page_number = 1
    while True:
        page = parse_search_page(http.get(url if page_number == 1 else f"{url}?page={page_number}"))
        if page_number == 1:
            _check_applied(url, page.path)
            result.ads_on_site, result.pages_total = page.total, page.pages
            if page.total and not page.listings:
                raise SourceError("A Auto.PT diz que há anúncios mas não mostra nenhum: o formato da página mudou?")
        for listing in page.listings:
            found[listing.id] = listing
        result.pages_read = page_number
        if page_number >= min(page.pages, max_pages):
            break
        page_number += 1

    result.listings = list(found.values())
    result.complete = result.pages_read >= result.pages_total
    logger.info("Auto.PT %s -> %d ads (%d/%d pages)", url, len(found), result.pages_read, result.pages_total)
    return result


def fetch_one(url: str, vehicle_type: VehicleType) -> VehicleListing:
    """Read a single ad's page. Raises NotFound when the ad is gone."""
    html = http.get(url)
    try:
        listing = parse_ad(html, url)
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as exc:
        if "Página não encontrada" in html[:3000]:
            raise NotFound(f"Ad no longer exists: {url}") from exc
        raise SourceError(f"Auto.PT ad page has an unexpected structure ({exc!r})") from exc
    if listing.source.listing_id != urlsplit(url).path.rsplit("-id-", 1)[-1]:
        raise SourceError(f"Auto.PT answered with a different ad than {url}")
    return listing
