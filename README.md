# MotoRadar

Second-hand **cars and motorcycles** in Portugal, collected from OLX, Standvirtual, PiscaPisca (cars only) and Auto.PT and served as clean JSON
for AI agents, over a **REST API** and **MCP**. It also has a web page to search and compare
ads, and one for people who connect an agent.

```
                 AI agent ── MCP  /mcp ────┐
 apps ── REST  /api/v1/listings ───────────┤►  service.py  ──►  OLX + Standvirtual + PiscaPisca + Auto.PT (only if our copy is older than 15 min)
 web page ─────────────────────────────────────┘        │
                                                    └──►  SQLite: every ad, price history
```

- [docs/API.md](docs/API.md): the JSON, filters, errors
- [docs/DESIGN.md](docs/DESIGN.md): the web page's design, and why
- [docs/PLAN.md](docs/PLAN.md): roadmap (next: users / tokens) and constraints

## Quick start

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload
```

| | |
|---|---|
| Web page | <http://localhost:8000> |
| For agents: try a request, connect | <http://localhost:8000/agents.html> |
| API, try it in the browser | <http://localhost:8000/docs> |
| MCP | `http://localhost:8000/mcp` |

> There is **no authentication yet** (phase 3): don't expose the server to the internet.

## Connect an AI agent

Claude Code, with the server running:

```powershell
claude mcp add --transport http motoradar http://localhost:8000/mcp
```

Then ask: *"Find diesel Golfs under 12 000 € near Porto"*.

To try the MCP tools without an agent: `python -m scripts.try_mcp`

## Configuration (`.env`, all optional)

| Variable | What it does |
|---|---|
| `SCRAPE_PAGES`, `SCRAPE_DELAY_SECONDS` | Pages read per search and site (3), pause between requests to the same site (1 s). |
| `CACHE_TTL_MINUTES`, `MAX_AGE_HOURS` | Don't scrape the same search again within (15 min); hide ads not seen for (24 h). |
| `DB_PATH` | SQLite file (`data/motodeals.db`). |

## Project layout

```
app/
  schema.py       the public JSON contract: start here
  service.py      search / one ad: what the product does
  api_v1.py       REST routes         (thin, calls service.py)
  mcp_server.py   MCP tools           (thin, calls service.py)
  sources/        olx.py, standvirtual.py, piscapisca.py, autopt.py: read a site and convert it to schema.py
  catalog.py      brand / model / region names -> slugs, with suggestions on typos
  textutil.py     text helpers, removal of phone numbers
  listings.py     SQLite: ads and price history
  main.py         FastAPI app
static/           web page (*.ts -> *.js: `npm install`, `npm run build`)
  plate.ts        the search form, drawn as a number plate
  plot.ts         price by mileage chart
  app.ts          searching, the list, one ad
  agents.ts       the page for people who connect an agent
scripts/          try_mcp.py, refresh_catalog.py
tests/            no network needed
```

## Tests

```powershell
pytest -q
```

## If a site changes

- **Page layout:** you get a clear error or warning (never "0 results"). Fix `app/sources/olx.py` / `standvirtual.py` / `piscapisca.py` / `autopt.py`.
- **New brands / models:** `python -m scripts.refresh_catalog`
