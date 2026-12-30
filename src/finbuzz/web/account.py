"""Your own account: a new password, and the end of every other sign-in."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse

from finbuzz.core import identity
from finbuzz.web.render import page
from finbuzz.web.session import COOKIE, Db, PageUser

router = APIRouter()
Password = Annotated[str, Form(max_length=identity.MAX_PASSWORD)]


def signed_in(reply: Response, token: str) -> Response:
    # No "secure" flag: the app answers only on this computer, over plain http.
    life = int(identity.SESSION_LIFE.total_seconds())
    reply.set_cookie(COOKIE, token, max_age=life, httponly=True, samesite="strict")
    return reply


def _page(request: Request, user, db, status: int = 200, **more: str) -> Response:
    return page(
        request, "account.html", status, user=user, least=identity.MIN_PASSWORD,
        others=identity.count_sessions(db, user) - 1, **{"error": "", "done": "", **more},
    )  # fmt: skip


@router.get("/account")
def account(request: Request, user: PageUser, db: Db, done: str = "") -> Response:
    said = {"password": "Your password is changed, and every other sign-in is ended.",
            "others": "Every other sign-in is ended."}.get(done, "")  # fmt: skip
    return _page(request, user, db, done=said)


@router.post("/account/password")
def new_password(
    request: Request, user: PageUser, db: Db, now: Password, new: Password, again: Password
) -> Response:
    try:
        if new != again:
            raise identity.IdentityError("the two new passwords differ")
        token = identity.change_password(db, user, request.cookies[COOKIE], now, new)
    except identity.IdentityError as problem:
        return _page(request, user, db, 422, error=f"Not changed: {problem}.")
    except identity.WrongSignIn:
        return _page(request, user, db, 422, error="Not changed: that is not your password now.")
    except identity.TooManyAttempts:
        return _page(request, user, db, 429, error="Too many wrong tries. Wait 15 minutes.")
    return signed_in(RedirectResponse("/account?done=password", 303), token)


@router.post("/account/others")
def end_others(request: Request, user: PageUser, db: Db) -> Response:
    try:
        token = identity.end_others(db, user, request.cookies[COOKIE])
    except identity.IdentityError:
        return RedirectResponse("/sign-in", 303)
    return signed_in(RedirectResponse("/account?done=others", 303), token)
