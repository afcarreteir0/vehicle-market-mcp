"""Reading PiscaPisca, and searching it together with the other sites."""

import pytest

from app import catalog, listings, service
from app.schema import ApiError, SearchQuery, SellerType, SortBy, VehicleType
from app.sources import piscapisca as pp
from app.sources.http import NotFound, NotListed, SourceError
from tests.conftest import (
    ap_card,
    ap_search_page,
    make_ad,
    pp_ad,
    pp_ad_page,
    pp_card,
    pp_search_page,
    search_page,
    store_ads,
    store_pp_cards,
    sv_card,
    sv_search_page,
)

CAR, MOTO = VehicleType.car, VehicleType.motorcycle


# ---------------------------------------------------------------- one ad
def test_summary_of_a_car():
    item = pp.parse_card(pp_card("Rmae3"))
    v = item.vehicle
    assert (item.id, item.vehicle_type, item.status, item.summary_only) == ("piscapisca:Rmae3", CAR, "active", True)
    assert (v.brand_slug, v.model, v.model_slug, v.version) == ("bmw", "320", "320", "320 d Pack M")
    assert (v.year, v.registration_month, v.mileage_km, v.fuel, v.transmission) == (2015, 5, 150000, "diesel", "automatic")
    assert (v.body_type, v.color, v.origin) == ("estate", "black", "imported")
    assert (v.engine.displacement_cc, v.engine.power_hp, item.price.amount) == (1995, 184, 15000)
    assert (item.location.region, item.location.region_slug, item.location.city) == ("Lisboa", "lisboa", "Ramada, Odivelas")
    assert item.seller.type is SellerType.dealer
    assert (item.source.name, item.source.url) == ("piscapisca", "https://www.piscapisca.pt/carros/usados/bmw-serie-3-diesel/Rmae3")


def test_full_ad():
    item = pp.parse_ad(pp_ad())
    v = item.vehicle
    assert (item.id, item.summary_only, item.media.photo_count) == ("piscapisca:Ab1", False, 2)
    assert (v.model_slug, v.color, v.doors, v.seats, v.co2_g_km, v.origin) == ("320", "grey", "5", 5, 112, "national")
    assert item.description == "Revisões em dia.\nGPS\nLigue [phone removed]"
    assert item.dates.published_at.isoformat().startswith("2026-11-04T13:26:25")


def test_no_personal_data_is_kept():
    private = pp_card(stand=None, sellerName="", seller="Fulano Secreto")
    for item in (pp.parse_card(pp_card()), pp.parse_card(private), pp.parse_ad(pp_ad())):
        text = item.model_dump_json()
        for secret in ("Secret", "secreto", "912", "2620-999", "38.8039"):
            assert secret not in text


def test_private_seller():
    assert pp.parse_card(pp_card(stand=None, seller="Fulano")).seller.type is SellerType.private
    assert pp.parse_ad(pp_ad(sellerType="Particular")).seller.type is SellerType.private


def test_missing_values_are_null_not_guessed():
    card = pp_card(price=0, engineDisplacementCc=None, powerHp=0, serie=None, color=None, fuel="Vapor", standLocation={"city": "Massamá", "district": ""})
    item = pp.parse_card(card)
    v = item.vehicle
    assert (v.engine.displacement_cc, v.engine.power_hp, v.version, v.color, v.fuel, item.price.amount) == (None,) * 6
    assert (item.location.region, item.location.region_slug, item.location.city) == (None, None, "Massamá")


def test_numbers_with_decimals_do_not_lose_the_ad():
    assert pp.parse_card(pp_card(kms=379.27)).vehicle.mileage_km == 379


def test_mileage_piscapisca_does_not_trust_is_null():
    assert pp.parse_card(pp_card(kms=43, kmsInValidation=True)).vehicle.mileage_km is None


@pytest.mark.parametrize("segment", ["Familiar", "Executivo", "Desportivo", "Comerciais"])
def test_market_segments_are_not_body_types(segment):
    assert pp.parse_card(pp_card(vehicleType=segment)).vehicle.body_type is None


def test_the_date_of_the_photo_is_not_given_as_the_date_of_the_ad():
    item = pp.parse_card(pp_card())
    assert item.dates.published_at is None and item._sort_date.isoformat() == "2026-12-01T10:00:00+00:00"
    assert "sort_date" not in item.model_dump_json()
    assert pp.parse_card(pp_card(thumbnail="https://static.example/no-date.jpg"))._sort_date is None


# ---------------------------------------------------------------- results pages
def test_promoted_ads_are_not_results():
    page = pp.parse_search_page(pp_search_page([pp_card("Ab1")]))
    assert [i.id for i in page.listings] == ["piscapisca:Ab1"]


def test_no_results():
    page = pp.parse_search_page(pp_search_page([], pages=0))
    assert (page.listings, page.total, page.pages) == ([], 0, 0)


def test_one_broken_ad_does_not_lose_the_others():
    page = pp.parse_search_page(pp_search_page([{"id": "x"}, pp_card("Ab2")]))
    assert [i.id for i in page.listings] == ["piscapisca:Ab2"]


@pytest.mark.parametrize(
    "html",
    [
        "<html>new layout</html>",
        '<script id="ng-state">{broken</script>',
        '<script id="ng-state">{}</script>',
        '<script id="ng-state">[]</script>',
        pp_search_page([{"id": "x"}]),
        pp_search_page([], COUNT_VEHICLES=None),  # what it answers to a filter it doesn't understand
    ],
)
def test_layout_change_is_an_error_not_zero_results(html):
    with pytest.raises(SourceError):
        pp.parse_search_page(html)


def test_district_is_taken_from_the_search_when_the_ad_does_not_say_it():
    nowhere, porto = {"city": "Massamá", "district": ""}, {"city": "Porto", "district": "Porto"}
    cards = [pp_card("Ab1", standLocation=nowhere), pp_card("Ab2", standLocation=porto)]
    html = pp_search_page(cards, path="/carros/bmw/lisboa", suffix="BMW usados - Lisboa")
    assert [i.location.region_slug for i in pp.parse_search_page(html).listings] == ["lisboa", "porto"]


def test_model_is_taken_from_the_search_when_the_version_does_not_say_it():
    cards = [pp_card("Ab1", serie="Touring Pack M"), pp_card("Ab2", serie="318 d")]
    found = pp.parse_search_page(pp_search_page(cards, path="/carros/bmw/serie-3/320")).listings
    assert [i.vehicle.model_slug for i in found] == ["320", "318"]


# ---------------------------------------------------------------- names
@pytest.mark.parametrize(
    "query, path",
    [
        (dict(brand="volkswagen-vw", model="golf"), "/carros/volkswagen/golf?"),
        (dict(brand="bmw", model="serie-3"), "/carros/bmw/serie-3?"),
        (dict(brand="bmw", model="320"), "/carros/bmw/serie-3/320?"),  # not their odd page "3-20"
        (dict(brand="bmw", model="315"), "/carros/bmw/serie-3?"),  # no page of its own: read all the family's
        (dict(brand="bmw", model="x1"), "/carros/bmw/x1?"),
        (dict(brand="mercedes-benz", model="a-180"), "/carros/mercedes-benz/classe-a/180?"),
        (dict(brand="mercedes-benz", model="classe-gla"), "/carros/mercedes-benz/gla?"),
        (dict(brand="mercedes-benz", model="classe-m"), "/carros/mercedes-benz/classe-m?"),
        ({}, "/carros?"),
    ],
)
def test_our_names_become_theirs(query, path):
    assert path in pp.build_url(CAR, SearchQuery(**query))


@pytest.mark.parametrize(
    "brand, model, version, slug",
    [
        ("BMW", "Série 3", "320e, Cx. A., 204cv", "320"),
        ("BMW", "Série 3", "318 Gran Turismo d Auto", "318-gran-turismo"),
        ("BMW", "Série 3", "M3 Competition", "m3"),
        ("BMW", "Série 3", "Touring", "serie-3"),
        ("Mercedes-Benz", "Classe A", "A 180 d", "a-180"),
        ("Mercedes-Benz", "Classe A", "180 d Style", "a-180"),
        ("Mercedes-Benz", "Classe A", "A 45 AMG 4-Matic", "a-45-amg"),
        ("Mercedes-Benz", "Classe C", "3.0 CDI", "classe-c"),  # an engine size, not a C 30
        ("Mercedes-Benz", "GLA", "200 d", "gla-200"),
        ("Volkswagen", "Golf", "1.6 TDI", "golf"),
        ("Marca Nova", "Modelo Novo", "1.0", "modelo-novo"),
    ],
)
def test_their_names_become_ours(brand, model, version, slug):
    assert pp.parse_card(pp_card(brand=brand, model=model, serie=version)).vehicle.model_slug == slug


def test_catalogue_has_what_only_piscapisca_lists():
    assert catalog.resolve_brand(CAR, "Farizon").slug == "farizon"
    brands = [b.slug for b in catalog.brands(CAR)]
    assert len(brands) == len(set(brands)) and "volkswagen" not in brands


def test_not_on_this_site():
    for vehicle_type, query in (
        (MOTO, {}),
        (CAR, dict(brand="no-such-brand")),
        (CAR, dict(brand="bmw", model="no-such-model")),
        (CAR, dict(body_type="sedan")),
    ):
        with pytest.raises(NotListed):
            pp.build_url(vehicle_type, SearchQuery(**query))


# ---------------------------------------------------------------- requests
def test_filters_are_passed_to_piscapisca():
    q = SearchQuery(brand="bmw", price_min=1000, price_max=9000, year_min=2010, year_max=2015, mileage_max=90000, fuel="hybrid",
                    transmission="automatic", body_type="suv", displacement_min=1900, displacement_max=2100, power_min=150,
                    seller_type="private", sort=SortBy.price_asc)  # fmt: skip
    url = pp.build_url(CAR, q)
    for expected in ("preco-de=1000", "preco-ate=9000", "ano-de=2010", "ano-ate=2015", "km-ate=90000", "cilindrada-de=1900",
                     "cilindrada-ate=2100", "potencia-de=150", "negociar-com=PRIVATE", "combustivel=H%C3%ADbrido%20a%20gasolina",
                     "combustivel=H%C3%ADbrido%20a%20diesel", "caixa=Autom%C3%A1tica", "tipo-veiculo=SUV%20e%20TT", "ordem=price%7CASC"):  # fmt: skip
        assert expected in url


@pytest.mark.parametrize("sort", list(SortBy))
def test_every_order_is_supported(sort):
    assert "ordem=" in pp.build_url(CAR, SearchQuery(sort=sort))


def test_districts():
    assert "/carros/castelo-branco?" in pp.build_url(CAR, SearchQuery(), "castelobranco")
    assert "/carros/bmw/lisboa?" in pp.build_url(CAR, SearchQuery(brand="bmw"), "lisboa")


def test_fetch_reads_several_pages_and_removes_duplicates(fake_sites):
    fake_sites.pages = {
        "page=2": pp_search_page([pp_card("Ab2"), pp_card("Ab3")], total=50, pages=3),
        "/carros/bmw": pp_search_page([pp_card("Ab1"), pp_card("Ab2")], total=50, pages=3),
    }
    result = pp.fetch(pp.build_url(CAR, SearchQuery(brand="bmw")), CAR, max_pages=2)
    assert sorted(i.id for i in result.listings) == ["piscapisca:Ab1", "piscapisca:Ab2", "piscapisca:Ab3"]
    assert (result.ads_on_site, result.pages_read, result.pages_total, result.complete) == (50, 2, 3, False)


def test_ads_beyond_the_last_page_piscapisca_shows_make_it_incomplete(fake_sites):
    fake_sites.pages = {"/carros": pp_search_page([pp_card()], path="/carros", total=58_000)}
    assert not pp.fetch(pp.build_url(CAR, SearchQuery()), CAR, max_pages=1).complete


def test_parts_of_the_address_that_piscapisca_ignores_are_noticed(fake_sites):
    """It would show every BMW instead."""
    fake_sites.pages = {"/carros/bmw/x1": pp_search_page([pp_card()], path="/carros/bmw")}
    with pytest.raises(NotFound):
        pp.fetch(pp.build_url(CAR, SearchQuery(brand="bmw", model="x1")), CAR, max_pages=1)


@pytest.mark.parametrize("query", [{}, dict(brand="bmw"), dict(brand="bmw", model="x1"), dict(brand="bmw", model="320")])
def test_places_without_a_page_are_not_even_asked_for(query):
    with pytest.raises(NotFound):
        pp.fetch(pp.build_url(CAR, SearchQuery(**query), "estoril"), CAR, max_pages=1)


@pytest.mark.parametrize("region", catalog.REGIONS, ids=lambda r: r.slug)
def test_every_region_has_a_page(region):
    for query in ({}, dict(brand="bmw", model="320")):
        pp._check_place(pp.build_url(CAR, SearchQuery(**query), region.slug))


def test_city_without_a_page_searches_the_whole_country_and_says_so(fake_sites):
    cascais = {"city": "Estoril", "district": "Lisboa", "county": "Cascais"}
    cards = [pp_card("Ab1"), pp_card("Ab2", standLocation=cascais)]
    fake_sites.pages = {"/carros/bmw/serie-3/320?": pp_search_page(cards, path="/carros/bmw/serie-3/320")}
    result = find(source="piscapisca", model="320", city="Estoril")
    assert [i.id for i in result.results] == ["piscapisca:Ab2"] and "Estoril" in result.meta.warnings[0]


def test_ads_announced_but_not_shown_is_an_error(fake_sites):
    fake_sites.pages = {"/carros/bmw": pp_search_page([], total=7)}
    with pytest.raises(SourceError):
        pp.fetch(pp.build_url(CAR, SearchQuery(brand="bmw")), CAR, max_pages=1)


AD_URL = "https://www.piscapisca.pt/carros/usados/bmw-serie-3-diesel/Ab1"


@pytest.mark.parametrize(
    "html, error",
    [
        (pp_search_page([pp_card()]), NotFound),  # a sold ad that redirects to a search
        ('<script id="ng-state">{"other": 1}</script>', SourceError),
        (pp_ad_page({"id": "Ab1"}), SourceError),
        (pp_ad_page(pp_ad("Other")), SourceError),
    ],
)
def test_fetch_one_problems(fake_sites, html, error):
    fake_sites.pages = {AD_URL: html}
    with pytest.raises(SourceError) as caught:
        pp.fetch_one(AD_URL, CAR)
    assert type(caught.value) is error


# ---------------------------------------------------------------- together with the other sites
BMW = {"category_id": "carros", "make_model_engine_code": "bmw"}


def find(**kw):
    return service.search(SearchQuery(**{"vehicle_type": "car", "brand": "bmw", **kw}))


def test_all_sites_are_searched(fake_sites):
    fake_sites.pages = {
        "olx.pt": search_page([make_ad(1, price=9000)]),
        "standvirtual.com": sv_search_page([sv_card(2, price=8000)], BMW),
        "piscapisca.pt": pp_search_page([pp_card("Ab3", price=7000)]),
        "auto.pt": ap_search_page([ap_card("Ab4", price=6000)]),
    }
    result = find(sort="price_asc")
    assert [i.id for i in result.results] == ["autopt:Ab4", "piscapisca:Ab3", "standvirtual:2", "olx:1"]
    assert [s.source for s in result.meta.sources] == ["olx", "standvirtual", "piscapisca", "autopt"]


def test_only_piscapisca(fake_sites):
    fake_sites.pages = {"piscapisca.pt": pp_search_page([pp_card("Ab3")])}
    assert [i.id for i in find(source="piscapisca").results] == ["piscapisca:Ab3"]


def test_piscapisca_down_does_not_affect_the_others(fake_sites):
    fake_sites.pages = {
        "olx.pt": search_page([make_ad(1)]),
        "standvirtual.com": sv_search_page([], BMW),
        "piscapisca.pt": SourceError("HTTP 403"),
        "auto.pt": ap_search_page([]),
    }
    result = find()
    assert [i.id for i in result.results] == ["olx:1"]
    assert any("Não foi possível ler a PiscaPisca" in w and "HTTP 403" in w for w in result.meta.warnings)


def test_motorcycles_skip_piscapisca_quietly(fake_sites):
    fake_sites.pages = {
        "olx.pt": search_page([make_ad(5, kind="moto")]),
        "standvirtual.com": sv_search_page([], {"category_id": "motos", "make_model_engine_code": "yamaha"}),
        "auto.pt": ap_search_page([], "/motas-usadas/yamaha"),
    }
    result = find(vehicle_type="motorcycle", brand="yamaha")
    assert result.meta.warnings == [] and not any("piscapisca" in url for url in fake_sites.urls)


def test_asking_piscapisca_for_motorcycles_says_why_there_are_none():
    result = find(vehicle_type="motorcycle", brand="yamaha", source="piscapisca")
    assert result.meta.total == 0 and "só tem carros" in result.meta.warnings[0]


def test_unsupported_body_type_is_a_warning(fake_sites):
    fake_sites.pages = {"olx.pt": search_page([]), "standvirtual.com": SourceError("HTTP 503")}
    assert any("A PiscaPisca não indica" in w for w in find(body_type="sedan").meta.warnings)


def test_family_of_models_finds_every_member():
    store_pp_cards([pp_card("Ab1"), pp_card("Ab2", serie="Touring"), pp_card("Ab3", model="Série 5", serie="520 d")])
    assert sorted(i.id for i in find(refresh="never", model="Série 3").results) == ["piscapisca:Ab1", "piscapisca:Ab2"]
    assert [i.id for i in find(refresh="never", model="320").results] == ["piscapisca:Ab1"]


def test_both_locality_and_municipality_are_found():
    store_pp_cards([pp_card("Ab1")])
    for city in ("Ramada", "odivelas"):
        assert find(refresh="never", city=city).meta.total == 1


def test_newest_first_mixes_the_sites():
    """PiscaPisca's search results have no date: they must not all end up last."""
    photo = "https://static.example/m_bmw-20261202090000000.jpg"
    store_ads([make_ad(1, createdTime="2026-12-03T00:00:00+00:00"), make_ad(2, createdTime="2026-12-01T00:00:00+00:00")])
    store_pp_cards([pp_card("Ab3", thumbnail=photo)])
    assert [i.id for i in find(refresh="never").results] == ["olx:1", "piscapisca:Ab3", "olx:2"]


def test_reading_the_full_ad_gives_its_real_date_and_keeps_the_month(fake_sites):
    store_pp_cards([pp_card("Ab1")])
    fake_sites.pages = {AD_URL: pp_ad_page(pp_ad("Ab1"))}
    item = service.get_listing("piscapisca:Ab1").listing
    assert item.description and not item.summary_only
    assert item.dates.published_at.day == 4 and item.vehicle.registration_month == 5

    store_pp_cards([pp_card("Ab1", price=13900)])  # seen again in a search
    item = listings.get("piscapisca:Ab1")
    assert (item.price.amount, item.summary_only, item.dates.published_at.day) == (13900, False, 4)


def test_reading_the_full_ad_does_not_lose_the_district_of_the_search(fake_sites):
    nowhere = {"city": "Massamá", "district": ""}
    html = pp_search_page([pp_card("Ab1", standLocation=nowhere)], path="/carros/bmw/lisboa", suffix="BMW usados - Lisboa")
    listings.upsert(pp.parse_search_page(html).listings)
    fake_sites.pages = {AD_URL: pp_ad_page(pp_ad("Ab1", sellerInfo={"address": nowhere}))}
    service.get_listing("piscapisca:Ab1")
    assert find(refresh="never", region="Lisboa").meta.total == 1


def test_sold_ad_is_marked_removed(fake_sites):
    store_pp_cards([pp_card("Ab1")])
    fake_sites.pages = {AD_URL: NotFound("gone")}
    assert service.get_listing("piscapisca:Ab1").listing.status == "removed"


def test_unknown_brand_is_still_an_error():
    with pytest.raises(ApiError):
        find(brand="Farizonn")
