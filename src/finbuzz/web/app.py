"""The web app: security checks around every request, then pages and API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from finbuzz.core.config import Settings
from finbuzz.core.db import Database
from finbuzz.core.identity import SESSION_LIFE, read_session
from finbuzz.files import store
from finbuzz.harness.runs import KeyUsed
from finbuzz.services.registry import all_capabilities
from finbuzz.upstream import NotHere
from finbuzz.web import (
    account,
    answers,
    api,
    events,
    files,
    form_api,
    gym,
    harness,
    missions,
    names,
    pages,
    schedules,
    services,
    sources,
    spa,
    stop,
    tour,
    trying,
    work,
    workflows,
)
from finbuzz.web.render import page
from finbuzz.web.session import COOKIE, WHO
from finbuzz.web.today import page as today_page

# Cookies are shared between ports. The name of our own keeps ours from other local programs.
HOSTS = ["finbuzz.localhost", "127.0.0.1", "localhost"]
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}


async def _guard(request: Request, go_on: Callable[[Request], Awaitable[Response]]) -> Response:
    """A change must come from our own pages; every reply carries the safety headers."""
    own = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if request.method not in SAFE_METHODS and request.headers.get("origin") != own:
        reply: Response = PlainTextResponse("This request did not come from Finbuzz.", 403)
    else:
        reply = await go_on(request)
    reply.headers.update(HEADERS)
    if person := getattr(request.state, "person", None):
        # A page that is still open for somebody else sees by it that it must begin afresh.
        reply.headers["X-Finbuzz-Person"] = person
        if request.cookies.get(WHO) != person and request.url.path != "/sign-out":
            life = int(SESSION_LIFE.total_seconds())
            reply.set_cookie(WHO, person, max_age=life, samesite="strict")
    kept = request.url.path.startswith(spa.ASSETS) and reply.status_code == 200
    if not kept and not request.url.path.startswith("/static"):
        reply.headers["Cache-Control"] = "no-store"
    return reply


async def _bad_input(request: Request, error: RequestValidationError) -> Response:
    """Names the field and the problem, never the value: it may be a password."""
    opened = request.method in SAFE_METHODS and _is_page(request)
    if opened and all(e["loc"][0] == "path" for e in error.errors()):
        return await _lost(request)
    problems = [{"field": e["loc"][-1], "problem": e["msg"]} for e in error.errors()]
    return JSONResponse({"detail": problems}, 422)


async def _not_found(request: Request, error: StarletteHTTPException) -> Response:
    if error.status_code == 404 and _is_page(request):
        return await _lost(request)
    return await http_exception_handler(request, error)


async def _key_lost(request: Request, error: store.KeyLost) -> Response:
    return PlainTextResponse(f"Not done: {error}.", 503)


async def _no_original(request: Request, error: NotHere) -> Response:
    detail = "The original skills are missing on this computer. Put their folder back as "
    return JSONResponse({"detail": detail + "upstream/claude-trading-skills."}, 503)


async def _key_used(request: Request, error: KeyUsed) -> Response:
    return JSONResponse({"detail": str(error)}, 409)


def _is_page(request: Request) -> bool:
    """A program gets its answer as plain data."""
    return not request.url.path.startswith(("/api/", "/static/", spa.ASSETS))


async def _lost(request: Request) -> Response:
    """A wrong address is a page with the menu."""
    token = request.cookies.get(COOKIE)
    user = await run_in_threadpool(read_session, request.app.state.db, token) if token else None
    return page(request, "lost.html", 404, user=user)


def create_app(settings: Settings) -> FastAPI:
    db = Database(settings.app_url)
    store.use(settings.finbuzz_data_dir)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        db.open()
        # Loading them takes two seconds. The first visitor would wait for it before an empty page.
        all_capabilities()
        yield
        db.close()

    # The automatic API pages load files from another site, so they stay off.
    app = FastAPI(title="Finbuzz", lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = db
    app.state.has_groq_key = bool(settings.groq_key)
    app.state.hub = events.Hub(settings.app_url)
    app.add_exception_handler(RequestValidationError, _bad_input)
    app.add_exception_handler(StarletteHTTPException, _not_found)
    app.add_exception_handler(KeyUsed, _key_used)
    app.add_exception_handler(store.KeyLost, _key_lost)
    app.add_exception_handler(NotHere, _no_original)
    app.middleware("http")(_guard)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)
    app.include_router(pages.router)
    app.include_router(account.router)
    app.include_router(work.router)
    app.include_router(services.router)
    app.include_router(stop.router)
    app.include_router(workflows.router)
    app.include_router(files.router)
    app.include_router(sources.router)
    app.include_router(missions.router)
    app.include_router(gym.router)
    app.include_router(schedules.router)
    app.include_router(form_api.router)
    app.include_router(spa.router)
    app.include_router(tour.router)
    app.include_router(names.router)
    app.include_router(trying.router)
    app.include_router(today_page.router)
    app.include_router(events.router)
    app.include_router(harness.router)
    app.include_router(answers.router)
    app.include_router(api.router)
    app.mount("/static", StaticFiles(directory=Path(__file__).with_name("static")), name="static")
    return app
