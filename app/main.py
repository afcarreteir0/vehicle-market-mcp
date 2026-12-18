"""FastAPI app: MotoRadar API (/api/v1), MCP server (/mcp) and the web UI.

Run with:  uvicorn app.main:app --reload
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from app import api_v1, listings
from app.mcp_server import build_mcp
from app.schema import ApiError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    listings.init_db()
    # An MCP session manager can only be started once, so make a new one each time the app starts.
    mcp = build_mcp()
    app.state.mcp_app = mcp.streamable_http_app()
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="MotoRadar API",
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


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


# The web UI. Mounted last so /api/* and /mcp win.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
