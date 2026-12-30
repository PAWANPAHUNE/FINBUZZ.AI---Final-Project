"""Plain pages for the services: a list, and one form for each capability."""

from __future__ import annotations

import re
from collections.abc import Sequence

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from finbuzz.files import store
from finbuzz.harness import runs
from finbuzz.services import run as service_run
from finbuzz.services.registry import by_service, get
from finbuzz.services.risk.known import known
from finbuzz.web import forms, mine, once, typed
from finbuzz.web.problems import problems, where
from finbuzz.web.render import page
from finbuzz.web.session import Db, PageUser

router = APIRouter()


@router.get("/services")
def services_page(request: Request, user: PageUser) -> Response:
    return page(request, "services.html", user=user, services=sorted(by_service().items()))


LINKED = {
    "file": r"[0-9a-f-]{36}", "idea": r"[0-9a-f-]{36}", "run": r"[0-9a-f-]{36}",
    "note": r"[0-9a-f]{8}",
    "first": r"[0-9a-f]{8}", "second": r"[0-9a-f]{8}",
    "symbol": r"[A-Z0-9][A-Z0-9&.^=_-]{0,39}", "market": r"[A-Z]{2,6}",
    "rule": r"[a-z][a-z0-9_]{1,30}(?:\.[a-z0-9_]{1,30}){1,4}", "on": r"\d{4}-\d\d-\d\d",
}  # fmt: skip
"""Boxes that a link may fill in, and what it may put there: an id, a symbol, a market, the name of
a rule or the day to look at. So no link can put words or figures in a person's mouth."""


BETTER = {"studio.import_skill": "/skills"}
"""Where a page of its own does it better than the form: nobody has a file as letters."""


def _linked(request: Request, field: dict) -> dict:
    kind = field["widget"] if field["widget"] in LINKED else field["name"]
    value = request.query_params.get(kind, "") if kind in LINKED else ""
    if not re.fullmatch(LINKED.get(kind, ""), value) or not value:
        return field
    if field["options"] and value not in field["options"]:
        return field
    return {**field, "start": value}


def _known(request: Request, user) -> dict:
    return known(request.app.state.db, user.tenant_id)


class Doubt(typed.Unclear):
    """What was sent may not be the person's own word. A tick says that it is."""


def _form(
    request: Request, user, held, status: int = 200, *, sent: dict | None = None,
    wrong: Sequence[dict] = (), example: bool = False, doubt: bool = False,
) -> Response:  # fmt: skip
    shown = forms.fields(held, _known(request, user), example=example)
    # What was typed stays. Only the first look at a form fills in anything.
    shown = [_linked(request, f) for f in shown] if sent is None else forms.again(shown, sent)
    more = {}
    if any(f["widget"] == "file" for f in shown):
        more["files"] = store.recent(request.app.state.db, user.tenant_id)
    return page(
        request, "capability.html", status, user=user, held=held, fields=shown, example=example,
        problems=wrong, has_example=any(f["example"] for f in shown), doubt=doubt, **more,
    )  # fmt: skip


def _held(capability_id: str):
    held = get(capability_id)
    if held is None:
        raise HTTPException(404, "no such capability")
    return held


@router.get("/capabilities/{capability_id}")
def capability_page(
    request: Request, capability_id: str, user: PageUser, example: bool = False
) -> Response:
    held = _held(capability_id)
    if page_of_its_own := BETTER.get(held.id):
        return RedirectResponse(page_of_its_own, 303)
    return _form(request, user, held, example=example)


@router.post("/capabilities/{capability_id}")
async def start(request: Request, capability_id: str, user: PageUser, db: Db) -> Response:
    held = _held(capability_id)
    form = await request.form()
    # A browser sends the end of a line as two signs.
    sent = {k: v.replace("\r\n", "\n") for k, v in form.items() if isinstance(v, str)}
    example, doubt, key = bool(sent.get("_example")), False, once.of_form(form)
    try:
        known = _known(request, user)
        if sent.get("_mine") != "on":
            _ask_whose(held, sent, known)
        given = forms.read(held, sent, known)
        question = sent.get("_question", "")[:1000]
        if example and sent.get("_mine") != "on":
            saved = mine.mine(held, request.app.state.db, user.tenant_id).boxes
            if worked_from_example(held, sent, given, saved):
                question = f"{runs.EXAMPLE}{question or held.title}"[:1000]
        run_id = service_run.start(
            db, user, capability_id, given, explain=sent.get("_explain") == "on",
            question=question, once=key,
        )  # fmt: skip
    except service_run.NotAllowed as stop:
        wrong, status = [{"where": "", "problem": str(stop)}], 403
    except typed.Unclear as unclear:
        doubt = isinstance(unclear, Doubt)
        wrong, status = [{"where": "", "problem": unclear.reason}], 422
    except ValidationError as error:
        wrong, status = problems(error, held), 422
    else:
        return once.to_run(run_id, key)
    return _form(request, user, held, status, sent=sent, wrong=wrong, example=example, doubt=doubt)


def _ask_whose(held, sent: dict, known: dict) -> None:
    """Nothing is saved, and no sum is done, with values that only the page put there."""
    if held.writes and sent.get("_example"):
        left = forms.unchanged(forms.fields(held, example=True), sent)
        if left:
            raise Doubt(f"These boxes still hold the example: {_places(left)}. Put in your own "
                        "values, or tick below that these are yours")  # fmt: skip
    if sent.get("market", "IN") != "IN":
        left = forms.unchanged([f for f in forms.fields(held, known) if f["own"]], sent)
        if left:
            raise Doubt(f"{_places(left)}: this is what you saved for India. Put in the values for "
                        "this market, or tick below that they are right here too")  # fmt: skip


def _places(paths: list[str]) -> str:
    """["orders.0.stop", "broker.flat"] is "Orders, row 1, stop; Broker, flat"."""
    parts = [[int(p) if p.isdecimal() else p for p in path.split(".")] for path in paths]
    return "; ".join(where(tuple(p)).capitalize() for p in parts)


def worked_from_example(held, sent: dict, given: dict, own: dict) -> bool:
    """One value of the example that is still in its box makes the answer one about the example,
    not about the person."""
    if forms.still_example(held, sent, own):
        return True
    return held.takes.model_validate(given) == held.takes.model_validate(held.example)
