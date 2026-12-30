"""Plain working screens. The real design comes later."""

from __future__ import annotations

from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from finbuzz.capabilities import catalogue, notes
from finbuzz.core import audit, identity
from finbuzz.services.registry import all_capabilities
from finbuzz.web import spa
from finbuzz.web.account import signed_in
from finbuzz.web.render import page
from finbuzz.web.session import COOKIE, WHO, Db, PageUser

router = APIRouter()
LISTS = {"upstream": "Upstream", "added": "Added", "ideas": "New ideas"}
INDIA = {
    "full": "Free",
    "part": "Free, with a limit",
    "paid": "Paid",
    "us": "US only",
    "us-paid": "US only, paid",
}
WRONG = "That email and password do not match."
LOCKED = "Too many wrong tries. Wait 15 minutes."


def _page(request: Request, name: str, status: int = 200, **values: object) -> Response:
    return page(request, name, status, lists=LISTS, india=INDIA, **values)


@router.get("/health")
def health() -> dict:
    return {"ok": True}


def _way_in(request: Request, status: int = 200, email: str = "", error: str = "") -> Response:
    return page(request, "sign_in.html", status, email=email, error=error, way=spa.way_in())


@router.get("/sign-in")
def sign_in_page(request: Request) -> Response:
    return _way_in(request)


@router.post("/sign-in")
def sign_in(
    request: Request,
    db: Db,
    email: Annotated[str, Form(max_length=identity.MAX_EMAIL)],
    password: Annotated[str, Form(max_length=identity.MAX_PASSWORD)],
) -> Response:
    try:
        token = identity.sign_in(db, email, password)
    except identity.WrongSignIn:
        return _way_in(request, 401, email, WRONG)
    except identity.TooManyAttempts:
        return _way_in(request, 429, email, LOCKED)
    # With this answer, not the next: an open page of somebody else must see it if the network goes.
    user = identity.read_session(db, token)
    request.state.person = user and str(user.id)
    return signed_in(RedirectResponse("/", 303), token)


@router.post("/sign-out")
def sign_out(request: Request, user: PageUser, db: Db) -> Response:
    identity.sign_out(db, user, request.cookies[COOKIE])
    reply = RedirectResponse("/sign-in", 303)
    reply.delete_cookie(COOKIE)
    reply.delete_cookie(WHO)
    return reply


@router.get("/")
def home(user: PageUser) -> Response:
    """The app. Where its files were never built, the plain list."""
    return RedirectResponse("/app/" if spa.is_built() else "/items", 303)


@router.get("/items")
def items(
    request: Request,
    user: PageUser,
    db: Db,
    q: str = "",
    inventory: str = "",
    service: str = "",
    part: str = "",
    starred: str = "",
) -> Response:
    own = notes.mine(db, user)
    # An empty choice in the form arrives as an empty text, not as a missing value.
    found = catalogue.search(q, inventory, service, int(part) if part.isdecimal() else None)
    shown = [i for i in found if not starred or own.get(i.key, notes.EMPTY)["starred"]]
    every = catalogue.items()
    everything = every.values()
    return _page(
        request,
        "items.html",
        user=user,
        items=shown,
        own=own,
        total=len(everything),
        statuses=Counter(i.status for i in everything),
        working=len({k for c in all_capabilities().values() for k in c.items} & {*every}),
        services=sorted({i.service for i in everything}),
        parts=sorted({i.part for i in everything}),
        chosen={
            "q": q,
            "inventory": inventory,
            "service": service,
            "part": part,
            "starred": starred,
        },
    )


@router.get("/items/{key}")
def item(request: Request, key: str, user: PageUser, db: Db) -> Response:
    found = catalogue.items().get(key)
    if found is None:
        raise HTTPException(404, "no such item")
    mine = notes.mine(db, user).get(key, notes.EMPTY)
    carried = [c for c in all_capabilities().values() if key in c.items]
    return _page(
        request, "item.html", user=user, item=found, mine=mine, max_note=notes.MAX_NOTE,
        carried=carried, before=notes.before(db, user, key),
    )  # fmt: skip


@router.post("/items/{key}")
def save_note(
    key: str,
    user: PageUser,
    db: Db,
    note: Annotated[str, Form(max_length=notes.MAX_NOTE)] = "",
    starred: Annotated[bool, Form()] = False,
) -> Response:
    if key not in catalogue.items():
        raise HTTPException(404, "no such item")
    notes.save(db, user, key, note, starred)
    return RedirectResponse(f"/items/{key}", 303)


@router.post("/items/{key}/before/delete")
def forget_before(key: str, user: PageUser, db: Db) -> Response:
    notes.forget_before(db, user, key)
    return RedirectResponse(f"/items/{key}", 303)


@router.get("/activity")
def activity(request: Request, user: PageUser, db: Db) -> Response:
    with db.space(user.tenant_id) as conn:
        events = audit.recent(conn)
    return _page(request, "activity.html", user=user, events=events)
