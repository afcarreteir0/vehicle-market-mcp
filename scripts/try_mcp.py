"""Try the MCP server the way an AI agent uses it. Reads live data from OLX, Standvirtual and PiscaPisca.

    python -m scripts.try_mcp                            # starts its own server (stdio)
    python -m scripts.try_mcp http://localhost:8000/mcp  # uses the running web app
"""

import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client


async def call(session: ClientSession, tool: str, **arguments) -> dict:
    print(f"\n> {tool}({', '.join(f'{k}={v!r}' for k, v in arguments.items())})")
    result = await session.call_tool(tool, arguments)
    if result.isError:
        print("  ERROR:", result.content[0].text)
        return {}
    return result.structuredContent


def show(item: dict) -> None:
    v = item["vehicle"]
    print(
        f"  {item['id']:<23} {item['title'][:40]:<40} {v['year']} {v['mileage_km']} km  "
        f"{item['price']['amount']} EUR  {item['location']['city']}"
    )


async def demo(session: ClientSession) -> None:
    await session.initialize()
    print("Tools:", ", ".join(t.name for t in (await session.list_tools()).tools))

    cars = await call(
        session, "search_vehicles", vehicle_type="car", brand="Renault", model="Clio", year_min=2015, price_max=12000, limit=3
    )
    for item in cars["results"]:
        show(item)
    print(f"  {cars['meta']['total']} found")
    for source in cars["meta"]["sources"]:
        print(f"  read {source['pages_read']} of {source['pages_total']} pages of {source['source']}")

    bikes = await call(session, "search_vehicles", vehicle_type="motorcycle", brand="Yamaha", model="MT-07", limit=3)
    for item in bikes["results"]:
        show(item)

    if bikes["results"]:
        ad = await call(session, "get_vehicle", listing_id=bikes["results"][0]["id"])
        print(f"  {ad['listing']['status']}: {ad['listing']['source']['url']}")
        print(json.dumps(ad["listing"], indent=2, ensure_ascii=False))

    await call(session, "search_vehicles", brand="Yamha")  # a typo: the error should suggest the right name


async def main() -> None:
    if len(sys.argv) > 1:
        async with streamablehttp_client(sys.argv[1]) as (read, write, _), ClientSession(read, write) as session:
            await demo(session)
    else:
        server = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp_server"], env=dict(os.environ))
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            await demo(session)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # ad titles contain emoji that the Windows console can't show
    asyncio.run(main())
