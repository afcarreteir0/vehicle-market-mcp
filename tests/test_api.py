import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.main import app
from tests.conftest import make_listing


@pytest.fixture
def client():
    with TestClient(app) as c:  # runs lifespan -> init_db
        yield c


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and "email_configured" in body


def test_create_list_get_delete(client):
    r = client.post("/api/searches", json={"brand": "Yamaha", "location": "Lisboa", "price_max": 8000})
    assert r.status_code == 201
    sid = r.json()["id"]
    assert r.json()["criteria"]["price_max"] == 8000 and r.json()["status"] == "idle"

    assert [s["id"] for s in client.get("/api/searches").json()] == [sid]
    assert client.get(f"/api/searches/{sid}").json()["criteria"]["brand"] == "Yamaha"
    assert client.delete(f"/api/searches/{sid}").status_code == 204
    assert client.get(f"/api/searches/{sid}").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {},  # brand missing
        {"brand": ""},
        {"brand": "Yamaha", "max_results": 1000},
        {"brand": "Yamaha", "email": "not-an-email"},
        {"brand": "Yamaha", "price_max": "abc"},
        {"brand": "Yamaha", "vehicle_type": "boat"},
    ],
)
def test_validation_errors(client, payload):
    assert client.post("/api/searches", json=payload).status_code == 422


def test_unknown_search_is_404(client):
    assert client.get("/api/searches/999").status_code == 404
    assert client.post("/api/searches/999/run").status_code == 404
    assert client.get("/api/searches/999/results").status_code == 404


def test_run_then_read_results(client, monkeypatch):
    monkeypatch.setattr(pipeline, "find_listings", lambda c: [make_listing()])
    sid = client.post("/api/searches", json={"brand": "Yamaha"}).json()["id"]
    assert client.post(f"/api/searches/{sid}/run").status_code == 202  # background task finishes before return

    search = client.get(f"/api/searches/{sid}").json()
    assert search["status"] == "done" and search["total_results"] == 1
    results = client.get(f"/api/searches/{sid}/results").json()
    assert results[0]["listing"]["title"] == "Yamaha MT-07"


def test_run_rejected_while_already_running(client):
    sid = client.post("/api/searches", json={"brand": "Yamaha"}).json()["id"]
    pipeline._running.add(sid)
    try:
        assert client.post(f"/api/searches/{sid}/run").status_code == 409
    finally:
        pipeline._running.discard(sid)


def test_ui_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "MotAlert" in r.text
    assert client.get("/app.js").status_code == 200
