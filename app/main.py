"""FastAPI app: vehicle-market API (/api/v1), MCP server (/mcp), saved searches and the web UI.

Run with:  uvicorn app.main:app --reload
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from app import api_v1, config, listings, pipeline, store
from app.emailer import smtp_configured
from app.mcp_server import build_mcp
from app.models import Criteria
from app.schema import ApiError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


async def _auto_run_loop(hours: int) -> None:
    """Optional: re-run every saved search every N hours (AUTO_RUN_HOURS)."""
    while True:
        await asyncio.sleep(hours * 3600)
        for search in store.list_searches():
            await pipeline.run_search(search["id"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init_db()
    listings.init_db()
    task = asyncio.create_task(_auto_run_loop(config.AUTO_RUN_HOURS)) if config.AUTO_RUN_HOURS else None
    # An MCP session manager can only be started once, so make a new one each time the app starts.
    mcp = build_mcp()
    app.state.mcp_app = mcp.streamable_http_app()
    async with mcp.session_manager.run():
        yield
    if task:
        task.cancel()


app = FastAPI(
    title="Vehicle Market API",
    description="Second-hand cars and motorcycles for sale in Portugal. Also available to AI agents over MCP at /mcp.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(api_v1.router)


# ---------------------------------------------------------------- errors
@app.exception_handler(ApiError)
async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(exc.to_dict(), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def _invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Under /api/v1 every error has the same shape: {"error": {code, message, suggestions}}."""
    if not request.url.path.startswith("/api/v1"):
        return await request_validation_exception_handler(request, exc)
    # loc is e.g. ("query", "price_max"): skip the first part
    problems = [f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}".removeprefix(": ") for e in exc.errors()]
    return JSONResponse(ApiError("invalid_request", "; ".join(problems)).to_dict(), status_code=422)


# ---------------------------------------------------------------- MCP
class _MCPEndpoint:
    async def __call__(self, scope, receive, send) -> None:
        await scope["app"].state.mcp_app(scope, receive, send)


# A plain route rather than a mount, so clients aren't redirected from /mcp to /mcp/.
app.router.routes.append(Route("/mcp", endpoint=_MCPEndpoint()))


# ---------------------------------------------------------------- saved searches (web UI)
def _get_or_404(search_id: int) -> dict:
    search = store.get_search(search_id)
    if search is None:
        raise HTTPException(404, "Search not found")
    return search


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "email_configured": smtp_configured(),
        "auto_run_hours": config.AUTO_RUN_HOURS,
    }


@app.get("/api/searches", tags=["saved searches"])
def list_searches() -> list[dict]:
    return store.list_searches()


@app.post("/api/searches", status_code=201, tags=["saved searches"])
def create_search(criteria: Criteria) -> dict:
    return _get_or_404(store.create_search(criteria))


@app.get("/api/searches/{search_id}", tags=["saved searches"])
def get_search(search_id: int) -> dict:
    return _get_or_404(search_id)


@app.delete("/api/searches/{search_id}", status_code=204, tags=["saved searches"])
def delete_search(search_id: int) -> None:
    if not store.delete_search(search_id):
        raise HTTPException(404, "Search not found")


@app.post("/api/searches/{search_id}/run", status_code=202, tags=["saved searches"])
def run_search(search_id: int, background: BackgroundTasks) -> dict:
    """Start a run in the background; poll GET /api/searches/{id} for progress."""
    _get_or_404(search_id)
    if pipeline.is_running(search_id):
        raise HTTPException(409, "This search is already running")
    store.set_status(search_id, "running", "Starting…")
    background.add_task(pipeline.run_search, search_id)
    return {"status": "running"}


@app.get("/api/searches/{search_id}/results", tags=["saved searches"])
def get_results(search_id: int) -> list[dict]:
    """The ads found, newest first."""
    _get_or_404(search_id)
    return store.get_matches(search_id)


# The web UI. Mounted last so /api/* and /mcp win.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
