"""FastAPI app: a small JSON API plus the static web UI.

Run with:  uvicorn app.main:app --reload
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from app import config, pipeline, store
from app.emailer import smtp_configured
from app.models import Criteria

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


async def _auto_run_loop(hours: int) -> None:
    """Optional: re-run every saved search every N hours (AUTO_RUN_HOURS)."""
    while True:
        await asyncio.sleep(hours * 3600)
        for search in store.list_searches():
            await pipeline.run_search(search["id"])


@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    task = asyncio.create_task(_auto_run_loop(config.AUTO_RUN_HOURS)) if config.AUTO_RUN_HOURS else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="MotAlert", lifespan=lifespan)


def _get_or_404(search_id: int) -> dict:
    search = store.get_search(search_id)
    if search is None:
        raise HTTPException(404, "Search not found")
    return search


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "llm": config.LLM_MODEL if config.LLM_API_KEY else "heuristic (set HF_TOKEN for the real LLM)",
        "email_configured": smtp_configured(),
        "auto_run_hours": config.AUTO_RUN_HOURS,
    }


@app.get("/api/searches")
def list_searches() -> list[dict]:
    return store.list_searches()


@app.post("/api/searches", status_code=201)
def create_search(criteria: Criteria) -> dict:
    return _get_or_404(store.create_search(criteria))


@app.get("/api/searches/{search_id}")
def get_search(search_id: int) -> dict:
    return _get_or_404(search_id)


@app.delete("/api/searches/{search_id}", status_code=204)
def delete_search(search_id: int) -> None:
    if not store.delete_search(search_id):
        raise HTTPException(404, "Search not found")


@app.post("/api/searches/{search_id}/run", status_code=202)
def run_search(search_id: int, background: BackgroundTasks) -> dict:
    """Start a run in the background; poll GET /api/searches/{id} for progress."""
    _get_or_404(search_id)
    if pipeline.is_running(search_id):
        raise HTTPException(409, "This search is already running")
    store.set_status(search_id, "running", "Starting…")
    background.add_task(pipeline.run_search, search_id)
    return {"status": "running"}


@app.get("/api/searches/{search_id}/results")
def get_results(search_id: int, all: bool = False) -> list[dict]:
    """Good deals, best first. ``?all=true`` also returns listings that didn't qualify."""
    _get_or_404(search_id)
    return store.get_results(search_id, only_qualifying=not all)


# The web UI. Mounted last so /api/* routes win.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
