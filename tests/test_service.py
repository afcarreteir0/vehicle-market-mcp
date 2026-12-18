"""Searching: names -> scrape -> database."""

import pytest

from app import catalog, config, listings, service
from app.listings import connect
from app.schema import ApiError, Refresh, SearchQuery, VehicleType
from app.sources.http import NotFound, SourceError
from tests.conftest import ad_page, make_ad, search_page, store_ads

CAR, MOTO = VehicleType.car, VehicleType.motorcycle


def stored(**kw) -> list[str]:
    """Ids found using stored ads only."""
    return sorted(service.find(SearchQuery(refresh="never", **kw)).ids)


# ---------------------------------------------------------------- names
@pytest.mark.parametrize(
    "vehicle_type, text, slug",
    [
        (CAR, "bmw", "bmw"),
        (CAR, "VW", "volkswagen-vw"),
        (CAR, "Volkswagen", "volkswagen-vw"),
        (CAR, "mercedes", "mercedes-benz"),
        (CAR, "Citroen", "citroen"),
        (CAR, "Alfa Romeo", "alfa-romeo"),
        (MOTO, "harley", "harley-davidson"),
    ],
)
def test_brand_names(vehicle_type, text, slug):
    assert catalog.resolve_brand(vehicle_type, text).slug == slug


def test_model_names_ignore_punctuation():
    yamaha = catalog.resolve_brand(MOTO, "yamaha")
    assert {catalog.resolve_model(MOTO, yamaha, t).slug for t in ("MT-07", "mt07", "Mt 07")} == {"mt-07"}


def test_regions():
    assert catalog.resolve_region("Castelo Branco").slug == "castelobranco"
    assert catalog.resolve_region("évora").slug == "evora"


@pytest.mark.parametrize(
    "query, code, suggestion",
    [
        (dict(brand="Yamha"), "unknown_brand", "Yamaha"),
        (dict(vehicle_type="car", brand="vw", model="Golff"), "unknown_model", "Golf"),
        (dict(region="Lisbon"), "unknown_region", "Lisboa"),
    ],
)
def test_typos_are_errors_with_suggestions(query, code, suggestion):
    with pytest.raises(ApiError) as error:
        service.find(SearchQuery(**query))
    assert error.value.code == code and suggestion in error.value.suggestions


def test_brand_of_both_types_searches_both_and_others_only_one():
    assert set(service.resolve(SearchQuery(brand="BMW"))) == {CAR, MOTO}
    assert set(service.resolve(SearchQuery(brand="Audi"))) == {CAR}
    assert set(service.resolve(SearchQuery(brand="BMW", model="R 1250 GS"))) == {MOTO}


# ---------------------------------------------------------------- filters
def test_cars_and_motorcycles_are_searched_together_or_apart():
    store_ads([make_ad(1), make_ad(2, kind="moto")])
    assert stored() == ["olx:1", "olx:2"]
    assert stored(vehicle_type="car") == ["olx:1"]
    assert stored(vehicle_type="motorcycle") == ["olx:2"]


@pytest.mark.parametrize(
    "filters, matches",
    [
        (dict(brand="bmw", model="320"), True),
        (dict(brand="bmw", model="318"), False),
        (dict(price_max=15000), True),
        (dict(price_max=14999), False),
        (dict(price_min=15001), False),
        (dict(year_min=2015, year_max=2015), True),
        (dict(year_min=2016), False),
        (dict(mileage_max=149_999), False),
        (dict(fuel="diesel"), True),
        (dict(fuel="petrol"), False),
        (dict(transmission="automatic"), True),
        (dict(transmission="manual"), False),
        (dict(body_type="estate"), True),
        (dict(power_min=185), False),
        (dict(displacement_min=1900, displacement_max=2000), True),
        (dict(displacement_min=2000), False),
        (dict(region="Lisboa", city="cascais"), True),
        (dict(region="Porto"), False),
        (dict(seller_type="dealer"), False),
        (dict(text="TOURING revisoes"), True),  # any case, no accents, title or description
        (dict(text="touring cabrio"), False),
    ],
)
def test_filters(filters, matches):
    store_ads([make_ad(1)])
    assert stored(vehicle_type="car", **filters) == (["olx:1"] if matches else [])


def test_engine_size_of_motorcycles_matches_the_advertised_range():
    store_ads([make_ad(1, kind="moto", params={"cilindrada": "mais-de-1000-cc"}), make_ad(2, kind="moto")])
    assert stored(displacement_min=1200) == ["olx:1"]
    assert stored(displacement_min=600, displacement_max=700) == ["olx:2"]


def test_automatic_includes_dct_and_cvt():
    store_ads([make_ad(1, kind="moto", params={"tipo_de_caixa": "caixa-automatica"})])
    assert stored(transmission="automatic") == ["olx:1"]


def test_unknown_values_fail_a_filter_on_them():
    store_ads([make_ad(1, params={"quilometros": None}), make_ad(2, price=None)])
    assert stored(mileage_max=200_000) == ["olx:2"] and stored(price_max=99_999) == ["olx:1"]
    assert stored() == ["olx:1", "olx:2"]


def test_ads_not_seen_for_a_while_are_left_out():
    store_ads([make_ad(1)])
    with connect() as db:
        db.execute("UPDATE listings SET last_seen_at = '2020-01-01T00:00:00+00:00'")
    assert stored() == []


# ---------------------------------------------------------------- results
def ids(**kw) -> list[str]:
    return [item.id for item in service.search(SearchQuery(refresh="never", **kw)).results]


def test_sorting():
    store_ads(
        [
            make_ad(1, price=9000, params={"year": "2012"}, createdTime="2026-12-03T00:00:00+00:00"),
            make_ad(2, price=None, params={"year": "2020"}, createdTime="2026-12-01T00:00:00+00:00"),
            make_ad(3, price=5000, params={"year": "2016"}, createdTime="2026-12-02T00:00:00+00:00"),
        ]
    )
    assert ids(sort="price_asc") == ["olx:3", "olx:1", "olx:2"]
    assert ids(sort="price_desc") == ["olx:1", "olx:3", "olx:2"]
    assert ids(sort="newest") == ids() == ["olx:1", "olx:3", "olx:2"]
    assert ids(sort="year_desc") == ["olx:2", "olx:3", "olx:1"]


def test_pagination():
    store_ads([make_ad(i) for i in range(1, 6)])
    first = service.search(SearchQuery(refresh="never", limit=2))
    last = service.search(SearchQuery(refresh="never", limit=2, offset=4))
    beyond = service.search(SearchQuery(refresh="never", limit=2, offset=50))
    assert (first.meta.total, first.meta.returned, first.meta.next_offset) == (5, 2, 2)
    assert (last.meta.returned, last.meta.next_offset) == (1, None)
    assert (beyond.meta.returned, beyond.meta.next_offset) == (0, None)


def test_compact_and_full_detail():
    store_ads([make_ad(1, description="palavra " * 200)])
    compact = service.search(SearchQuery(refresh="never")).results[0]
    full = service.search(SearchQuery(refresh="never", detail="full")).results[0]
    assert compact.description_truncated and len(compact.description) < 300 and len(compact.media.photos) == 1
    assert not full.description_truncated and len(full.description) > 1000 and len(full.media.photos) == 2
    assert compact.media.photo_count == 2


# ---------------------------------------------------------------- scraping
def test_search_scrapes_once_then_uses_the_cache(fake_olx):
    fake_olx.pages = {"/carros/bmw/": search_page([make_ad(1)])}
    q = SearchQuery(vehicle_type="car", brand="bmw")
    first, second = service.search(q), service.search(q)
    assert len(fake_olx.urls) == 1
    assert not first.meta.sources[0].from_cache and second.meta.sources[0].from_cache
    service.search(q.model_copy(update={"refresh": Refresh.force}))
    assert len(fake_olx.urls) == 2


def test_olx_down_with_stored_ads_is_a_warning(fake_olx):
    store_ads([make_ad(1)])
    fake_olx.pages = {"olx.pt": SourceError("HTTP 503")}
    result = service.search(SearchQuery(vehicle_type="car"))
    assert result.meta.total == 1 and "HTTP 503" in result.meta.warnings[0]


def test_olx_down_without_stored_ads_is_an_error(fake_olx):
    fake_olx.pages = {"olx.pt": SourceError("HTTP 503")}
    with pytest.raises(ApiError) as error:
        service.search(SearchQuery(vehicle_type="car"))
    assert error.value.code == "source_unavailable" and error.value.status == 502


def test_city_without_its_own_olx_page_falls_back_to_the_whole_country(fake_olx):
    fake_olx.pages = {"/estoril/": NotFound("404"), "/carros/": search_page([make_ad(1)])}
    result = service.search(SearchQuery(vehicle_type="car", city="Estoril"))
    assert result.meta.total == 1 and "Estoril" in result.meta.warnings[0]


def test_never_refresh_does_not_touch_the_network():
    assert service.search(SearchQuery(refresh="never")).meta.total == 0  # conftest forbids network access


# ---------------------------------------------------------------- one listing
def test_get_listing_returns_price_history():
    store_ads([make_ad(1, price=15000)])
    store_ads([make_ad(1, price=15000)])
    store_ads([make_ad(1, price=13900)])
    response = service.get_listing("olx:1")
    assert [p.amount for p in response.price_history] == [15000, 13900]
    assert response.listing.price.amount == 13900


def test_get_unknown_listing():
    with pytest.raises(ApiError) as error:
        service.get_listing("olx:404")
    assert error.value.status == 404


def test_sold_ad_is_marked_removed(fake_olx):
    store_ads([make_ad(1)])
    fake_olx.pages = {"ad-ID1": NotFound("gone")}
    assert service.get_listing("olx:1", Refresh.force).listing.status == "removed"
    assert stored() == []


def test_old_ad_is_checked_again(fake_olx, monkeypatch):
    store_ads([make_ad(1)])
    monkeypatch.setattr(config, "CACHE_TTL_MINUTES", -1)
    fake_olx.pages = {"ad-ID1": ad_page(make_ad(1, price=14000))}
    assert service.get_listing("olx:1").listing.price.amount == 14000


def test_unreachable_ad_is_returned_with_a_warning(fake_olx):
    store_ads([make_ad(1)])
    fake_olx.pages = {"ad-ID1": SourceError("timeout")}
    response = service.get_listing("olx:1", Refresh.force)
    assert response.listing.status == "active" and "timeout" in response.warnings[0]


def test_stored_json_round_trips():
    store_ads([make_ad(1)])
    item = listings.get("olx:1")
    assert item.vehicle.fuel == "diesel" and item.dates.first_seen_at is not None


def test_database_from_before_classification_was_removed_still_works():
    with connect() as db:
        for column in ("ad_type TEXT NOT NULL DEFAULT 'sale'", "damaged INTEGER NOT NULL DEFAULT 0", "in_sample INTEGER NOT NULL DEFAULT 1"):
            db.execute(f"ALTER TABLE listings ADD COLUMN {column}")
    store_ads([make_ad(1)])
    with connect() as db:
        db.execute("""UPDATE listings SET data = json_set(data, '$.quality', json('{"warnings": []}'))""")
    listings.init_db()
    listings.init_db()  # every start of the app: must be harmless the second time
    store_ads([make_ad(2)])
    results = service.search(SearchQuery(refresh="never")).model_dump()["results"]
    assert len(results) == 2 and not any("quality" in item for item in results)
