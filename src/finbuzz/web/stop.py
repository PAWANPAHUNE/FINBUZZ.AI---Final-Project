"""The emergency stop. It writes the stop switch itself, so it needs no worker and no run."""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from psycopg_pool import PoolTimeout

from finbuzz.core.db import storable
from finbuzz.services.risk import switch
from finbuzz.web.render import page
from finbuzz.web.session import Db, PageUser

router = APIRouter()
log = logging.getLogger(__name__)
NO_REASON = "Stopped on the stop page"
LONGEST_REASON = 500


@router.get("/stop")
def stop_page(request: Request, user: PageUser, db: Db) -> Response:
    with db.space(user.tenant_id) as conn:
        now = switch.newest(conn)
    return page(request, "stop.html", user=user, now=now, failed=False)


@router.post("/stop")
def stop(request: Request, user: PageUser, db: Db, reason: Annotated[str, Form()] = "") -> Response:
    """Every press is a stop of its own: an older one may have been taken back since."""
    said = str(storable(reason)).strip()[:LONGEST_REASON] or NO_REASON
    try:
        with db.space(user.tenant_id) as conn:
            switch.stop(conn, said, f"stop-page:{uuid4()}")
    except (psycopg.Error, PoolTimeout):
        log.exception("the stop page could not save a stop")
        return page(request, "stop.html", 503, user=user, now=None, failed=True)
    return RedirectResponse("/stop", 303)
