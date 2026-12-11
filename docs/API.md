# Vehicle Market API v1

Second-hand cars and motorcycles for sale in Portugal, from OLX and Standvirtual, as JSON: what the ads say, without any scoring or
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
| `source` | `olx` or `standvirtual`. Leave out for both |
| `displacement_min/max` | cc. Motorcycle ads on OLX only give a range (501-1000), so this matches ads that *could* fit |
| `fuel`, `transmission`, `body_type`, `seller_type` | See `/catalog/filters` |
| `region`, `city` | Region = mainland district |
| `text` | Words in the title or description (on Standvirtual, only the title and version) |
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
  "summary_only": false,                     // true = get this ad by id to read the rest (see "Two sites")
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
    "name": "olx",                           // or "standvirtual"
    "listing_id": "675863167", "url": "https://www.olx.pt/d/anuncio/...",
    "syndicated_from": null, "syndicated_url": null                 // set when it's really a Standvirtual ad
  },
  "dates": {
    "published_at": "2026-11-28T11:53:57Z", "refreshed_at": "...", "expires_at": "...",
    "first_seen_at": "...", "last_seen_at": "..."
  }
}
```

### Two sites

- **An ad posted on both sites is returned once**, as OLX's copy; `source.syndicated_url` links to the Standvirtual one.
- **Standvirtual's search results are summaries** (`summary_only: true`): no description, one photo, and no body type,
  colour or doors (nor fuel and gearbox for motorcycles). Get the ad by id to read the rest. You can still filter on
  body type, fuel and gearbox.
- **If one site can't be read**, the other's ads are returned with a warning in `meta.warnings`.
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

- We read the first 3 pages of each site (`SCRAPE_PAGES`): about 150 ads on OLX, which shows 1000 at most, and 96 on
  Standvirtual.
- Ads are returned as advertised: expect some placeholder prices (1 EUR), typing mistakes, damaged vehicles, parts and
  rentals.
- `region` covers the 18 mainland districts. Madeira and the Azores can be found with `city` or `text`.
