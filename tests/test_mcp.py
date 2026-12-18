"""The MCP server, called the way an agent does: JSON-RPC over HTTP."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp_server import build_mcp
from app.schema import SearchQuery
from tests.conftest import make_ad, search_page, store_ads

HEADERS = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"}


@pytest.fixture
def rpc():
    with TestClient(app, base_url="http://localhost:8000") as client:

        def call(method: str, **params) -> dict:
            body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            response = client.post("/mcp", json=body, headers=HEADERS, follow_redirects=False)
            assert response.status_code == 200, response.text
            return response.json()["result"]

        yield call


def test_tools_are_listed_with_descriptions(rpc):
    tools = {t["name"]: t for t in rpc("tools/list")["tools"]}
    assert set(tools) == {"search_vehicles", "get_vehicle", "list_brands", "list_models", "list_filters"}
    for tool in tools.values():
        assert tool["description"] and tool["outputSchema"] and tool["annotations"]["readOnlyHint"]


def test_search_returns_structured_json(rpc, fake_olx):
    fake_olx.pages = {"/motociclos-scooters/yamaha/": search_page([make_ad(5, kind="moto", price=5000)])}
    result = rpc("tools/call", name="search_vehicles", arguments={"vehicle_type": "motorcycle", "brand": "yamaha"})
    assert not result.get("isError")
    item = result["structuredContent"]["results"][0]
    assert item["id"] == "olx:5" and item["price"]["amount"] == 5000


def test_get_vehicle(rpc):
    store_ads([make_ad(1)])
    result = rpc("tools/call", name="get_vehicle", arguments={"listing_id": "olx:1"})
    assert result["structuredContent"]["listing"]["title"] == "BMW 320d Touring"


@pytest.mark.parametrize(
    "tool, arguments, mentions",
    [
        ("search_vehicles", {"brand": "Yamha"}, "Yamaha"),
        ("search_vehicles", {"model": "320"}, "brand"),
        ("get_vehicle", {"listing_id": "nope"}, "nope"),
    ],
)
def test_errors_tell_the_agent_what_to_fix(rpc, tool, arguments, mentions):
    result = rpc("tools/call", name=tool, arguments=arguments)
    assert result["isError"] and mentions in result["content"][0]["text"]


def test_other_websites_cannot_call_the_local_server():
    """DNS rebinding: a web page must not be able to reach the MCP server through the user's browser."""
    with TestClient(app, base_url="http://evil.example") as client:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        assert client.post("/mcp", json=body, headers=HEADERS).status_code in (403, 421)


def test_every_search_parameter_is_a_real_filter():
    """The tool's parameters are matched to SearchQuery by name, so a typo would be silently ignored."""
    tool = next(t for t in asyncio.run(build_mcp().list_tools()) if t.name == "search_vehicles")
    assert set(tool.inputSchema["properties"]) <= set(SearchQuery.model_fields)


def test_server_identifies_itself_as_motoradar():
    mcp = build_mcp()
    assert mcp.name == "motoradar" and mcp.instructions.startswith("MotoRadar")
