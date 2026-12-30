"""The form of a capability for the new app, filled in and read by the same code as the old page.

The browser sends what was typed, box by box, as text. So "1,00,000", a pasted table and a doubt
about whose values these are mean the same in both apps, and no page reads a figure by itself.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError

from finbuzz.core import policy
from finbuzz.files import store
from finbuzz.harness import runs
from finbuzz.services import run as service_run
from finbuzz.services.kit import Capability
from finbuzz.services.registry import get
from finbuzz.services.risk.known import known
from finbuzz.web import forms, mine, once, typed
from finbuzz.web import services as old
from finbuzz.web.problems import problems
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/forms")
MOST_TYPED = 2_000_000


def _held(capability_id: str) -> Capability:
    held = get(capability_id)
    if held is None:
        raise HTTPException(404, "no such capability")
    return held


@router.get("/{capability_id}")
def form(
    request: Request, capability_id: str, user: ApiUser, db: Db, example: bool = False
) -> dict:
    """The boxes with what the person saved before, or with the example when it is asked for. An
    id, a symbol or a market in the address fills its box, as on the old page."""
    held = _held(capability_id)
    fields = forms.fields(held, known(db, user.tenant_id), example=example)
    saved = mine.mine(held, db, user.tenant_id)
    fields = [{**f, "must": True} if f["path"] in saved.asks else f for f in fields]
    return {
        **forms.describe(held), "fields": [old._linked(request, f) for f in fields],
        "slow": held.slow, "has_example": any(f["example"] for f in fields),
        "off": "" if policy.FEATURES[held.feature] else
               f"{held.title} is built but switched off until it is legally cleared",
        "own_page": old.BETTER.get(held.id, ""),
        "files": [{"id": f.id, "name": f.name, "made": f.run_id is not None}
                  for f in store.recent(db, user.tenant_id)]
                 if any(f["widget"] == "file" for f in forms.leaves(fields)) else [],
        "mine": saved.boxes, "mine_whole": saved.whole, "held": saved.held,
    }  # fmt: skip


class Typed(BaseModel):
    sent: dict[Annotated[str, Field(max_length=300)], Annotated[str, Field(max_length=MOST_TYPED)]]
    """The path of each box and the text in it. A tick is "on" or not sent."""
    example: bool = False
    """The boxes were filled with the example."""
    mine: bool = False
    """The person said yes to: I looked at every value, they are mine."""
    explain: bool = False
    question: Annotated[str, Field(max_length=1000)] = ""


@router.post("/{capability_id}", status_code=201)
def start(
    capability_id: str, wanted: Typed, user: ApiUser, db: Db, key: once.ApiKey, reply: Response
) -> dict:
    held = _held(capability_id)
    sent = {k: v.replace("\r\n", "\n") for k, v in wanted.sent.items() if not k.startswith("_")}
    try:
        saved = known(db, user.tenant_id)
        if not wanted.mine:
            old._ask_whose(held, {**sent, "_example": wanted.example and "1"}, saved)
        given = forms.read(held, sent, saved)
        question = wanted.question
        if (
            wanted.example
            and not wanted.mine
            and old.worked_from_example(
                held, sent, given, mine.mine(held, db, user.tenant_id).boxes
            )
        ):
            question = f"{runs.EXAMPLE}{question or held.title}"[:1000]
        run_id = service_run.start(
            db, user, held.id, given, explain=wanted.explain, question=question, once=key
        )
    except service_run.NotAllowed as stop:
        raise HTTPException(403, str(stop)) from None
    except typed.Unclear as unclear:
        raise HTTPException(422, _wrong([{"field": "", "where": "", "problem": unclear.reason}],
                                        isinstance(unclear, old.Doubt))) from None  # fmt: skip
    except ValidationError as error:
        raise HTTPException(422, _wrong(problems(error, held), False)) from None
    return once.made(run_id, key, reply)


def _wrong(found: list[dict], doubt: bool) -> dict:
    """`doubt`: the page must offer the tick that these values are the person's own."""
    return {"problems": found, "doubt": doubt}
