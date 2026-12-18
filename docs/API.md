# MotoRadar API v1

Second-hand cars and motorcycles for sale in Portugal, from OLX, Standvirtual, PiscaPisca and Auto.PT, as JSON: what the ads say, without any scoring or
classification by us. The same functions are available two ways:

| REST | MCP tool (at `/mcp`) | What for |
|---|---|---|
| `GET /api/v1/listings` | `search_vehicles` | Search |
| `GET /api/v1/listings/{id}` | `get_vehicle` | One ad in full; checks that it is still online |
| `GET /api/v1/catalog/brands` | `list_brands` | Valid brands |
| `GET /api/v1/catalog/models` | `list_models` | Valid models of a brand |
| `GET /api/v1/catalog/filters` | `list_filters` | Valid values of the other filters |

The complete, always up-to-date reference is at <http://localhost:8000/docs>. The contract is defined in
[`app/schema.py`](../app/schema.py).

## Search

```
GET /api/v1/listings?vehicle_type=motorcycle&brand=yamaha&model=mt-07&region=lisboa&price_max=6000
```

| Filter | Notes |
|---|---|
| `vehicle_type` | `car` or `motorcycle`. Leave out for both |
| `brand`, `model` | Forgiving: `mt07` = `MT-07`, `vw` = `Volkswagen`. Families work too: `Série 3`, `Classe A`. Typos return an error with suggestions |
| `price_min/max`, `year_min/max`, `mileage_max`, `power_min` | EUR, km, hp |
| `source` | `olx`, `standvirtual`, `piscapisca` (cars only) or `autopt`. Leave out for all |
| `displacement_min/max` | cc. Motorcycle ads on OLX only give a range (501-1000), so this matches ads that *could* fit |
| `fuel`, `transmission`, `body_type`, `seller_type` | See `/catalog/filters` |
| `region`, `city` | Region = mainland district |
| `text` | Words in the title or description (on Standvirtual, PiscaPisca and Auto.PT, only the title and version) |
| `sort` | `newest` (default), `price_asc`, `price_desc`, `mileage_asc`, `year_desc` |
| `limit` (20), `offset`, `detail` (`compact` / `full`) | |
| `refresh` | `auto` (live, cached 15 min), `force`, `never` (stored ads only, instant) |

An ad that doesn't state a value is left out when you filter on that value.

## Response

```jsonc
{
  "schema_version": "1.0",
  "query": { "brand": "bmw", "...": "the filters as understood" },
  "meta": {
    "total": 115, "returned": 20, "offset": 0, "next_offset": 20,   // null on the last page
    "sources": [{
      "source": "olx", "ads_on_site": 176, "pages_read": 3, "pages_total": 5,
      "complete": false                                             // false = OLX has more: narrow the search
    }, { "source": "standvirtual", "...": "one entry per site and vehicle type" }],
    "warnings": []
  },
  "results": [ /* listings, see below */ ]
}
```

### A listing

Cars and motorcycles have exactly the same keys. Unknown values are `null`, never missing.

```jsonc
{
  "id": "olx:675863167",
  "vehicle_type": "car",
  "status": "active",                        // or "removed"
  "title": "BMW 320d Touring",
  "description": "...", "description_truncated": true,
  "summary_only": false,                     // true = get this ad by id to read the rest (see "Several sites")
  "vehicle": {
    "brand": "BMW", "brand_slug": "bmw", "model": "320", "model_slug": "320", "version": null,
    "year": 2013, "registration_month": 3, "mileage_km": 215000, "condition": "used",
    "body_type": "estate", "fuel": "diesel", "transmission": "manual",
    "engine": { "displacement_cc": 1995, "displacement_min_cc": 1995, "displacement_max_cc": 1995, "power_hp": 184 },
    "color": null, "doors": "4-5", "seats": 5, "origin": "imported", "co2_g_km": null
  },
  "price": { "amount": 11750, "currency": "EUR", "negotiable": true },
  "location": { "country": "PT", "region": "Setúbal", "region_slug": "setubal", "city": "Setúbal" },
  "seller": { "type": "private" },           // or "dealer"
  "media": { "photo_count": 8, "photos": ["https://..."] },
  "source": {
    "name": "olx",                           // or "standvirtual", "piscapisca", "autopt"
    "listing_id": "675863167", "url": "https://www.olx.pt/d/anuncio/...",
    "syndicated_from": null, "syndicated_url": null                 // set when it's really a Standvirtual ad
  },
  "dates": {
    "published_at": "2026-11-28T11:53:57Z", "refreshed_at": "...", "expires_at": "...",
    "first_seen_at": "...", "last_seen_at": "..."
  }
}
```

### Several sites

- **An ad posted on both OLX and Standvirtual is returned once**, as OLX's copy; `source.syndicated_url` links to the
  Standvirtual one. A car that is also on PiscaPisca or Auto.PT is returned twice: nothing in the ads links them.
- **Standvirtual's search results are summaries** (`summary_only: true`): no description, one photo, and no body type,
  colour or doors (nor fuel and gearbox for motorcycles). Get the ad by id to read the rest. You can still filter on
  body type, fuel and gearbox.
- **PiscaPisca's search results are summaries too**: no description, one photo, and no publication date (`published_at` is
  `null`). To sort by `newest` we use the date of the photo, which is usually right but can be off by weeks. Get the ad by
  id for the real one.
- **PiscaPisca has no motorcycles**, so motorcycle searches skip it.
- **Auto.PT's search results are summaries too**: no description, one photo, no `body_type`, colour, doors or displacement,
  and no publication date (`published_at` is `null`: the site only says "Há 4 min", which we use to sort by `newest`).
  Get the ad by id for the rest. Auto.PT has cars and motorcycles.
- **If one site can't be read**, the others' ads are returned with a warning in `meta.warnings`.
- **A brand or model that only one site lists** is searched there, also with a warning. For example, only Standvirtual
  has Yamaha *Tracer* as a model.

## Errors

Always the same shape, with a message an agent can act on:

```json
{ "error": { "code": "unknown_brand", "message": "No car brand called 'Yamha'.", "suggestions": ["Yamaha"] } }
```

| Status | Codes |
|---|---|
| 422 | `invalid_request`, `unknown_brand`, `unknown_model`, `unknown_region` |
| 404 | `listing_not_found` |
| 502 | `source_unavailable`: no site can be read and we have no stored ads |

## Known limits

- We read the first 3 pages of each site (`SCRAPE_PAGES`): about 150 ads on OLX, which shows 1000 at most, 96 on
  Standvirtual, 60 on PiscaPisca and 60 on Auto.PT.
- PiscaPisca groups some cars by market segment ("Familiar", "Executivo") instead of shape, so their `body_type` is
  `null`, and it is not searched when filtering on `hatchback`, `sedan` or `small_city_car`.
- PiscaPisca has pages for districts but not for cities. A search by `city` reads its newest ads of the whole country and
  keeps those of that city, so add `region`.
- Auto.PT can only be asked for a brand, a model, a fuel and a district: `price_*`, `year_*`, `mileage_max`, `power_min`,
  `seller_type`, `transmission` and `text` are applied to the ads we read, which are the **newest** ones. A narrow
  filter may therefore miss older ads: check `meta.sources[].complete`. `body_type` and `displacement_*` are not searched
  on Auto.PT at all (its results don't say them), with a warning.
- Auto.PT's models are "320" or "A 180", not the families ("Série 3"). Searching a family reads the whole brand.
  Its city pages don't exist (except through a district): a `city` search reads the whole country.
- Some PiscaPisca ads don't state their district. It is only known if they were found in a search by region, and
  PiscaPisca's regions don't follow the district borders exactly (its "Viseu" includes Vila Real).
- Ads are returned as advertised: expect some placeholder prices (1 EUR), typing mistakes, damaged vehicles, parts and
  rentals.
- `region` covers the 18 mainland districts. Madeira and the Azores can be found with `city` or `text`.
