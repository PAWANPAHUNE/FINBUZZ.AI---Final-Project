"""`Try it` in the guide: the example of a feature starts as it is, with all that it needs.

A document that an example reads comes with Finbuzz. It is about a company that does not exist,
says so on its first page, and is put among your files once.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import ValidationError

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.files import kinds, store
from finbuzz.harness.runs import EXAMPLE
from finbuzz.services import registry
from finbuzz.services import run as service_run
from finbuzz.services.portfolio import store as portfolios
from finbuzz.web import once, tour
from finbuzz.web.after import GYM
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/tour")
FILES = Path(__file__).parent / "examples"
"""The question and the values of each example stand with its service and in the guide's texts."""


@router.post("/{key}/try", status_code=201)
def try_it(key: str, user: ApiUser, db: Db, pressed: once.ApiKey, reply: Response) -> dict:
    feature = next((f for f in tour.features() if f.key == key), None)
    held = registry.get(feature.example) if feature else None
    if feature is None or held is None:
        raise HTTPException(404, "no such feature")
    if held.writes or held.id == GYM:
        raise _needs("It starts with your own words", held.id)
    given = {**held.example, **feature.try_with}
    if feature.try_file:
        given["file"] = str(_file(db, user, feature.try_file))
    given |= _own(db, user, given, feature.first)
    try:
        made = service_run.start(db, user, held.id, given, question=f"{EXAMPLE}{held.title}",
                                 once=pressed)  # fmt: skip
    except service_run.NotAllowed as stop:
        raise HTTPException(403, str(stop)) from None
    except ValidationError:
        raise _needs("This example needs values of yours", held.id) from None
    return {**once.made(made, pressed, reply), "opens": held.id}


def _needs(why: str, opens: str) -> HTTPException:
    """What cannot run by itself says which service to open instead."""
    return HTTPException(409, {"why": f"{why}.", "opens": opens})


def _file(db: Database, user: User, name: str) -> UUID:
    """The same document is not put there twice, also when you renamed nothing for weeks."""
    content = (FILES / name).read_bytes()
    with db.space(user.tenant_id) as conn:
        there = conn.execute(
            "SELECT id FROM files WHERE user_id = %s AND name = %s AND size = %s "
            "AND privacy = 'model' AND run_id IS NULL ORDER BY created_at DESC LIMIT 1",
            (user.id, name, len(content)),
        ).fetchone()
    if there:
        return there["id"]
    try:
        # It is invented, so a model may read it.
        return store.save(db, user, name, content, privacy="model", once=True).id
    except kinds.Refused as no:
        raise HTTPException(422, str(no)) from None


def _own(db: Database, user: User, given: dict, first: str) -> dict:
    """The example names a portfolio or an account that you need not have."""
    if "portfolio" in given:
        with db.space(user.tenant_id) as conn:
            names = [p["name"] for p in portfolios.listed(conn) if not p["plan"]]
        kind = "portfolio"
    elif isinstance(given.get("account"), str):
        with db.space(user.tenant_id) as conn:
            rows = conn.execute("SELECT name FROM practice_accounts WHERE kind = 'own' "
                                "ORDER BY opened_on DESC, name").fetchall()  # fmt: skip
        names, kind = [r["name"] for r in rows], "account"
    else:
        return {}
    if not names:
        raise _needs(f"You have no {'saved portfolio' if kind == 'portfolio' else kind} yet, and "
                     "this example reads one", first)  # fmt: skip
    return {kind: given[kind] if given[kind] in names else names[0]}
