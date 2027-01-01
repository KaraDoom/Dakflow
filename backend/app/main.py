import logging
from decimal import Decimal

from fastapi import FastAPI, Request
from fastapi.encoders import ENCODERS_BY_TYPE
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .api import admin, appointments, auth, business, connections, invitations, mailings, proposals, public
from .config import settings
from .db import system_session
from .errors import Problem
from .invoicing import explain

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Clivoy", docs_url=None, redoc_url=None, openapi_url=None)
ENCODERS_BY_TYPE[Decimal] = str  # money leaves as text, never as a float
MAX_BODY = 3 * 1024 * 1024 + 64 * 1024  # a 3 MB file and the form around it


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        # Browsers cannot add this header from another site, so forged requests stop here.
        # Mail apps cannot add it either, so one-click opt-out is the exception.
        if "x-clivoy" not in request.headers and not request.url.path.startswith("/api/public/opt-out/"):
            return JSONResponse({"message": "This request is not allowed."}, 403)
        length = request.headers.get("content-length")
        if (length is None and "transfer-encoding" in request.headers) or int(length or 0) > MAX_BODY:
            return JSONResponse({"message": "This is too large. The limit is 3 MB."}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.exception_handler(Problem)
def problem(_: Request, e: Problem):
    return JSONResponse({"message": e.message, "field": e.field}, e.status)


@app.exception_handler(RequestValidationError)
def invalid(_: Request, e: RequestValidationError):
    first = e.errors()[0]
    place = [str(p) for p in first["loc"] if p != "body"]
    return JSONResponse({"message": explain(first), "field": ".".join(place)}, 422)


@app.get("/api/health")
def health():
    with system_session() as s:
        s.execute(text("SELECT 1"))
    return {"ok": True}


for module in (auth, public, business, appointments, connections, invitations, mailings, proposals, admin):
    app.include_router(module.router, prefix="/api")

settings()  # fail at start-up, not at the first request, if a setting is wrong
