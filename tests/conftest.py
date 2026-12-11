import json

import pytest

from app import config, listings, service, store
from app.models import Criteria, Listing
from app.schema import VehicleType
from app.sources import http, olx, standvirtual


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Every test gets its own empty SQLite file, and no test can reach the network."""
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "SCRAPE_DELAY_SECONDS", 0)
    store.init_db()
    listings.init_db()

    def no_network(url):
        raise AssertionError(f"test tried to open {url}")

    monkeypatch.setattr(http, "get", no_network)


@pytest.fixture
def criteria() -> Criteria:
    return Criteria(brand="Yamaha", location="Lisboa", price_min=2000, price_max=10000, year_min=2005)


def make_listing(**kw) -> Listing:
    base = dict(
        title="Yamaha MT-07",
        link="https://www.olx.pt/d/anuncio/yamaha-mt-07-IDabc.html",
        price=5000,
        year=2018,
        kms=20000,
        cc_min=501,
        cc_max=1000,
        location="Lisboa",
        description="Mota em excelente estado, único dono, sem acidentes, revisões feitas.",
    )
    base.update(kw)
    return Listing(**base)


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
