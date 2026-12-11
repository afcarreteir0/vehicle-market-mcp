"""Reading OLX: page -> canonical JSON."""

import json

import pytest

from app.schema import SearchQuery, SellerType, SortBy, VehicleType
from app.sources import olx
from app.sources.http import NotFound, SourceError
from tests.conftest import ad_page, make_ad, search_page

CAR, MOTO = VehicleType.car, VehicleType.motorcycle


# ---------------------------------------------------------------- one ad
def test_car_is_fully_structured():
    item = olx.parse_ad(make_ad(674842988, isBusiness=True))
    v = item.vehicle
    assert (item.id, item.vehicle_type, item.status) == ("olx:674842988", CAR, "active")
    assert (v.brand, v.brand_slug, v.model, v.model_slug) == ("BMW", "bmw", "320", "320")
    assert (v.year, v.registration_month, v.mileage_km, v.condition) == (2015, 3, 150000, "used")
    assert (v.fuel, v.transmission, v.body_type, v.origin) == ("diesel", "automatic", "estate", "imported")
    assert (v.engine.displacement_cc, v.engine.power_hp, v.doors, v.seats) == (1995, 184, "4-5", 5)
    assert (item.price.amount, item.price.currency, item.price.negotiable) == (15000, "EUR", True)
    assert (item.location.region, item.location.region_slug, item.location.city) == ("Lisboa", "lisboa", "Cascais E Estoril")
    assert item.seller.type is SellerType.dealer
    assert item.media.photo_count == 2 and ":443" not in item.media.photos[0]


def test_motorcycle_has_the_same_shape_as_a_car():
    moto, car = olx.parse_ad(make_ad(kind="moto")), olx.parse_ad(make_ad())
    assert moto.vehicle_type is MOTO
    assert (moto.vehicle.brand, moto.vehicle.model, moto.vehicle.color) == ("Yamaha", "MT-07", "blue")
    assert moto.vehicle.transmission == "manual" and moto.vehicle.body_type == "naked"

    def shape(value):
        return {k: shape(v) for k, v in value.items()} if isinstance(value, dict) else None

    assert shape(moto.model_dump(mode="json")) == shape(car.model_dump(mode="json"))


@pytest.mark.parametrize(
    "value, expected",
    [
        ("ate-50-cc", (0, 50)),
        ("51-125-cc", (51, 125)),
        ("501-1000-cc", (501, 1000)),
        ("mais-de-1000-cc", (1001, None)),  # open-ended: used to be read as exactly 1000 cc
        ("something-new", (None, None)),
    ],
)
def test_motorcycle_engine_range(value, expected):
    engine = olx.parse_ad(make_ad(kind="moto", params={"cilindrada": value})).vehicle.engine
    assert (engine.displacement_min_cc, engine.displacement_max_cc) == expected
    assert engine.displacement_cc is None  # never pretend to know the exact size


def test_bmw_car_and_bmw_motorcycle_are_told_apart_by_category():
    assert olx.parse_ad(make_ad(category={"id": 741})).vehicle_type is CAR
    assert olx.parse_ad(make_ad(category={"id": 849})).vehicle_type is MOTO


def test_missing_values_are_null_not_guessed():
    ad = make_ad(price=None, params={k: None for k in ("modelo", "year", "quilometros", "engine_capacity")})
    item = olx.parse_ad(ad)
    v = item.vehicle
    assert [item.price.amount, v.model, v.year, v.mileage_km, v.engine.displacement_cc] == [None] * 5


def test_electric_car_with_zero_cc_has_no_displacement():
    item = olx.parse_ad(make_ad(params={"engine_capacity": "0", "combustivel": "electrico"}))
    assert item.vehicle.engine.displacement_cc is None and item.vehicle.fuel == "electric"


def test_no_personal_data_is_kept():
    ad = make_ad(title="BMW 320 ligue 912345678", description="Ligue 912 345 678 ou +351961234567, joao.silva@example.com")
    dump = olx.parse_ad(ad).model_dump_json()
    for secret in ("Fulano", "secret-uuid", "11-AA-22", "WBA0000", "912345678", "912 345 678", "961234567", "example.com", "38.7"):
        assert secret not in dump


def test_ads_are_returned_as_advertised_without_any_judgement():
    """1 EUR, 78 km, sold for parts: we report what the ad says and don't comment."""
    ad = make_ad(price=1, title="BMW 320 acidentado para peças", params={"quilometros": "78"})
    item = olx.parse_ad(ad).model_dump(mode="json")
    assert (item["price"]["amount"], item["vehicle"]["mileage_km"]) == (1, 78)
    assert set(item) == {
        "id", "vehicle_type", "status", "title", "description", "description_truncated", "summary_only",
        "vehicle", "price", "location", "seller", "media", "source", "dates",
    }  # fmt: skip


def test_description_html_is_cleaned():
    assert olx.parse_ad(make_ad()).description == "Em excelente estado.\n\nRevisões em dia, sem acidentes."


def test_link_has_no_tracking_and_original_ad_is_kept():
    ad = make_ad(partner={"code": "standvirtual"}, externalUrl="https://www.standvirtual.com/carros/anuncio/x-ID1.html?utm_source=olx")
    source = olx.parse_ad(ad).source
    assert source.url == "https://www.olx.pt/d/anuncio/ad-ID1.html"
    assert (source.syndicated_from, source.syndicated_url) == (
        "standvirtual",
        "https://www.standvirtual.com/carros/anuncio/x-ID1.html",
    )


def test_dates_are_utc():
    assert olx.parse_ad(make_ad()).dates.published_at.isoformat() == "2026-12-01T09:00:00+00:00"


# ---------------------------------------------------------------- results pages
def test_unrelated_ads_shown_when_nothing_matches_are_ignored():
    """OLX pads empty results with flats, clothes..., which used to be reported as vehicles."""
    flat = make_ad(99, title="T1 mobilado em Matosinhos")
    page = olx.parse_search_page(search_page([], total=0, pages=0, expansion=[flat]), CAR)
    assert page.listings == [] and page.total == 0


def test_one_broken_ad_does_not_lose_the_others():
    page = olx.parse_search_page(search_page([{"id": 1}, make_ad(2)]), CAR)
    assert [i.id for i in page.listings] == ["olx:2"]


@pytest.mark.parametrize(
    "html",
    ["<html>new layout</html>", 'window.__PRERENDERED_STATE__= "{broken"', search_page([{"id": 1}])],
)
def test_layout_change_is_an_error_not_zero_results(html):
    with pytest.raises(SourceError):
        olx.parse_search_page(html, CAR)


def test_unexpected_json_structure_is_an_error():
    html = f"window.__PRERENDERED_STATE__= {json.dumps(json.dumps({'foo': 1}))}"
    with pytest.raises(SourceError):
        olx.parse_search_page(html, CAR)


# ---------------------------------------------------------------- URLs
def test_url_of_both_categories():
    q = SearchQuery(brand="bmw")
    newest = "?search%5Border%5D=created_at:desc"
    base = "https://www.olx.pt/carros-motos-e-barcos"
    assert olx.build_url(CAR, q) == f"{base}/carros/bmw/{newest}"
    assert olx.build_url(MOTO, q, "lisboa") == f"{base}/motociclos-scooters/bmw/lisboa/{newest}"


def test_filters_are_passed_to_olx():
    q = SearchQuery(brand="bmw", model="320", price_max=9000, year_min=2010, mileage_max=90000, fuel="diesel",
                    seller_type="private", sort=SortBy.price_asc)  # fmt: skip
    url = olx.build_url(CAR, q)
    for expected in ("price:to%5D=9000", "year:from%5D=2010", "quilometros:to%5D=90000", "=320", "=diesel", "=private", "price:asc"):
        assert expected in url


def test_never_uses_urls_forbidden_by_robots_txt():
    url = olx.build_url(CAR, SearchQuery(brand="bmw", text="touring"))
    assert "/api/" not in url and "q=" not in url


# ---------------------------------------------------------------- fetching
def test_fetch_reads_several_pages_and_removes_duplicates(fake_olx):
    fake_olx.pages = {
        "page=2": search_page([make_ad(2), make_ad(3)], total=90, pages=5),
        "/carros/": search_page([make_ad(1), make_ad(2)], total=90, pages=5),
    }
    result = olx.fetch(olx.build_url(CAR, SearchQuery(brand="bmw")), CAR, max_pages=2)
    assert sorted(i.id for i in result.listings) == ["olx:1", "olx:2", "olx:3"]
    assert (result.ads_on_site, result.pages_read, result.pages_total, result.complete) == (90, 2, 5, False)


def test_fetch_stops_at_the_last_page(fake_olx):
    """Asking for more would redirect back to page 1."""
    fake_olx.pages = {"/carros/": search_page([make_ad(1)], pages=1)}
    result = olx.fetch(olx.build_url(CAR, SearchQuery()), CAR, max_pages=3)
    assert len(fake_olx.urls) == 1 and result.complete


def test_page_number_is_added_to_existing_filters(fake_olx):
    fake_olx.pages = {"/carros/": search_page([make_ad(1)], total=80, pages=2)}
    olx.fetch(olx.build_url(CAR, SearchQuery(price_max=5000)), CAR, max_pages=2)
    assert fake_olx.urls[1] == fake_olx.urls[0] + "&page=2" and "=5000&" in fake_olx.urls[1]


def test_fetch_one(fake_olx):
    fake_olx.pages = {"ad-ID7": ad_page(make_ad(7))}
    assert olx.fetch_one("https://www.olx.pt/d/anuncio/ad-ID7.html", CAR).id == "olx:7"


def test_fetch_one_gone(fake_olx):
    fake_olx.pages = {"ad-ID7": ad_page({})}
    with pytest.raises(NotFound):
        olx.fetch_one("https://www.olx.pt/d/anuncio/ad-ID7.html", CAR)


# ---------------------------------------------------------------- catalogue file
def test_catalogue_covers_both_vehicle_types():
    assert len(olx.CATALOG["car"]) > 100 and len(olx.CATALOG["motorcycle"]) > 100
