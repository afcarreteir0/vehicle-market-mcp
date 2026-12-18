import json

import pytest

from app import config, listings, service
from app.schema import VehicleType
from app.sources import autopt, http, olx, piscapisca, standvirtual


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file, and no test can reach the network."""
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "SCRAPE_DELAY_SECONDS", 0)
    listings.init_db()

    def no_network(url):
        raise AssertionError(f"test tried to open {url}")

    monkeypatch.setattr(http, "get", no_network)


# ---------------------------------------------------------------- a fake OLX
CATEGORY = {"bmw-car": 741, "renault": 603, "yamaha": 1021, "bmw-moto": 849}

CAR_PARAMS = {
    "modelo": ("320", "320"),
    "year": ("2015", "2015"),
    "quilometros": ("150.000 km", "150000"),
    "combustivel": ("Diesel", "diesel"),
    "engine_capacity": ("1.995", "1995"),
    "engine_power": ("184", "184"),
    "gearbox": ("Automática", "automatic"),
    "condicao": ("Usado", "usado"),
    "body_type": ("Carrinha", "combi"),
    "portas": ("4-5", "4-5"),
    "nr_seats": ("5", "5"),
    "origin": ("Importado", "imported"),
    "first_registration_month": ("Março", "03"),
    "matricula": ("11-AA-22", "11-AA-22"),
    "vin": ("WBA00000000000000", "WBA00000000000000"),
}
MOTO_PARAMS = {
    "modelo": ("MT-07", "mt-07"),
    "year": ("2018", "2018"),
    "quilometros": ("20.000 km", "20000"),
    "combustivel": ("Gasolina", "gasolina"),
    "cilindrada": ("501 - 1000 cc", "501-1000-cc"),
    "tipo_de_caixa": ("Caixa manual", "caixa-manual"),
    "condicao": ("Usado", "usado"),
    "body_type": ("Naked", "naked"),
    "cor": ("azul", "azul"),
    "mes": ("6", "6"),
}


def make_ad(ad_id: int = 1, kind: str = "car", price: int | None = 15000, params: dict | None = None, **kw) -> dict:
    """An ad record shaped like the ones OLX embeds in its pages (made-up data).

    ``params`` overrides individual parameters; None removes one.
    """
    merged = {**(CAR_PARAMS if kind == "car" else MOTO_PARAMS)}
    for name, value in (params or {}).items():
        if value is None:
            merged.pop(name)
        else:
            merged[name] = (str(value), str(value))
    ad = {
        "id": ad_id,
        "title": "BMW 320d Touring" if kind == "car" else "Yamaha MT-07",
        "description": "Em excelente estado.<br />\n<br />\nRevis&otilde;es em dia, sem acidentes.",
        "category": {"id": CATEGORY["bmw-car"] if kind == "car" else CATEGORY["yamaha"]},
        "map": {"lat": 38.7, "lon": -9.1},
        "isBusiness": False,
        "url": f"https://www.olx.pt/d/anuncio/ad-ID{ad_id}.html?search_reason=promoted",
        "externalUrl": None,
        "partner": {"code": ""},
        "createdTime": "2026-12-01T10:00:00+01:00",
        "lastRefreshTime": "2026-12-05T10:00:00+00:00",
        "validToTime": "2026-12-31T10:00:00+00:00",
        "isActive": True,
        "params": [{"key": k, "value": v, "normalizedValue": n} for k, (v, n) in merged.items()],
        "price": {"regularPrice": {"value": price, "currencyCode": "EUR", "negotiable": True}}
        if price is not None
        else {},
        "photos": ["https://ireland.apollo.olxcdn.com:443/v1/files/a/image", "https://ireland.apollo.olxcdn.com:443/v1/files/b/image"],
        "location": {
            "regionName": "Lisboa",
            "regionNormalizedName": "lisboa",
            "cityName": "Cascais E Estoril",
            "cityNormalizedName": "cascais-cascais",
        },
        "contact": {"name": "Fulano Secreto"},
        "user": {"id": 42, "name": "Fulano Secreto", "uuid": "secret-uuid"},
    }
    ad.update(kw)
    return ad


def _page(state: dict) -> str:
    embedded = json.dumps(json.dumps(state, ensure_ascii=False), ensure_ascii=False)
    return f"<html><script>window.__OTHER__ = 1; window.__PRERENDERED_STATE__= {embedded};window.x=1</script></html>"


def search_page(ads: list[dict], total: int | None = None, pages: int = 1, expansion: list[dict] | None = None) -> str:
    total = len(ads) if total is None else total
    page = {
        "ads": ads,
        "visibleElements": total,
        "totalElements": min(total, 1000),
        "totalPages": pages,
        "expansionListing": {"ads": expansion} if expansion else None,
    }
    return _page({"listing": {"listing": page}})


def ad_page(ad: dict) -> str:
    return _page({"ad": {"ad": ad}})


# ---------------------------------------------------------------- a fake Standvirtual
SV_CAR = {
    "make": ("bmw", "BMW"),
    "model": ("320", "320"),
    "engine_code": ("serie-3", "Série 3"),
    "version": ("ver-d-pack-m", "d Pack M"),
    "fuel_type": ("diesel", "Diesel"),
    "gearbox": ("automatic", "Automática"),
    "mileage": ("150000", "150 000 km"),
    "engine_capacity": ("1995", "1 995 cm3"),
    "engine_power": ("184", "184 cv"),
    "first_registration_year": ("2015", "2015"),
    "origin": ("national", "Nacional"),
}
SV_MOTO = {  # motorcycle summaries don't state the fuel, gearbox or type
    "make": ("yamaha", "Yamaha"),
    "model": ("tracer", "Tracer"),
    "version": ("700", "700"),
    "mileage": ("2500", "2500 km"),
    "engine_capacity": ("700", "700 cm3"),
    "first_registration_year": ("2024", "2024"),
}
SV_DETAILS = {
    "body_type": ("combi", "Carrinha"),
    "color": ("gray", "Cinzento"),
    "door_count": ("5", "5"),
    "nr_seats": ("5", "5"),
    "new_used": ("used", "Usado"),
    "first_registration_month": ("3", "Março"),
    "registration_plate": ("11-AA-22", "11-AA-22"),
}


def _sv_params(kind: str, params: dict | None) -> dict:
    merged = {**(SV_CAR if kind == "car" else SV_MOTO), **(params or {})}
    return {name: value if isinstance(value, tuple) else (str(value), str(value)) for name, value in merged.items() if value is not None}


def _sv_url(ad_id: int, kind: str) -> str:
    return f"https://www.standvirtual.com/{'carros' if kind == 'car' else 'motos'}/anuncio/ad-ID8{ad_id}.html"


def sv_card(ad_id: int = 1, kind: str = "car", price: int = 15000, params: dict | None = None, **node) -> dict:
    """An ad as in Standvirtual's results pages (made-up data)."""
    return {
        "vas": {"isPromoted": False, "bumpDate": "2026-12-05T10:00:00Z"},
        "node": {
            "id": str(ad_id),
            "title": "BMW 320 d Pack M" if kind == "car" else "Yamaha Tracer 700",
            "createdAt": "2026-12-01T09:00:00Z",
            "shortDescription": "",
            "url": _sv_url(ad_id, kind),
            "location": {"city": {"name": "Cascais e Estoril"}, "region": {"name": "Lisboa"}},
            "thumbnail": {"x1": "https://cdn.example/a;s=320x240", "x2": "https://cdn.example/a;s=640x480"},
            "price": {"amount": {"units": price, "value": str(price), "currencyCode": "EUR"}},
            "parameters": [
                {"key": k, "value": v, "displayValue": label} for k, (v, label) in _sv_params(kind, params).items()
            ],
            "seller": {"__typename": "ProfessionalSeller"},
            "sellerLink": {"id": "42", "name": "Stand Secreto", "websiteUrl": "https://secreto.standvirtual.com"},
            **node,
        },
    }


def sv_ad(ad_id: int = 1, kind: str = "car", price: int = 15000, params: dict | None = None, **kw) -> dict:
    """The full record of an ad, as in its own page (made-up data)."""
    return {
        "id": str(ad_id),
        "status": "ACTIVE",
        "title": "BMW 320 d Pack M" if kind == "car" else "Yamaha Tracer 700",
        "url": _sv_url(ad_id, kind),
        "images": {"photos": [{"url": "https://cdn.example/a"}, {"url": "https://cdn.example/b"}]},
        "price": {"value": str(price), "currency": "EUR", "labels": ["Valor Fixo"]},
        "phoneNumbers": ["c2VjcmV0LXBob25l"],
        "description": "Revis&otilde;es em dia.<br>Ligue 912 345 678",
        "seller": {
            "type": "PRIVATE",
            "name": "Fulano Secreto",
            "location": {"city": "Oeiras", "region": "Lisboa", "canonicals": {"region": "lisboa"}, "map": {"latitude": 38.7}},
        },
        "createdAt": "2026-12-10T10:00:00Z",
        "originalCreatedAt": "2026-11-04T13:26:25Z",
        "parametersDict": {
            k: {"values": [{"value": v, "label": label}]}
            for k, (v, label) in {**_sv_params(kind, params), **SV_DETAILS}.items()
        },
        "category": {"code": "carros" if kind == "car" else "motos"},
        **kw,
    }


def _sv_page(props: dict) -> str:
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": props}})}</script></html>'


def sv_search_page(
    cards: list[dict], applied: dict | None = None, total: int | None = None, page_size: int = 32, relaxed: bool = False
) -> str:
    """``applied``: the filters Standvirtual says it used, e.g. {"make_model_engine_code": "bmw"}."""
    search = {
        "totalCount": len(cards) if total is None else total,
        "pageInfo": {"pageSize": page_size, "currentOffset": 0},
        "appliedFilters": [
            {"name": name, "canonical": v} for name, value in (applied or {}).items() for v in ([value] if isinstance(value, str) else value)
        ],
        "relaxation": {"applied": relaxed},
        "edges": cards,
    }
    return _sv_page({"urqlState": {"-1": {"data": json.dumps({"filters": {}})}, "-2": {"data": json.dumps({"advertSearch": search})}}})


def sv_ad_page(ad: dict | None) -> str:
    return _sv_page({"advert": ad})


# ---------------------------------------------------------------- a fake PiscaPisca
PP_PLACE = {
    "address": "Rua Secreta",
    "city": "Ramada",
    "district": "Lisboa",
    "county": "Odivelas",
    "country": "Portugal",
    "door_number": "77",
    "postal_code": "2620-999",
}


def pp_card(ad_id: str = "Ab1", price: int = 15000, **kw) -> dict:
    """An ad as in PiscaPisca's results pages (made-up data)."""
    return {
        "id": ad_id,
        "thumbnail": f"https://static.example/stand/m_bmw-serie-3-2015-diesel-1995cc-20261201100000{ad_id[-1:].zfill(3)}.jpg",
        "brand": "BMW",
        "model": "Série 3",
        "serie": "320 d Pack M",
        "title": "BMW Série 3 320 d Pack M",
        "prices": {"private": price, "professional": 0},
        "year": "2015",
        "registerMonth": 5,
        "km": "150 000 km",
        "kms": 150000,
        "fuel": "Diesel",
        "transmission": "Automática",
        "stand": "Stand Secreto",
        "sellerName": "Stand Secreto",
        "seller": "",
        "link": f"/carros/usados/bmw-serie-3-diesel/{ad_id}",
        "cylinderCapacity": "1995 cm3",
        "engineDisplacementCc": 1995,
        "origin": "Importado",
        "powerHp": 184,
        "vehicleType": "Carrinha",
        "color": "Preto",
        "kmsInValidation": False,
        "standLocation": PP_PLACE,
        **kw,
    }


def pp_ad(ad_id: str = "Ab1", price: int = 15000, **kw) -> dict:
    """The full record of an ad, as in its own page (made-up data)."""
    return {
        "id": ad_id,
        "images": [{"url": "https://static.example/a.jpg", "type": "IMAGE_TYPE"}, {"url": "https://static.example/b.jpg", "type": "IMAGE_TYPE"}],
        "registerYear": 2015,
        "kms": 150000,
        "kmsInValidation": False,
        "fuel": "Diesel",
        "powerCv": 184,
        "doors": 5,
        "seatsCapacity": 5,
        "cylinderCapacity": 1995,
        "co2Emissions": 112,
        "origin": "Nacional",
        "vehicleType": "Carrinha",
        "transmission": "Automática",
        "exteriorColor": {"name": "Cinzento", "hex": "#95A3B3"},
        "pricePrivate": price,
        "brand": "BMW",
        "model": "Série 3",
        "serie": "320 d Pack M",
        "notes": "Anotações:<br><br>Revisões em dia.\r<br><ul><li>GPS</li><li>Ligue 912 345 678</li></ul>",
        "sellerType": "Profissional",
        "sellerInfo": {"id": "6G", "name": "Stand Secreto", "phone": "912345678", "whatsapp": "https://wa.example/secreto", "address": PP_PLACE},
        "location": {"lat": 38.8039, "lon": -9.1993},
        "link": f"/carros/usados/bmw-serie-3-diesel/{ad_id}",
        "createdAt": "2020-01-24T10:27:57.682239Z",
        "publishAt": "2026-11-04T13:26:25.916658Z",
        **kw,
    }


def _pp_page(state: dict) -> str:
    return f'<html><script type="application/ld+json">{{}}</script><script id="ng-state" type="application/json">{json.dumps(state)}</script></html>'


def pp_search_page(cards: list[dict], path: str = "/carros/bmw", total: int | None = None, pages: int = 1, suffix: str = "", **kw) -> str:
    """``path``: the search PiscaPisca says it answered."""
    total = len(cards) if total is None else total
    return _pp_page(
        {
            "SEO_META_TAGS": {"url": f"https://www.piscapisca.pt{path}"},
            "SUFFIX_TEXT": suffix,
            "COUNT_VEHICLES": total,
            "VEHICLES_PAGINATION": {"size": 20, "total_elements": min(total, 10_000), "total_pages": pages, "number": 0},
            "SEARCH_VEHICLES": cards,
            "SEARCH_VEHICLES_HIGHLIGHT_PLUS": [pp_card("Promoted9")],
            **kw,
        }
    )


def pp_ad_page(ad: dict) -> str:
    return _pp_page({"VEHICLE_DETAIL": ad})


# ---------------------------------------------------------------- a fake Auto.PT
def ap_card(
    ad_id: str = "Ab1",
    price: int | None = 15000,
    title: str = "BMW 320",
    version: str = "d Pack M",
    slug: str = "bmw-320-d-pack-m",
    kind: str = "carros-usados",
    facts: tuple[str, ...] = ("Diesel", "Automática", "2015", "150.000 km", "184 cv"),
    seller: str | None = "Stand Secreto",
    city: str = "Ramada",
    age: str = "Há 4 min",
) -> str:
    """One card of a results page, shaped like Auto.PT's (made-up data)."""
    price_html = f'<p class="font-bold text-2xl leading-none text-grey-900">{price:,} €</p>'.replace(",", " ") if price else ""
    seller_html = f'<span class="min-w-0 truncate font-semibold text-primary">{seller}</span>' if seller else ""
    items = "".join(f'<li class="flex items-center whitespace-nowrap"><svg class="x"><path d="M0 0"/></svg>\n{fact}</li>' for fact in facts)
    testid = "car_listing_entry" if kind == "carros-usados" else "bike_listing_entry"
    return f"""<a href="/{kind}/{slug}-id-{ad_id}" data-testid="{testid}" id="item_{ad_id}" class="block">
<article class="bg-white"><div class="aspect"><img loading="lazy" src="https://images.auto.pt/vehicle_list/{ad_id}.jpg" alt="{title}" />
<p class="font-bold text-2xl text-white">{price or ''} €</p></div>
<div class="flex"><h2 class="font-bold text-xl">{title}</h2><p class="mt-1 text-grey-700">{version}</p>{price_html}</div>
<ul class="flex flex-wrap">{items}</ul>
<div class="mt-auto flex">{seller_html}<span class="flex shrink-0 items-center text-grey-600"><svg class="y"><path d="M7 0"/></svg>{city}</span>
<span class="ml-auto hidden sm:flex"><svg class="z"><path d="M1 1"/></svg>
{age}</span></div></article></a>"""


def ap_search_page(cards: list[str], path: str = "/carros-usados/bmw", total: int | None = None) -> str:
    total = len(cards) if total is None else total
    items = ",".join(
        f'{{"@type":"ListItem","position":{i},"url":"https://www.auto.pt/x"}}' for i in range(1, len(cards) + 1)
    )
    return f"""<html><head><link rel="canonical" href="https://www.auto.pt{path}" /></head><body><main>
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[]}}</script>
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"ItemList","numberOfItems":{total},"itemListElement":[{items}]}}</script>
{''.join(cards)}</main></body></html>"""


def ap_ad_page(
    ad_id: str = "Ab1",
    slug: str = "bmw-320-d-pack-m",
    kind: str = "carros-usados",
    seller: str = "Profissional",
    location: str = "Ramada, Lisboa",
    description: str = "Revisões em dia.<br>Ligue 912 345 678 ou geral@stand.pt",
    **spec: str,
) -> str:
    specs = {
        "1º Registo": "maio 2015",
        "Quilómetros": "150.000 km",
        "Combustível": "Diesel",
        "Transmissão": "Automática",
        "Motor": "184 cv / 1995 cc",
        "Origem": "Importado",
        "Categoria": "Carrinha",
        "Portas": "5",
        "Lugares": "5",
        "Cor": "Preto Metalizado",
        **spec,
    }
    rows = "".join(f"<div><div><span>{k}</span></div><span>{v}</span></div>" for k, v in specs.items() if v)
    brand_path = "carros-usados" if kind == "carros-usados" else "motas-usadas"
    url = f"https://www.auto.pt/{kind}/{slug}-id-{ad_id}"
    ld = {
        "@context": "https://schema.org",
        "@type": "Vehicle",
        "name": "BMW 320 d Pack M",
        "fuelType": "Diesel",
        "offers": {"@type": "Offer", "price": 15000, "seller": {"@type": "AutoDealer", "name": "Stand Secreto", "address": {"streetAddress": "Rua Secreta 1"}}},
    }
    crumbs = {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Carros", "item": f"https://www.auto.pt/{brand_path}"},
            {"@type": "ListItem", "position": 2, "name": "BMW", "item": f"https://www.auto.pt/{brand_path}/bmw"},
            {"@type": "ListItem", "position": 3, "name": "320", "item": f"https://www.auto.pt/{brand_path}/bmw/320"},
            {"@type": "ListItem", "position": 4, "name": "BMW 320 d Pack M", "item": url},
        ],
    }
    return f"""<html><head><title>BMW 320 d Pack M Diesel - 15.000€ - Lisboa | Auto.PT</title><link rel="canonical" href="{url}" />
<script type="application/ld+json">{json.dumps(crumbs)}</script><script type="application/ld+json">{json.dumps(ld)}</script></head><body>
<h1>BMW 320</h1> <h2 title="d Pack M">d Pack M</h2>
<div><span>15 000 €</span> <span>Negociável</span></div>
<img src="https://images.auto.pt/vehicle_detail_main/aa11.jpg" /><img src="https://images.auto.pt/vehicle_detail_main/bb22.jpg" />
<img src="https://images.auto.pt/vehicle_detail_main/aa11.jpg" /><img src="https://images.auto.pt/social_share/aa11.jpg" />
<div><span>Data Anúncio:</span>&nbsp;04/11/2026</div>
<div>{rows}</div><div><h3>Garantia</h3></div>
<div><h3>Detalhes</h3><div> {description} </div></div>
<div><div>{seller}</div><a href="/stands/secreto"> Stand Secreto </a></div>
<div> {location} </div> <a href="#localizacao">Ver localização</a>
</body></html>"""


class FakeSites:
    """Answers http.get: ``pages`` maps a piece of URL to the HTML (or exception) to answer with."""

    def __init__(self):
        self.urls: list[str] = []
        self.pages: dict[str, str | Exception] = {}

    def get(self, url: str) -> str:
        self.urls.append(url)
        for fragment, answer in self.pages.items():
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected request: {url}")


@pytest.fixture
def fake_sites(monkeypatch) -> FakeSites:
    fake = FakeSites()
    monkeypatch.setattr(http, "get", fake.get)
    return fake


@pytest.fixture
def fake_olx(fake_sites, monkeypatch) -> FakeSites:
    """OLX only, for the tests where more sites would just be noise."""
    monkeypatch.setattr(service, "SOURCES", {olx.NAME: olx})
    return fake_sites


def store_ads(ads: list[dict]) -> None:
    """Put ads straight into the database."""
    listings.upsert([olx.parse_ad(ad) for ad in ads])


def store_sv_cards(cards: list[dict]) -> None:
    kinds = {"carros": VehicleType.car, "motos": VehicleType.motorcycle}
    listings.upsert([standvirtual.parse_card(card, kinds[card["node"]["url"].split("/")[3]]) for card in cards])


def store_pp_cards(cards: list[dict]) -> None:
    listings.upsert([piscapisca.parse_card(card) for card in cards])


def store_ap_cards(cards: list[str]) -> None:
    for card in cards:
        href = autopt._CARD.search(card)
        listings.upsert([autopt.parse_card(href.group(1), href.group(2), href.group(3))])
