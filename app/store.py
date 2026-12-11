"""SQLite persistence of the saved searches (standard library only - no server, no ORM).

Two tables:
  searches - saved criteria + status of the last run
  matches  - every ad a search found, unique per (search, link), so an ad is emailed at most once.

The ads themselves, as served by the API, are in listings.py.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app import config
from app.models import Criteria, Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    criteria    TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    last_run_at TEXT,
    status      TEXT NOT NULL DEFAULT 'idle',   -- idle | running | done | error
    message     TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS matches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id  INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    link       TEXT NOT NULL,
    listing    TEXT NOT NULL,
    emailed    INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (search_id, link)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
        db.executescript(SCHEMA)
        # Databases from before ads stopped being scored: keep their ads, and don't email them all now.
        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'results'").fetchone():
            db.execute(
                "INSERT OR IGNORE INTO matches (search_id, link, listing, emailed, created_at) "
                "SELECT search_id, link, listing, 1, created_at FROM results"
            )
        # A run that was interrupted by a restart is not running any more.
        db.execute(
            "UPDATE searches SET status='idle', message='Interrupted by restart' WHERE status='running'"
        )


# ------------------------------------------------------------------ searches
def _search_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "criteria": json.loads(row["criteria"]),
        "created_at": row["created_at"],
        "last_run_at": row["last_run_at"],
        "status": row["status"],
        "message": row["message"],
    }


def create_search(criteria: Criteria) -> int:
    with connect() as db:
        cur = db.execute(
            "INSERT INTO searches (criteria, created_at) VALUES (?, ?)",
            (criteria.model_dump_json(), _now()),
        )
        return cur.lastrowid


def _with_counts(db: sqlite3.Connection, row: sqlite3.Row) -> dict:
    item = _search_row(row)
    item["total_results"] = db.execute(
        "SELECT COUNT(*) FROM matches WHERE search_id = ?", (row["id"],)
    ).fetchone()[0]
    return item


def list_searches() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT * FROM searches ORDER BY id DESC").fetchall()
        return [_with_counts(db, row) for row in rows]


def get_search(search_id: int) -> dict | None:
    with connect() as db:
        row = db.execute("SELECT * FROM searches WHERE id = ?", (search_id,)).fetchone()
        return _with_counts(db, row) if row else None


def delete_search(search_id: int) -> bool:
    with connect() as db:
        return db.execute("DELETE FROM searches WHERE id = ?", (search_id,)).rowcount > 0


def set_status(search_id: int, status: str, message: str = "", finished: bool = False) -> None:
    with connect() as db:
        if finished:
            db.execute(
                "UPDATE searches SET status=?, message=?, last_run_at=? WHERE id=?",
                (status, message, _now(), search_id),
            )
        else:
            db.execute(
                "UPDATE searches SET status=?, message=? WHERE id=?", (status, message, search_id)
            )


# ------------------------------------------------------------------ matches
def save_matches(search_id: int, items: list[Listing]) -> int:
    """Store the ads a search found (``items``: newest first). Known ads are updated. Returns how many are new."""
    with connect() as db:
        known = {r["link"] for r in db.execute("SELECT link FROM matches WHERE search_id = ?", (search_id,))}
        db.executemany(
            "INSERT INTO matches (search_id, link, listing, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (search_id, link) DO UPDATE SET listing = excluded.listing",
            # oldest first, so that the highest id is the newest ad
            [(search_id, item.link, item.model_dump_json(), _now()) for item in reversed(items)],
        )
    return len({item.link for item in items} - known)


def get_matches(search_id: int) -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT * FROM matches WHERE search_id = ? ORDER BY id DESC", (search_id,)).fetchall()
    return [
        {"listing": json.loads(r["listing"]), "emailed": bool(r["emailed"]), "created_at": r["created_at"]}
        for r in rows
    ]


def unemailed(search_id: int, limit: int) -> list[Listing]:
    with connect() as db:
        rows = db.execute(
            "SELECT listing FROM matches WHERE search_id = ? AND emailed = 0 ORDER BY id DESC LIMIT ?",
            (search_id, limit),
        ).fetchall()
    return [Listing.model_validate_json(r["listing"]) for r in rows]


def mark_emailed(search_id: int, links: list[str]) -> None:
    with connect() as db:
        db.executemany(
            "UPDATE matches SET emailed = 1 WHERE search_id = ? AND link = ?",
            [(search_id, link) for link in links],
        )
