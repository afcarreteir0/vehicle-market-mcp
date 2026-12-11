"""The public REST API: URLs, parameters, errors. What it returns is tested in test_service.py."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.sources.http import SourceError
from tests.conftest import make_ad, search_page, store_ads


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_search(client, fake_olx):
    fake_olx.pages = {"/carros/bmw/": search_page([make_ad(1)])}
    body = client.get("/api/v1/listings?vehicle_type=car&brand=BMW&price_max=20000").json()
    assert body["schema_version"] == "1.0"
    assert body["query"]["brand"] == "bmw"
    assert body["meta"]["total"] == 1
    assert body["meta"]["sources"][0]["complete"] is True
    item = body["results"][0]
    assert item["id"] == "olx:1" and item["vehicle"]["mileage_km"] == 150000
    assert item["vehicle"]["color"] is None  # unknown values are present, as null


def test_get_listing(client):
    store_ads([make_ad(1)])
    body = client.get("/api/v1/listings/olx:1").json()
    assert body["listing"]["id"] == "olx:1" and body["price_history"][0]["amount"] == 15000


def test_catalog(client):
    brands = client.get("/api/v1/catalog/brands?vehicle_type=motorcycle").json()["brands"]
    assert {"slug": "yamaha", "name": "Yamaha"} in brands
    models = client.get("/api/v1/catalog/models?vehicle_type=motorcycle&brand=yamaha").json()["models"]
    assert {"slug": "mt-07", "name": "MT-07"} in models
    filters = client.get("/api/v1/catalog/filters").json()
    assert "diesel" in filters["fuels"] and {"slug": "lisboa", "name": "Lisboa"} in filters["regions"]


@pytest.mark.parametrize(
    "path, status, code, mentions",
    [
        ("/listings?brand=Yamha", 422, "unknown_brand", "Yamha"),
        ("/listings?price_max=abc", 422, "invalid_request", "price_max"),
        ("/listings?pricemax=1000", 422, "invalid_request", "pricemax"),  # misspelt filter
        ("/listings?model=320", 422, "invalid_request", "brand"),
        ("/listings?price_min=9&price_max=5", 422, "invalid_request", "price_min"),
        ("/listings?limit=1000", 422, "invalid_request", "limit"),
        ("/listings/olx:404", 404, "listing_not_found", "olx:404"),
        ("/catalog/models?vehicle_type=car", 422, "invalid_request", "brand"),
        ("/listings?price_rating=great", 422, "invalid_request", "price_rating"),
    ],
)
def test_errors_all_have_the_same_shape(client, path, status, code, mentions):
    response = client.get(f"/api/v1{path}")
    error = response.json()["error"]
    assert response.status_code == status and error["code"] == code and mentions in error["message"]


def test_source_down_is_a_502(client, fake_olx):
    fake_olx.pages = {"olx.pt": SourceError("HTTP 503")}
    assert client.get("/api/v1/listings?vehicle_type=car").status_code == 502


def test_documentation(client):
    assert "/api/v1/listings" in client.get("/openapi.json").json()["paths"]
