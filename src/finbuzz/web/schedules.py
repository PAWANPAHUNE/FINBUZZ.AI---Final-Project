"""The page where a person switches on the jobs that run by themselves."""

from __future__ import annotations

from datetime import time
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.web.render import page
from finbuzz.web.session import ApiUser, Db, PageUser
from finbuzz.workflows import schedules

router = APIRouter()


@router.get("/schedules")
def schedules_page(request: Request, user: PageUser, db: Db) -> Response:
    return page(request, "schedules.html", user=user, jobs=schedules.listing(db, user))


@router.post("/schedules/{name}")
def switch(
    name: str, user: PageUser, db: Db, at: Annotated[time, Form()], on: Annotated[bool, Form()]
) -> Response:
    _switch(db, user, name, on, at)
    return RedirectResponse("/schedules", 303)


@router.get("/api/schedules")
def listing(user: ApiUser, db: Db) -> dict:
    return {"schedules": schedules.listing(db, user)}


class Wanted(BaseModel):
    on: bool
    at: time | None = None


@router.put("/api/schedules/{name}")
def switch_api(name: str, wanted: Wanted, user: ApiUser, db: Db) -> dict:
    _switch(db, user, name, wanted.on, wanted.at)
    return {"ok": True}


def _switch(db: Database, user: User, name: str, on: bool, at: time | None) -> None:
    if name not in schedules.JOBS:
        raise HTTPException(404, "no such job")
    if at is not None and at.tzinfo is not None:
        raise HTTPException(422, "give the time in India, without a time zone")
    schedules.switch(db, user, name, on=on, at=at)
