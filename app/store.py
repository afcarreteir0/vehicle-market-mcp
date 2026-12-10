"""Tiny SQLite persistence (standard library only - no server, no ORM, no migrations).

Two tables:
  searches - saved criteria + status of the last run
  results  - every analysed listing, unique per (search, link), so a listing is
             scored once and emailed at most once.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app import config
from app.models import Criteria, Deal, Listing

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    criteria    TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    last_run_at TEXT,
    status      TEXT NOT NULL DEFAULT 'idle',   -- idle | running | done | error
    message     TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS results (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id  INTEGER NOT NULL REFERENCES searches(id) ON DELETE CASCADE,
    link       TEXT NOT NULL,
    listing    TEXT NOT NULL,
    deal       TEXT NOT NULL,
    score      INTEGER NOT NULL,
    qualifies  INTEGER NOT NULL,                 -- 1 = meets the search's thresholds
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
    counts = db.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(qualifies), 0) AS good FROM results WHERE search_id = ?",
        (row["id"],),
    ).fetchone()
    item["total_results"], item["good_results"] = counts["total"], counts["good"]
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


# ------------------------------------------------------------------ results
def known_links(search_id: int) -> set[str]:
    with connect() as db:
        rows = db.execute("SELECT link FROM results WHERE search_id = ?", (search_id,)).fetchall()
        return {r["link"] for r in rows}


def save_result(search_id: int, listing: Listing, deal: Deal, qualifies: bool) -> bool:
    """Insert a result. Returns False if this listing was already stored (duplicate)."""
    with connect() as db:
        cur = db.execute(
            "INSERT OR IGNORE INTO results "
            "(search_id, link, listing, deal, score, qualifies, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                search_id,
                listing.link,
                listing.model_dump_json(),
                deal.model_dump_json(),
                deal.score,
                int(qualifies),
                _now(),
            ),
        )
        return cur.rowcount == 1


def _result_row(row: sqlite3.Row) -> dict:
    return {
        "listing": json.loads(row["listing"]),
        "deal": json.loads(row["deal"]),
        "qualifies": bool(row["qualifies"]),
        "emailed": bool(row["emailed"]),
        "created_at": row["created_at"],
    }


def get_results(search_id: int, only_qualifying: bool = True) -> list[dict]:
    sql = "SELECT * FROM results WHERE search_id = ?"
    if only_qualifying:
        sql += " AND qualifies = 1"
    sql += " ORDER BY score DESC, id DESC"
    with connect() as db:
        return [_result_row(r) for r in db.execute(sql, (search_id,)).fetchall()]


def unemailed_qualifying(search_id: int, limit: int) -> list[tuple[Listing, Deal]]:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM results WHERE search_id = ? AND qualifies = 1 AND emailed = 0 "
            "ORDER BY score DESC LIMIT ?",
            (search_id, limit),
        ).fetchall()
    return [
        (Listing(**json.loads(r["listing"])), Deal(**json.loads(r["deal"]))) for r in rows
    ]


def mark_emailed(search_id: int, links: list[str]) -> None:
    with connect() as db:
        db.executemany(
            "UPDATE results SET emailed = 1 WHERE search_id = ? AND link = ?",
            [(search_id, link) for link in links],
        )
