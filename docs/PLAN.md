# Plan: from motorcycle finder to the MotoRadar API

**Goal:** collect second-hand vehicle ads (cars + motorcycles) and serve the data as advertised, as clean JSON that an AI agent can use through a REST API or MCP. Later: sell access to it.

## Phase 1: OLX, cars + motorcycles, agent-ready (this change)

- [x] Read the structured data OLX embeds in its result pages instead of scraping visible text
- [x] One canonical JSON record for both vehicle types ([API.md](API.md))
- [x] Validate brand / model / region against OLX's own catalogue, with suggestions on typos
- [x] REST API `/api/v1` and MCP server `/mcp`, both calling the same service functions
- [x] Web UI works for cars too (alerts and email were later removed: search and agents only)

## Phase 2: Standvirtual

- [x] `app/sources/standvirtual.py` with the same interface as `app/sources/olx.py`, registered in `app/service.py`
- [x] De-duplicate: many OLX car ads are *already* Standvirtual ads. OLX gives us the original URL, stored as
      `source.syndicated_url`, so that is the join key. We return OLX's copy
- [x] Map Standvirtual's brand / model names to the same slugs (OLX's, plus those only Standvirtual has)
- [x] A third site, PiscaPisca (cars only): `app/sources/piscapisca.py`. Nothing in its ads links them to the same car on
      another site, so those are not de-duplicated
- [x] A fourth site, Auto.PT (cars and motorcycles): `app/sources/autopt.py`. Only brand / model / fuel / district can be
      asked of the site; the rest is filtered on our side. Not de-duplicated against the other sites either
- [ ] Scheduled crawl, so stored data doesn't depend on what people happened to search for

## Phase 3: product (users, tokens, limits)

- [ ] API keys (hashed), per-key rate limits and quotas, usage log, revocation
- [ ] OAuth on the MCP endpoint
- [ ] Postgres instead of SQLite, HTTPS, monitoring, backups
- [ ] **Legal check before selling anything.** See below

## Decisions and constraints

- **Data only.** We return what the ad says. No classification, scoring or price rating: judging an ad is up to the
  agent or person using the data.
- **robots.txt.** OLX disallows `/api/` and `?q=` text search. We only request the public category pages; free text is
  matched on our side. Standvirtual also disallows `/api/` and `/ajax/`; we only read its public search and ad pages.
  PiscaPisca allows everything we read (it disallows `/mgmt/`, `/eum/` and `/cdn-cgi/`). Auto.PT disallows only account
  pages, its widgets and the `/historico` pages. (CustoJusto forbids automated access outright, so it is not a source.)
- **No block evasion.** We say who we are (`User-Agent` in `app/sources/http.py`). Standvirtual answers 403 to generic
  clients such as plain `requests`, but accepts ours. If a site ever blocks us, we report it and stop.
- **Privacy (GDPR).** Seller names, ids, street addresses, plates, VINs and exact coordinates are dropped when parsing, and phone
  numbers / emails are redacted from descriptions. What was never stored cannot leak or be sold by mistake.
- **Reselling is a legal question, not only a technical one.** OLX / Standvirtual / PiscaPisca / Auto.PT terms of use and the EU database right
  (Directive 96/9/EC) may restrict extracting and reselling a substantial part of their data. Ad texts and photos belong to
  other people. Get legal advice, or a data licence / partner API from OLX Group, before charging money.
- **Not protected yet.** No authentication until phase 3: keep the server on localhost.
