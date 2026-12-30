"""Who is asking."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from finbuzz.core.db import Database
from finbuzz.core.identity import User, read_session

COOKIE = "finbuzz_session"
WHO = "finbuzz_who"
"""Who is signed in, for a page to read, also with Finbuzz out of reach. It opens nothing."""


def database(request: Request) -> Database:
    return request.app.state.db


Db = Annotated[Database, Depends(database)]


def _user(request: Request, db: Db) -> User | None:
    token = request.cookies.get(COOKIE)
    user = read_session(db, token) if token else None
    request.state.person = user and str(user.id)
    return user


def page_user(user: Annotated[User | None, Depends(_user)]) -> User:
    if user is None:
        raise HTTPException(303, headers={"Location": "/sign-in"})
    return user


def api_user(user: Annotated[User | None, Depends(_user)]) -> User:
    if user is None:
        raise HTTPException(401, "sign in first")
    return user


PageUser = Annotated[User, Depends(page_user)]
ApiUser = Annotated[User, Depends(api_user)]
