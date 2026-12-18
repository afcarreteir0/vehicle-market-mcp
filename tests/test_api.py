import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:  # runs lifespan -> init_db
        yield c


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_alerts_are_gone(client):
    assert client.get("/api/searches").status_code == 404


def test_ui_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "MotoRadar" in r.text
    for path in ("/agents.html", "/style.css", "/agents.css", "/favicon.svg", "/lib.js", "/plate.js", "/plot.js", "/road.js", "/app.js", "/agents.js"):
        assert client.get(path).status_code == 200, path
