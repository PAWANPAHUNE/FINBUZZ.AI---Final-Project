"""One press of a button starts one piece of work, also when the browser sends it twice.

Every form that starts something holds a new key (`form_key()` in the template). A program sends a
key of its own in the header `Idempotency-Key`, and may then safely repeat a request that it got no
answer to.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from markupsafe import Markup

from finbuzz.harness.runs import Once

FIELD = "_key"
HEADER = "Idempotency-Key"
LONGEST = 200
TWICE = (
    "The same form came twice in a row, so Finbuzz did it once, and this is what came of it. To do "
    "it a second time, open the form again."
)


def form_key() -> Markup:
    """A browser may fill a hidden box with its old value when a page is loaded again."""
    return Markup('<input type="hidden" name="{}" value="{}" autocomplete="off">').format(
        FIELD, secrets.token_urlsafe(12)
    )


def of_form(form: Mapping) -> Once | None:
    key = form.get(FIELD)
    return Once(key[:LONGEST]) if isinstance(key, str) and key else None


def _of_request(request: Request) -> Once | None:
    key = request.headers.get(HEADER, "")
    if len(key) > LONGEST:
        raise HTTPException(422, f"{HEADER} may have at most {LONGEST} characters")
    return Once(key, timedelta(days=1), strict=True) if key else None


ApiKey = Annotated[Once | None, Depends(_of_request)]


def to_run(run_id: UUID, once: Once | None, where: str = "runs") -> Response:
    return RedirectResponse(f"/{where}/{run_id}{'?twice=1' if once and once.again else ''}", 303)


def made(run_id: UUID, once: Once | None, reply: Response) -> dict:
    """201 for a new run. A repeat gets the first run, with 200."""
    if once is None or not once.again:
        return {"id": run_id}
    reply.status_code = 200
    return {"id": run_id, "again": True}
