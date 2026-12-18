"""SQLite storage for ads, whatever their source or vehicle type.

The full record is kept as JSON (``data``); the other columns only exist to filter and sort.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import catalog, config
from app.schema import PricePoint, SearchQuery, SourceReport, Transmission, VehicleListing, VehicleType
from app.textutil import fold

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id            TEXT PRIMARY KEY,        -- "<source>:<id on that source>"
    source        TEXT NOT NULL,
    vehicle_type  TEXT NOT NULL,
    status        TEXT NOT NULL,           -- active | removed
    brand         TEXT,                    -- slugs
    model         TEXT,
    year          INTEGER,
    mileage_km    INTEGER,
    price         INTEGER,
    fuel          TEXT,
    transmission  TEXT,
    body_type     TEXT,
    cc_min        INTEGER,
    cc_max        INTEGER,
    power_hp      INTEGER,
    region        TEXT,
    city          TEXT,
    seller_type   TEXT,
    published_at  TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    search_text   TEXT NOT NULL,
    data          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_listings_vehicle ON listings (vehicle_type, brand, model);
CREATE TABLE IF NOT EXISTS price_history (
    listing_id TEXT NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    seen_at    TEXT NOT NULL,
    amount     INTEGER
);
CREATE INDEX IF NOT EXISTS ix_price_history ON price_history (listing_id);
CREATE TABLE IF NOT EXISTS fetches (       -- what was scraped when, so it isn't scraped again straight away
    url        TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    report     TEXT NOT NULL
);
"""


@contextmanager
def connect():
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # commit on success, rollback on error
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with connect() as db:
        db.execute("PRAGMA journal_mode = WAL")  # readers don't block while a scrape is being saved
        db.executescript(SCHEMA)
        # Databases from before ads stopped being classified and price-rated.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(listings)")}
        for column in columns & {"ad_type", "damaged", "in_sample"}:
            db.execute(f"ALTER TABLE listings DROP COLUMN {column}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ago(**kwargs) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kwargs)).isoformat(timespec="seconds")


# ---------------------------------------------------------------- writing
def _overlay(old: dict, new: dict) -> dict:
    """``new`` over ``old``, but a value that ``new`` doesn't know never erases one we had."""
    merged = dict(old)
    for name, value in new.items():
        if isinstance(value, dict) and isinstance(merged.get(name), dict):
            merged[name] = _overlay(merged[name], value)
        elif value not in (None, "", []):
            merged[name] = value
    return merged


def _merge_summary(old: VehicleListing, new: VehicleListing) -> VehicleListing:
    """Update an ad we know with a summary of it, which has fewer details."""
    if old.summary_only:
        return VehicleListing.model_validate(_overlay(old.model_dump(), new.model_dump()))
    # We have read the full ad, so just take what may have changed since.
    merged = old.model_copy(deep=True)
    merged.status, merged.title, merged.price.amount = new.status, new.title, new.price.amount
    merged.vehicle.mileage_km = new.vehicle.mileage_km or old.vehicle.mileage_km
    merged.dates.refreshed_at = new.dates.refreshed_at or old.dates.refreshed_at
    return merged


def upsert(items: list[VehicleListing]) -> None:
    """Insert or update ads. A changed price is added to the price history."""
    now = _now()
    with connect() as db:
        for item in items:
            old = db.execute("SELECT first_seen_at, data FROM listings WHERE id = ?", (item.id,)).fetchone()
            sort_date = item._sort_date
            if old:
                known = VehicleListing.model_validate_json(old["data"])
                if item.summary_only:
                    item = _merge_summary(known, item)
                else:  # what PiscaPisca only says in search results
                    if item.vehicle.registration_month is None:
                        item.vehicle.registration_month = known.vehicle.registration_month
                    if item.location.region is None:
                        item.location.region = known.location.region
                        item.location.region_slug = known.location.region_slug
            published = item.dates.published_at or sort_date
            amount = item.price.amount
            price_changed = old is None or json.loads(old["data"])["price"]["amount"] != amount

            v, e = item.vehicle, item.vehicle.engine
            row = {
                "id": item.id,
                "source": item.source.name,
                "vehicle_type": item.vehicle_type.value,
                "status": item.status,
                "brand": v.brand_slug,
                "model": v.model_slug,
                "year": v.year,
                "mileage_km": v.mileage_km,
                "price": amount,
                "fuel": v.fuel and v.fuel.value,
                "transmission": v.transmission and v.transmission.value,
                "body_type": v.body_type and v.body_type.value,
                "cc_min": e.displacement_min_cc,
                "cc_max": e.displacement_max_cc,
                "power_hp": e.power_hp,
                "region": item.location.region_slug,
                "city": fold(item.location.city or ""),
                "seller_type": item.seller.type.value,
                "published_at": published and published.isoformat(),  # exact or, failing that, good enough to sort by
                "first_seen_at": old["first_seen_at"] if old else now,
                "last_seen_at": now,
                "search_text": fold(f"{item.title}\n{v.brand or ''} {v.model or ''} {v.version or ''}\n{item.description}"),
                "data": item.model_dump_json(),
            }
            columns = ", ".join(row)
            values = ", ".join(f":{c}" for c in row)
            updates = ", ".join(f"{c} = excluded.{c}" for c in row if c != "id")
            db.execute(
                f"INSERT INTO listings ({columns}) VALUES ({values}) ON CONFLICT (id) DO UPDATE SET {updates}", row
            )
            if price_changed:
                db.execute(
                    "INSERT INTO price_history (listing_id, seen_at, amount) VALUES (?, ?, ?)", (item.id, now, amount)
                )


def mark_removed(listing_id: str) -> None:
    with connect() as db:
        db.execute("UPDATE listings SET status = 'removed' WHERE id = ?", (listing_id,))


# ---------------------------------------------------------------- reading
def _to_listing(row: sqlite3.Row) -> VehicleListing:
    item = VehicleListing.model_validate_json(row["data"])
    item.status = row["status"]
    item.dates.first_seen_at = datetime.fromisoformat(row["first_seen_at"])
    item.dates.last_seen_at = datetime.fromisoformat(row["last_seen_at"])
    return item


def get(listing_id: str) -> VehicleListing | None:
    with connect() as db:
        row = db.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    return _to_listing(row) if row else None


def get_many(ids: list[str]) -> list[VehicleListing]:
    """In the order given."""
    with connect() as db:
        marks = ",".join("?" * len(ids))
        rows = db.execute(f"SELECT * FROM listings WHERE id IN ({marks})", ids).fetchall()
    by_id = {r["id"]: _to_listing(r) for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def price_history(listing_id: str) -> list[PricePoint]:
    with connect() as db:
        rows = db.execute(
            "SELECT seen_at, amount FROM price_history WHERE listing_id = ? ORDER BY rowid", (listing_id,)
        ).fetchall()
    return [PricePoint(**dict(r)) for r in rows]


# The columns needed to sort ads and find duplicates, without parsing all of their JSON.
LIGHT_COLUMNS = """id, source, year, mileage_km, price, published_at,
    json_extract(data, '$.source.url') AS url, json_extract(data, '$.source.syndicated_url') AS syndicated_url"""


def query(vehicle_type: VehicleType, q: SearchQuery) -> list[sqlite3.Row]:
    """Every ad matching the filters (light columns, newest first). brand / model / region must be slugs."""
    where = ["vehicle_type = ?", "status = 'active'", "last_seen_at >= ?"]
    args: list = [vehicle_type.value, _ago(hours=config.MAX_AGE_HOURS)]

    def add(sql: str, *values) -> None:
        where.append(sql)
        args.extend(values)

    for column, value in (
        ("source", q.source and q.source.value),
        ("brand", q.brand),
        ("region", q.region),
        ("fuel", q.fuel and q.fuel.value),
        ("body_type", q.body_type and q.body_type.value),
        ("seller_type", q.seller_type and q.seller_type.value),
    ):
        if value is not None:
            add(f"{column} = ?", value)
    if q.model:
        models = catalog.expand_model(vehicle_type, q.brand, q.model)
        add(f"model IN ({','.join('?' * len(models))})", *models)
    for sql, number in (
        ("price >= ?", q.price_min),
        ("price <= ?", q.price_max),
        ("year >= ?", q.year_min),
        ("year <= ?", q.year_max),
        ("mileage_km <= ?", q.mileage_max),
        ("power_hp >= ?", q.power_min),
        # Motorcycles only give a range, so this means "could be": the ranges must overlap.
        ("cc_min IS NOT NULL AND (cc_max IS NULL OR cc_max >= ?)", q.displacement_min),
        ("cc_min <= ?", q.displacement_max),
    ):
        if number is not None:
            add(sql, number)
    if q.transmission is Transmission.automatic:
        add("transmission LIKE 'automatic%'")
    elif q.transmission:
        add("transmission = ?", q.transmission.value)
    if q.city:
        add("instr(city, ?) > 0", fold(q.city))
    for word in fold(q.text or "").split():
        add("instr(search_text, ?) > 0", word)

    sql = f"SELECT {LIGHT_COLUMNS} FROM listings WHERE {' AND '.join(where)} ORDER BY published_at DESC, id"
    with connect() as db:
        return db.execute(sql, args).fetchall()


# ---------------------------------------------------------------- scrape log
def get_fetch(url: str) -> SourceReport | None:
    with connect() as db:
        row = db.execute("SELECT report FROM fetches WHERE url = ?", (url,)).fetchone()
    return SourceReport.model_validate_json(row["report"]) if row else None


def save_fetch(url: str, report: SourceReport) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO fetches (url, fetched_at, report) VALUES (?, ?, ?)",
            (url, report.fetched_at.isoformat(), report.model_dump_json()),
        )


def is_fresh(report: SourceReport) -> bool:
    age = datetime.now(timezone.utc) - report.fetched_at
    return age < timedelta(minutes=config.CACHE_TTL_MINUTES)
