"""Reading Auto.PT, and searching it together with the other sites."""

from datetime import datetime, timezone

import pytest

from app import catalog, listings, service
from app.schema import ApiError, SearchQuery, SellerType, VehicleType
from app.sources import autopt as ap
from app.sources.http import NotFound, NotListed, SourceError
from tests.conftest import ap_ad_page, ap_card, ap_search_page, store_ap_cards

CAR, MOTO = VehicleType.car, VehicleType.motorcycle
URL = "https://www.auto.pt/carros-usados/bmw-320-d-pack-m-id-Ab1"


def card(*args, **kw):
    html = ap_card(*args, **kw)
    match = ap._CARD.search(html)
    return ap.parse_card(match.group(1), match.group(2), match.group(3), datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc))


def find(**kw):
    return service.search(SearchQuery(**{"vehicle_type": "car", "brand": "bmw", "source": "autopt", **kw}))


# ---------------------------------------------------------------- one card
def test_summary_of_a_car():
    item = card()
    v = item.vehicle
    assert (item.id, item.vehicle_type, item.status, item.summary_only) == ("autopt:Ab1", CAR, "active", True)
    assert (v.brand, v.brand_slug, v.model, v.model_slug, v.version) == ("BMW", "bmw", "320", "320", "d Pack M")
    assert (v.year, v.mileage_km, v.fuel, v.transmission, v.engine.power_hp) == (2015, 150000, "diesel", "automatic", 184)
    assert (item.price.amount, item.location.city, item.location.region, item.seller.type) == (15000, "Ramada", None, SellerType.dealer)
    assert (item.source.name, item.source.url) == ("autopt", URL)
    assert item.media.photos == ["https://images.auto.pt/vehicle_list/Ab1.jpg"]
    assert item.title == "BMW 320 d Pack M"


def test_a_card_without_the_sellers_name_is_a_private_ad():
    assert card(seller=None).seller.type is SellerType.private


def test_missing_values_are_null_not_guessed():
    item = card(price=None, facts=("Gasolina",), version="")
    v = item.vehicle
    assert (item.price.amount, v.year, v.mileage_km, v.transmission, v.engine.power_hp, v.version) == (None, None, None, None, None, None)
    assert v.fuel == "petrol"


def test_the_brand_comes_from_the_address_even_with_a_hyphen_or_two_words():
    mercedes = card("M1", title="Mercedes-Benz A 200", slug="mercedes-benz-a-200-d-amg-line", version="d AMG Line")
    assert (mercedes.vehicle.brand_slug, mercedes.vehicle.model_slug) == ("mercedes-benz", "a-200")
    harley = card("H1", title="Harley Davidson FLHR", slug="harley-davidson-flhr-road-king", version="Road King", kind="motas-usadas", facts=("Gasolina", "2006"))
    assert (harley.vehicle_type, harley.vehicle.brand_slug, harley.vehicle.model_slug) == (MOTO, "harley-davidson", "flhr")


def test_their_models_become_ours():
    # Auto.PT has "320"; the other sites have it as a member of the family "Série 3".
    assert card().vehicle.model_slug in catalog.expand_model(CAR, "bmw", "serie-3")


def test_the_age_is_only_used_to_sort():
    item = card(age="Há 3 horas")
    assert item._sort_date == datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)
    assert item.dates.published_at is None
    assert card(age="Ontem")._sort_date == datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
    assert card(age="")._sort_date is None


def test_no_personal_data_is_kept():
    for item in (card(), card(seller=None), ap.parse_ad(ap_ad_page(), URL)):
        text = item.model_dump_json()
        for secret in ("Secreto", "Secreta", "912", "geral@stand.pt"):
            assert secret not in text


# ---------------------------------------------------------------- one ad
def test_full_ad():
    item = ap.parse_ad(ap_ad_page(), URL)
    v = item.vehicle
    assert (item.id, item.summary_only, item.media.photo_count) == ("autopt:Ab1", False, 2)  # no duplicates, no share image
    assert (v.model_slug, v.version, v.year, v.registration_month, v.mileage_km) == ("320", "d Pack M", 2015, 5, 150000)
    assert (v.fuel, v.transmission, v.body_type, v.color, v.origin) == ("diesel", "automatic", "estate", "black", "imported")
    assert (v.engine.power_hp, v.engine.displacement_cc, v.doors, v.seats) == (184, 1995, "5", 5)
    assert (item.price.amount, item.price.negotiable, item.seller.type) == (15000, True, SellerType.dealer)
    assert (item.location.city, item.location.region, item.location.region_slug) == ("Ramada", "Lisboa", "lisboa")
    assert item.description == "Revisões em dia.\nLigue [phone removed] ou [email removed]"
    assert item.dates.published_at == datetime(2026, 11, 4, tzinfo=timezone.utc)


def test_private_ad_with_only_a_district():
    item = ap.parse_ad(ap_ad_page(seller="Particular", location="Braga", Transmissão="-", Origem=""), URL)
    assert item.seller.type is SellerType.private
    assert (item.location.city, item.location.region) == (None, "Braga")
    assert (item.vehicle.transmission, item.vehicle.origin) == (None, None)


def test_motorcycle_ad_without_displacement():
    html = ap_ad_page(
        "Mo1", "honda-cb", "motas-usadas", Motor="145 cv", Categoria="Chooper/Cruiser", Transmissão="Manual", Combustível="Gasolina"
    )
    item = ap.parse_ad(html, "https://www.auto.pt/motas-usadas/honda-cb-id-Mo1")
    assert (item.vehicle_type, item.vehicle.body_type, item.vehicle.engine.displacement_cc, item.vehicle.engine.power_hp) == (
        MOTO, "cruiser", None, 145,
    )


def test_an_ad_without_vehicle_data_is_an_error():
    with pytest.raises(ValueError):
        ap.parse_ad("<html><body>Página</body></html>", URL)


# ---------------------------------------------------------------- results page
def test_results_page():
    page = ap.parse_search_page(ap_search_page([ap_card("A1"), ap_card("A2")], total=45))
    assert [i.id for i in page.listings] == ["autopt:A1", "autopt:A2"]
    assert (page.total, page.pages, page.path) == (45, 3, "/carros-usados/bmw")


def test_no_results():
    page = ap.parse_search_page(ap_search_page([], total=0))
    assert (page.listings, page.total, page.pages) == ([], 0, 0)


def test_one_broken_ad_does_not_lose_the_others():
    broken = '<a href="/carros-usados/x-id-Zz9" data-testid="car_listing_entry">sem título</a>'
    page = ap.parse_search_page(ap_search_page([ap_card("A1")]).replace("</main>", broken + "</main>"))
    assert [i.id for i in page.listings] == ["autopt:A1"]


@pytest.mark.parametrize("html", ["<html></html>", "<html><script type=\"application/ld+json\">{\"@type\":\"ItemList\"}</script></html>"])
def test_layout_change_is_an_error_not_zero_results(html):
    with pytest.raises(SourceError):
        ap.parse_search_page(html)


def test_ads_nobody_can_parse_are_an_error():
    broken = '<a href="/carros-usados/x-id-Zz9" data-testid="car_listing_entry">sem título</a>'
    with pytest.raises(SourceError):
        ap.parse_search_page(ap_search_page([]).replace("</main>", broken + "</main>"))


def test_district_is_taken_from_the_search_when_the_card_does_not_say_it():
    page = ap.parse_search_page(ap_search_page([ap_card()], "/carros-usados/bmw/porto"))
    assert (page.listings[0].location.region, page.listings[0].location.region_slug) == ("Porto", "porto")


# ---------------------------------------------------------------- addresses
@pytest.mark.parametrize(
    ("query", "location", "models", "url"),
    [
        ({"vehicle_type": CAR}, None, None, "https://www.auto.pt/carros-usados"),
        ({"vehicle_type": CAR, "brand": "bmw"}, None, None, "https://www.auto.pt/carros-usados/bmw"),
        ({"vehicle_type": CAR, "brand": "bmw", "model": "320"}, None, ["320"], "https://www.auto.pt/carros-usados/bmw/320"),
        ({"vehicle_type": CAR, "brand": "bmw", "fuel": "diesel"}, None, None, "https://www.auto.pt/carros-usados/bmw/diesel"),
        ({"vehicle_type": CAR, "fuel": "electric"}, "castelobranco", None, "https://www.auto.pt/carros-usados/electrico/castelo-branco"),
        ({"vehicle_type": CAR, "brand": "bmw", "fuel": "diesel"}, "porto", None, "https://www.auto.pt/carros-usados/bmw/diesel/porto"),
        # with a model only one of fuel / district fits in the address: the district, which the cards don't say
        ({"vehicle_type": CAR, "brand": "bmw", "model": "320", "fuel": "diesel"}, "porto", ["320"], "https://www.auto.pt/carros-usados/bmw/320/porto"),
        ({"vehicle_type": MOTO, "brand": "honda", "model": "cb"}, None, ["cb"], "https://www.auto.pt/motas-usadas/honda/cb"),
        ({"vehicle_type": MOTO, "brand": "honda", "fuel": "petrol"}, None, None, "https://www.auto.pt/motas-usadas/honda"),
    ],
)
def test_our_names_become_theirs(query, location, models, url):
    assert ap.build_url(query["vehicle_type"], SearchQuery(**query), location, models) == url


def test_a_family_with_several_models_reads_the_whole_brand():
    members = catalog.expand_model(CAR, "bmw", "serie-3")
    assert len(members) > 3
    assert ap.build_url(CAR, SearchQuery(vehicle_type="car", brand="bmw", model="serie-3"), None, members) == "https://www.auto.pt/carros-usados/bmw"


def test_filters_it_cannot_apply_are_said_not_ignored():
    with pytest.raises(NotListed, match="cilindrada"):
        ap.build_url(CAR, SearchQuery(vehicle_type="car", displacement_min=1500))
    with pytest.raises(NotListed, match="sedan"):
        ap.build_url(CAR, SearchQuery(vehicle_type="car", body_type="sedan"))


def test_not_on_this_site():
    with pytest.raises(NotListed, match="marca"):
        ap.build_url(MOTO, SearchQuery(vehicle_type="motorcycle", brand="bmw-car-only"), None, None)
    with pytest.raises(NotListed, match="modelo"):
        ap.build_url(CAR, SearchQuery(vehicle_type="car", brand="bmw", model="e-30-sem-pagina"), None, ["e-30-sem-pagina"])


def test_catalogue_has_what_only_autopt_lists():
    brands = {b.slug for b in catalog.brands(CAR)}
    assert {b.slug for b in ap.NAMES[CAR]} <= brands
    assert {b.slug for b in ap.NAMES[MOTO]} <= {b.slug for b in catalog.brands(MOTO)}
    assert "320" in {m.slug for m in catalog.models(CAR, "bmw")}


# ---------------------------------------------------------------- fetch
def test_fetch_reads_several_pages_and_removes_duplicates(fake_sites):
    fake_sites.pages = {
        "?page=2": ap_search_page([ap_card("A2"), ap_card("A3")], total=45),
        "bmw": ap_search_page([ap_card("A1"), ap_card("A2")], total=45),
    }
    result = ap.fetch("https://www.auto.pt/carros-usados/bmw", CAR, 2)
    assert sorted(i.id for i in result.listings) == ["autopt:A1", "autopt:A2", "autopt:A3"]
    assert (result.ads_on_site, result.pages_read, result.pages_total, result.complete) == (45, 2, 3, False)
    assert fake_sites.urls == ["https://www.auto.pt/carros-usados/bmw", "https://www.auto.pt/carros-usados/bmw?page=2"]


def test_everything_read_is_complete(fake_sites):
    fake_sites.pages = {"bmw": ap_search_page([ap_card("A1")])}
    result = ap.fetch("https://www.auto.pt/carros-usados/bmw", CAR, 3)
    assert (result.pages_read, result.pages_total, result.complete) == (1, 1, True)


def test_parts_of_the_address_that_autopt_ignores_are_noticed(fake_sites):
    fake_sites.pages = {"bmw": ap_search_page([ap_card()], "/carros-usados/bmw/320/diesel")}
    with pytest.raises(NotFound):
        ap.fetch("https://www.auto.pt/carros-usados/bmw/320/diesel/porto", CAR, 1)


def test_ads_announced_but_not_shown_is_an_error(fake_sites):
    fake_sites.pages = {"bmw": ap_search_page([], total=40)}
    with pytest.raises(SourceError, match="não mostra nenhum"):
        ap.fetch("https://www.auto.pt/carros-usados/bmw", CAR, 1)


def test_fetch_one_gives_the_full_ad(fake_sites):
    fake_sites.pages = {"id-Ab1": ap_ad_page()}
    assert ap.fetch_one(URL, CAR).summary_only is False


def test_fetch_one_of_another_ad_is_an_error(fake_sites):
    fake_sites.pages = {"id-Ab1": ap_ad_page("Zz9")}
    with pytest.raises(SourceError):
        ap.fetch_one(URL, CAR)


def test_fetch_one_of_a_page_that_is_not_an_ad_is_an_error(fake_sites):
    fake_sites.pages = {"id-Ab1": "<html><body>Algo mudou</body></html>"}
    with pytest.raises(SourceError, match="unexpected structure"):
        ap.fetch_one(URL, CAR)


def test_fetch_one_of_a_removed_ad(fake_sites):
    fake_sites.pages = {"id-Ab1": NotFound("404")}
    with pytest.raises(NotFound):
        ap.fetch_one(URL, CAR)


# ---------------------------------------------------------------- in a search
def test_search_only_autopt(fake_sites):
    fake_sites.pages = {"auto.pt": ap_search_page([ap_card("A1", price=9000)])}
    result = find()
    assert [i.id for i in result.results] == ["autopt:A1"]
    assert [(s.source, s.ads_on_site, s.complete) for s in result.meta.sources] == [("autopt", 1, True)]


def test_filters_it_cannot_ask_for_are_applied_to_the_ads_read(fake_sites):
    fake_sites.pages = {"auto.pt": ap_search_page([ap_card("A1", price=9000), ap_card("A2", price=20000)])}
    assert [i.id for i in find(price_max=10000).results] == ["autopt:A1"]
    assert not any("?" in url for url in fake_sites.urls)  # price is not in the address


def test_autopt_down_is_an_error_when_it_was_the_only_site_asked(fake_sites):
    fake_sites.pages = {"auto.pt": SourceError("HTTP 403")}
    with pytest.raises(ApiError, match=r"Não foi possível ler a Auto\.PT.*HTTP 403"):  # it was the only site asked
        find()


def test_a_filter_autopt_cannot_apply_is_a_warning(fake_sites):
    result = find(displacement_min=1500)
    assert any("A Auto.PT não indica a cilindrada" in w for w in result.meta.warnings)
    assert fake_sites.urls == []


def test_text_only_searches_titles(fake_sites):
    fake_sites.pages = {"auto.pt": ap_search_page([ap_card("A1")])}
    assert any("Auto.PT" in w and "'text' só procurou nos títulos" in w for w in find(text="pack").meta.warnings)


def test_city_without_a_page_searches_the_whole_country_and_says_so(fake_sites):
    fake_sites.pages = {
        "/bmw/ramada": NotFound("404"),
        "auto.pt": ap_search_page([ap_card("A1", city="Ramada"), ap_card("A2", city="Porto")]),
    }
    result = find(city="Ramada")
    assert [i.id for i in result.results] == ["autopt:A1"]
    assert any("não tem página para a cidade 'Ramada'" in w for w in result.meta.warnings)


def test_family_of_models_finds_every_member():
    store_ap_cards([ap_card("A1"), ap_card("A2", title="BMW 318", slug="bmw-318-d", version="d"), ap_card("A3", title="BMW X1", slug="bmw-x1", version="18d")])
    assert sorted(i.id for i in find(refresh="never", model="Série 3").results) == ["autopt:A1", "autopt:A2"]


def test_reading_the_full_ad_gives_its_real_date_and_keeps_the_district_of_the_search(fake_sites):
    listings.upsert([ap.parse_search_page(ap_search_page([ap_card()], "/carros-usados/bmw/lisboa")).listings[0]])
    fake_sites.pages = {"id-Ab1": ap_ad_page(location="Braga")}
    shown = service.get_listing("autopt:Ab1")
    assert (shown.listing.summary_only, shown.listing.dates.published_at.day) == (False, 4)


def test_sold_ad_is_marked_removed(fake_sites):
    store_ap_cards([ap_card()])
    fake_sites.pages = {"id-Ab1": NotFound("404")}
    assert service.get_listing("autopt:Ab1").listing.status == "removed"


def test_unknown_brand_is_still_an_error():
    with pytest.raises(ApiError):
        service.search(SearchQuery(vehicle_type="car", brand="marca-inexistente", source="autopt"))
