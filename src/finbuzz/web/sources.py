"""The page of the data sources. Its switches are here because only a person may turn them."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from finbuzz.data import switches
from finbuzz.data.asking import fetch_runs
from finbuzz.web.render import page
from finbuzz.web.session import Db, PageUser

router = APIRouter()


@router.get("/sources")
def sources_page(request: Request, user: PageUser, db: Db) -> Response:
    with db.shared() as conn:
        alive = fetch_runs(conn)
    return page(
        request, "sources.html", user=user, sources=switches.overview(db, user.tenant_id),
        fits=switches.fits, alive=alive, may_switch=user.user_class == "founder",
    )  # fmt: skip


@router.post("/sources/{source}/{switch}")
def turn(
    source: str, switch: switches.Switch, user: PageUser, db: Db, on: Annotated[bool, Form()]
) -> Response:
    """The founder carries the risk of a source's terms, so nobody else can take it on."""
    if user.user_class != "founder":
        raise HTTPException(403, "only the founder can switch a source")
    if not switches.turn(db, user, source, switch, on):
        raise HTTPException(404, "there is no such switch")
    return RedirectResponse(f"/sources#{source}", 303)
