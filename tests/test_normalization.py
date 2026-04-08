from app.services.ingestion import normalize_scraped_listing
from app.sources.olx_scraper import OlxRawListing


def test_normalize_listing_extracts_numeric_fields() -> None:
    raw = OlxRawListing(
        title="Honda CB 500",
        year="2018",
        price="3 750 EUR",
        link="https://www.olx.pt/d/anuncio/honda-cb-500-IDAB12CD.html",
        description="Moto em bom estado",
        cc_min="500",
        cc_max="500",
        kms="12 345",
    )

    normalized = normalize_scraped_listing(raw)

    assert normalized is not None
    assert normalized.external_id == "AB12CD"
    assert normalized.price == 3750
    assert normalized.year == 2018
    assert normalized.mileage == 12345
    assert normalized.brand == "honda"
