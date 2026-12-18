"""Reading Standvirtual, and searching it together with OLX."""

import pytest

from app import catalog, listings, service
from app.schema import ApiError, Refresh, SearchQuery, SellerType, SortBy, VehicleType
from app.sources import olx
from app.sources import standvirtual as sv
from app.sources.http import NotFound, NotListed, SourceError
from tests.conftest import (
    make_ad,
    search_page,
    store_ads,
    store_sv_cards,
    sv_ad,
    sv_ad_page,
    sv_card,
    sv_search_page,
)

CAR, MOTO = VehicleType.car, VehicleType.motorcycle


@pytest.fixture(autouse=True)
def two_sites(monkeypatch):
    """OLX and Standvirtual only: more sites would just be noise here."""
    monkeypatch.setattr(service, "SOURCES", {olx.NAME: olx, sv.NAME: sv})


# ---------------------------------------------------------------- one ad
def test_summary_of_a_car():
    item = sv.parse_card(sv_card(8097), CAR)
    v = item.vehicle
    assert (item.id, item.vehicle_type, item.status, item.summary_only) == ("standvirtual:8097", CAR, "active", True)
    assert (v.brand, v.brand_slug, v.model, v.model_slug, v.version) == ("BMW", "bmw", "320", "320", "d Pack M")
    assert (v.year, v.mileage_km, v.fuel, v.transmission, v.origin) == (2015, 150000, "diesel", "automatic", "national")
    assert (v.engine.displacement_cc, v.engine.power_hp) == (1995, 184)
    assert (item.price.amount, item.price.currency) == (15000, "EUR")
    assert (item.location.region, item.location.region_slug, item.location.city) == ("Lisboa", "lisboa", "Cascais e Estoril")
    assert item.seller.type is SellerType.dealer
    assert (item.source.name, item.source.url) == ("standvirtual", "https://www.standvirtual.com/carros/anuncio/ad-ID88097.html")
    assert item.dates.published_at.isoformat() == "2026-12-01T09:00:00+00:00"


def test_full_ad():
    item = sv.parse_ad(sv_ad(8097), CAR)
    v = item.vehicle
    assert (item.id, item.summary_only, item.media.photo_count) == ("standvirtual:8097", False, 2)
    assert (v.body_type, v.color, v.doors, v.seats, v.condition, v.registration_month) == ("estate", "grey", "5", 5, "used", 3)
    assert item.description.startswith("Revisões em dia.\n")
    assert item.price.negotiable is False and item.seller.type is SellerType.private
    assert item.location.city == "Oeiras"
    assert item.dates.published_at.isoformat() == "2026-11-04T13:26:25+00:00"  # not when it was last bumped


@pytest.mark.parametrize("theirs, ours", [("PRIVATE", "private"), ("PROFESSIONAL", "dealer"), ("STAND", "dealer")])
def test_seller_type_of_a_full_ad(theirs, ours):
    assert sv.parse_ad(sv_ad(seller={"type": theirs}), CAR).seller.type == ours


def test_motorcycle_has_an_exact_engine_size():
    v = sv.parse_card(sv_card(1, "moto"), MOTO).vehicle
    assert (v.model_slug, v.version, v.engine.displacement_cc, v.engine.displacement_min_cc) == ("tracer", "700", 700, 700)


def test_missing_values_are_null_not_guessed():
    card = sv_card(params=dict.fromkeys(("mileage", "version", "engine_capacity", "fuel_type", "origin")))
    v = sv.parse_card(card, CAR).vehicle
    assert (v.mileage_km, v.version, v.engine.displacement_cc, v.fuel, v.origin, v.color) == (None,) * 6


def test_no_personal_data_is_kept():
    for item in (sv.parse_card(sv_card(), CAR), sv.parse_ad(sv_ad(), CAR)):
        text = item.model_dump_json()
        for secret in ("Secreto", "secreto", "912 345 678", "11-AA-22", "c2VjcmV0", "38.7"):
            assert secret not in text


def test_ad_that_is_not_active_is_removed():
    assert sv.parse_ad(sv_ad(status="EXPIRED"), CAR).status == "removed"


# ---------------------------------------------------------------- results pages
def test_filters_that_summaries_do_not_mention_are_taken_from_the_search():
    applied = {"filter_enum_body_type": "combi", "filter_enum_fuel_type": ["hibride-gaz", "hibride-diesel"]}
    html = sv_search_page([sv_card(params={"fuel_type": None})], applied)
    v = sv.parse_search_page(html, CAR).listings[0].vehicle
    assert (v.body_type, v.fuel) == ("estate", "hybrid")

    html = sv_search_page([sv_card(1, "moto")], {"filter_enum_gearbox": ["automatic-dct", "automatic-cvt"]})
    assert sv.parse_search_page(html, MOTO).listings[0].vehicle.transmission == "automatic"


def test_what_the_ad_says_wins_over_the_search():
    html = sv_search_page([sv_card()], {"filter_enum_fuel_type": "gaz"})
    assert sv.parse_search_page(html, CAR).listings[0].vehicle.fuel == "diesel"


def test_a_broadened_search_is_zero_results():
    page = sv.parse_search_page(sv_search_page([sv_card()], relaxed=True), CAR)
    assert (page.listings, page.total) == ([], 0)


def test_one_broken_ad_does_not_lose_the_others():
    page = sv.parse_search_page(sv_search_page([{"node": {"id": "1"}}, sv_card(2)]), CAR)
    assert [i.id for i in page.listings] == ["standvirtual:2"]


@pytest.mark.parametrize(
    "html",
    [
        "<html>new layout</html>",
        '<script id="__NEXT_DATA__">{broken</script>',
        '<script id="__NEXT_DATA__">{"props": {}}</script>',
        '<script id="__NEXT_DATA__">{"props": {"pageProps": {"urqlState": {}}}}</script>',
        sv_search_page([{"node": {"id": "1"}}]),
    ],
)
def test_layout_change_is_an_error_not_zero_results(html):
    with pytest.raises(SourceError):
        sv.parse_search_page(html, CAR)


# ---------------------------------------------------------------- names
@pytest.mark.parametrize(
    "vehicle_type, query, path",
    [
        (CAR, dict(brand="volkswagen-vw", model="golf"), "/carros/vw/golf?"),
        (MOTO, dict(brand="yamaha", model="mt-07"), "/motos/yamaha/mt-07?"),
        (CAR, dict(brand="bmw", model="320"), "/carros/bmw/320?search%5Bfilter_enum_engine_code%5D=serie-3"),
        (CAR, dict(brand="bmw", model="serie-3"), "/carros/bmw?search%5Bfilter_enum_engine_code%5D=serie-3"),
        (CAR, {}, "/carros?"),
    ],
)
def test_our_names_become_theirs(vehicle_type, query, path):
    assert path in sv.build_url(vehicle_type, SearchQuery(**query))


def test_their_names_become_ours():
    v = sv.parse_card(sv_card(params={"make": ("vw", "VW"), "model": ("golf", "Golf"), "engine_code": None}), CAR).vehicle
    assert (v.brand, v.brand_slug, v.model_slug) == ("Volkswagen", "volkswagen-vw", "golf")


def test_catalogue_has_what_only_one_site_lists():
    assert catalog.resolve_brand(CAR, "KGM").slug == "kgm"
    yamaha = catalog.resolve_brand(MOTO, "Yamaha")
    assert catalog.resolve_model(MOTO, yamaha, "Tracer").slug == "tracer"
    brands = [b.slug for b in catalog.brands(CAR)]
    assert len(brands) == len(set(brands)) and "vw" not in brands


def test_not_on_this_site():
    with pytest.raises(NotListed):
        sv.build_url(MOTO, SearchQuery(brand="tomos"))
    with pytest.raises(NotListed):
        sv.build_url(MOTO, SearchQuery(brand="yamaha", model="no-such-model"))


def test_model_with_a_version_says_how_to_search_for_it():
    with pytest.raises(ApiError) as error:
        service.find(SearchQuery(vehicle_type="motorcycle", brand="yamaha", model="Tracer 700"))
    assert "model='Tracer' com text='700'" in error.value.message


# ---------------------------------------------------------------- requests
def test_filters_are_passed_to_standvirtual():
    q = SearchQuery(brand="bmw", price_max=9000, year_min=2010, mileage_max=90000, fuel="hybrid", body_type="estate",
                    displacement_min=1900, power_min=150, seller_type="private", sort=SortBy.price_asc)  # fmt: skip
    url = sv.build_url(CAR, q)
    for expected in ("price:to%5D=9000", "registration_year:from%5D=2010", "mileage:to%5D=90000", "=hibride-gaz", "=hibride-diesel",
                     "=combi", "capacity:from%5D=1900", "power:from%5D=150", "=private", "price:asc"):  # fmt: skip
        assert expected in url


def test_place():
    assert "/carros/bmw/lisboa?" in sv.build_url(CAR, SearchQuery(brand="bmw", region="lisboa"), "lisboa")
    url = sv.build_url(CAR, SearchQuery(city="Cascais"), "cascais")
    assert "/carros/cascais?" in url and "dist" in url


def test_fetch_reads_several_pages_and_removes_duplicates(fake_sites):
    applied = {"category_id": "carros", "make_model_engine_code": "bmw"}
    fake_sites.pages = {
        "page=2": sv_search_page([sv_card(2), sv_card(3)], applied, total=90),
        "/carros/bmw": sv_search_page([sv_card(1), sv_card(2)], applied, total=90),
    }
    result = sv.fetch(sv.build_url(CAR, SearchQuery(brand="bmw")), CAR, max_pages=2)
    assert sorted(i.id for i in result.listings) == ["standvirtual:1", "standvirtual:2", "standvirtual:3"]
    assert (result.ads_on_site, result.pages_read, result.pages_total, result.complete) == (90, 2, 3, False)


def test_fetch_without_results(fake_sites):
    fake_sites.pages = {"/carros": sv_search_page([], {"category_id": "carros"})}
    result = sv.fetch(sv.build_url(CAR, SearchQuery()), CAR, max_pages=3)
    assert (result.listings, result.complete, len(fake_sites.urls)) == ([], True, 1)


@pytest.mark.parametrize(
    "query, location, applied, error",
    [
        (dict(brand="bmw", price_max=9000), None, {"make_model_engine_code": "bmw"}, SourceError),
        (dict(brand="bmw", model="320"), None, {"make_model_engine_code": "bmw"}, SourceError),
        (dict(brand="bmw"), "estoril", {"make_model_engine_code": "bmw"}, NotFound),
    ],
)
def test_parts_of_a_search_that_standvirtual_ignores_are_noticed(fake_sites, query, location, applied, error):
    """It would show everything else instead."""
    fake_sites.pages = {"standvirtual": sv_search_page([sv_card()], {"category_id": "carros", **applied})}
    with pytest.raises(error):
        sv.fetch(sv.build_url(CAR, SearchQuery(**query), location), CAR, max_pages=1)


def test_fetch_one_without_data_is_an_error(fake_sites):
    fake_sites.pages = {"ad-ID87": sv_ad_page(None)}
    with pytest.raises(SourceError):
        sv.fetch_one("https://www.standvirtual.com/carros/anuncio/ad-ID87.html", CAR)


# ---------------------------------------------------------------- both sites together
BMW = {"category_id": "carros", "make_model_engine_code": "bmw"}


def both(olx_ads: list[dict], sv_cards: list[dict]) -> dict:
    return {"olx.pt": search_page(olx_ads), "standvirtual.com": sv_search_page(sv_cards, BMW)}


def syndicated(ad_id: int, sv_id: int) -> dict:
    """An OLX ad that is really the Standvirtual ad ``sv_id``."""
    url = sv_card(sv_id)["node"]["url"] + "?utm_source=olx"
    return make_ad(ad_id, partner={"code": "standvirtual"}, externalUrl=url)


def find(**kw):
    return service.search(SearchQuery(vehicle_type="car", brand="bmw", **kw))


def test_both_sites_are_searched(fake_sites):
    fake_sites.pages = both([make_ad(1, price=9000)], [sv_card(2, price=8000)])
    result = find(sort="price_asc")
    assert [i.id for i in result.results] == ["standvirtual:2", "olx:1"]
    assert [(s.source, s.complete) for s in result.meta.sources] == [("olx", True), ("standvirtual", True)]


def test_an_ad_on_both_sites_is_returned_once(fake_sites):
    fake_sites.pages = both([syndicated(1, sv_id=7)], [sv_card(7), sv_card(8)])
    result = find()
    assert sorted(i.id for i in result.results) == ["olx:1", "standvirtual:8"] and result.meta.total == 2


def test_the_original_is_returned_when_only_it_matches():
    store_ads([syndicated(1, sv_id=7)])
    store_sv_cards([sv_card(7, price=9000)])  # cheaper than its copy on OLX
    assert [i.id for i in find(refresh="never", price_max=10000).results] == ["standvirtual:7"]


def test_one_site_only(fake_sites):
    fake_sites.pages = both([syndicated(1, sv_id=7)], [sv_card(7)])
    assert [i.id for i in find(source="standvirtual").results] == ["standvirtual:7"]
    assert all("standvirtual.com" in url for url in fake_sites.urls)


@pytest.mark.parametrize("down, up", [("olx.pt", "standvirtual:2"), ("standvirtual.com", "olx:1")])
def test_one_site_down_does_not_affect_the_other(fake_sites, down, up):
    fake_sites.pages = both([make_ad(1)], [sv_card(2)]) | {down: SourceError("HTTP 403")}
    result = find()
    assert [i.id for i in result.results] == [up] and "HTTP 403" in result.meta.warnings[0]


def test_both_sites_down_is_an_error(fake_sites):
    fake_sites.pages = {"http": SourceError("HTTP 503")}
    with pytest.raises(ApiError) as error:
        find()
    assert error.value.code == "source_unavailable"


def test_brand_or_model_of_one_site_only(fake_sites):
    tracer = {"category_id": "motos", "make_model_engine_code": "yamaha|tracer"}
    fake_sites.pages = {"standvirtual.com": sv_search_page([sv_card(1, "moto")], tracer)}
    result = service.search(SearchQuery(vehicle_type="motorcycle", brand="yamaha", model="tracer"))
    assert [i.id for i in result.results] == ["standvirtual:1"]
    assert "A OLX não tem o modelo 'tracer'" in result.meta.warnings[0] and "text=" in result.meta.warnings[0]


def test_brand_not_on_the_only_site_asked_for_is_no_results():
    result = service.search(SearchQuery(brand="KGM", source="olx"))
    assert result.meta.total == 0 and "KGM".lower() in result.meta.warnings[0]


def test_family_of_models(fake_sites):
    fake_sites.pages = {
        "olx.pt": search_page([make_ad(1), make_ad(2, params={"modelo": "520"})]),
        "standvirtual.com": sv_search_page([sv_card(3)], BMW | {"make_model_engine_code": "bmw|serie-3"}),
    }
    assert sorted(i.id for i in find(model="Série 3").results) == ["olx:1", "standvirtual:3"]
    olx_url = next(url for url in fake_sites.urls if "olx.pt" in url)
    assert "=316&" in olx_url and "=320&" in olx_url and "=520" not in olx_url


def test_text_is_searched_in_titles_and_versions():
    store_sv_cards([sv_card(1), sv_card(2, title="BMW 320", params={"version": ("ver-x", "xDrive")})])
    assert [i.id for i in find(refresh="never", text="xdrive").results] == ["standvirtual:2"]


# ---------------------------------------------------------------- summaries and full ads
def full(ad_id: int = 1, **kw) -> None:
    listings.upsert([sv.parse_ad(sv_ad(ad_id, **kw), CAR)])


def test_get_listing_reads_the_full_ad_once(fake_sites):
    store_sv_cards([sv_card(1)])
    fake_sites.pages = {"ad-ID81": sv_ad_page(sv_ad(1))}
    first, second = service.get_listing("standvirtual:1"), service.get_listing("standvirtual:1")
    assert first.listing.description and not first.listing.summary_only
    assert second.listing == first.listing and len(fake_sites.urls) == 1


def test_get_listing_without_refresh_stays_a_summary():
    store_sv_cards([sv_card(1)])
    assert service.get_listing("standvirtual:1", Refresh.never).listing.summary_only


def test_a_later_search_does_not_erase_the_full_ad():
    full(1)
    store_sv_cards([sv_card(1, price=13900)])
    item = listings.get("standvirtual:1")
    assert (item.summary_only, item.media.photo_count, item.vehicle.body_type) == (False, 2, "estate") and item.description
    assert item.price.amount == 13900 and [p.amount for p in listings.price_history("standvirtual:1")] == [15000, 13900]


def test_a_later_search_does_not_erase_what_a_filtered_one_taught_us():
    html = sv_search_page([sv_card(1)], {"filter_enum_body_type": "combi"})
    listings.upsert(sv.parse_search_page(html, CAR).listings)
    store_sv_cards([sv_card(1)])
    assert [i.id for i in find(refresh="never", body_type="estate").results] == ["standvirtual:1"]


def test_sold_ad_is_marked_removed(fake_sites):
    store_sv_cards([sv_card(1)])
    fake_sites.pages = {"ad-ID81": NotFound("gone")}
    assert service.get_listing("standvirtual:1").listing.status == "removed"


# ---------------------------------------------------------------- both sites at once
def test_search_uses_both_sites(fake_sites):
    fake_sites.pages = both([make_ad(1)], [sv_card(2)])
    ids = service.find(SearchQuery(vehicle_type=VehicleType.car, brand="BMW")).ids
    assert sorted(i.split(":")[0] for i in ids) == ["olx", "standvirtual"]
