from app.scraper import build_search_url, parse_ad_page, parse_search_page, slugify, to_int
from app.models import Criteria, Listing

SEARCH_HTML = """
<html><body>
<div data-cy="l-card"><a href="/d/anuncio/yamaha-tracer-IDa.html?search_reason=promoted"><img></a>
  <h4>Yamaha Tracer 9 900</h4>
  <p data-testid="ad-price">10.450 €<span>Negociável</span></p>
  <span data-testid="location-date">Odivelas - Para o topo a 09 de dezembro de 2026</span>
  <span>2023 - 20.000 km</span></div>
<div data-cy="l-card"><a href="/d/anuncio/yamaha-tracer-IDa.html"></a>
  <h4>Yamaha Tracer 9 900</h4>
  <p data-testid="ad-price">10.450 €</p></div>
<div data-cy="l-card"><a href="/d/anuncio/wr250-IDb.html"></a>
  <h4>Wr 250 F de 2001 com 9800km</h4>
  <p data-testid="ad-price">4.500 €</p>
  <span data-testid="location-date">Cascais E Estoril - hoje às 09:09</span>
  <span>2016</span></div>
<div data-cy="l-card"><h4>No link here</h4></div>
</body></html>
"""

AD_HTML = """
<html><body>
<div data-cy="ad_description"><h2>Descrição</h2>Tracer 9 impecável.\n\nIUC pago.</div>
<div data-testid="ad-parameters-container">
  <p>Particular</p><p>Ano: 2023</p><p>Quilómetros: 20.000 km</p><p>Cilindrada: 501 - 1000 cc</p>
</div>
</body></html>
"""


def test_to_int():
    assert to_int("10.450 €") == 10450
    assert to_int("20.000 km") == 20000
    assert to_int("N/A") is None
    assert to_int(None) is None


def test_slugify_and_url():
    assert slugify("São João da Madeira") == "sao-joao-da-madeira"
    assert build_search_url(Criteria(brand="Yamaha", location="Lisboa")).endswith("/motociclos-scooters/yamaha/lisboa/")
    assert build_search_url(Criteria(brand="Kawasaki")).endswith("/motociclos-scooters/kawasaki/")


def test_parse_search_page_extracts_fields():
    listings = parse_search_page(SEARCH_HTML)
    assert len(listings) == 3  # the card without a link is skipped
    first = listings[0]
    assert first.title == "Yamaha Tracer 9 900"
    assert first.link == "https://www.olx.pt/d/anuncio/yamaha-tracer-IDa.html"  # tracking query removed
    assert (first.price, first.year, first.kms) == (10450, 2023, 20000)
    assert first.location == "Odivelas"


def test_year_is_taken_from_last_card_line_not_title():
    wr = parse_search_page(SEARCH_HTML)[2]
    assert wr.year == 2016  # not 2001 from the title
    assert wr.kms is None
    assert wr.price == 4500


def test_card_without_details_still_parses():
    dup = parse_search_page(SEARCH_HTML)[1]
    assert dup.price == 10450 and dup.year is None and dup.kms is None


def test_parse_ad_page_fills_description_and_engine():
    base = Listing(title="t", link="https://www.olx.pt/x", price=1)
    ad = parse_ad_page(AD_HTML, base)
    assert ad.description.startswith("Tracer 9 impecável")
    assert not ad.description.startswith("Descrição")
    assert (ad.year, ad.kms, ad.cc_min, ad.cc_max) == (2023, 20000, 501, 1000)


def test_parse_ad_page_does_not_overwrite_card_values():
    base = Listing(title="t", link="https://www.olx.pt/x", year=2020, kms=1000)
    ad = parse_ad_page(AD_HTML, base)
    assert (ad.year, ad.kms) == (2020, 1000)
