"""Accounts, passwords and sessions."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from finbuzz.core import audit
from finbuzz.core.db import Database

MIN_PASSWORD = 12
MAX_PASSWORD = 1000
MAX_EMAIL = 320
MAX_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
SESSION_LIFE = timedelta(days=7)

_hasher = PasswordHasher()
# Checked when the email is unknown, so both cases take the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe())


class IdentityError(ValueError):
    """An account could not be made; the text is safe to show."""


class WrongSignIn(Exception):
    """Email and password do not match an account."""


class TooManyAttempts(Exception):
    """This email is locked for a while."""


@dataclass(frozen=True)
class User:
    id: UUID
    tenant_id: UUID
    email: str
    user_class: str = "tester"


def _good_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise IdentityError(f"the password needs at least {MIN_PASSWORD} characters")
    if len(password) > MAX_PASSWORD:
        raise IdentityError(f"the password may have at most {MAX_PASSWORD} characters")


def create_user(owner_url: str, email: str, password: str) -> None:
    """Runs as the database owner from the command line. The web app has no sign-up."""
    _good_password(password)
    if "@" not in email.strip("@") or len(email) > MAX_EMAIL:
        raise IdentityError("that is not an email address")
    try:
        with psycopg.connect(owner_url) as conn:
            tenant = conn.execute(
                "INSERT INTO auth.tenants DEFAULT VALUES RETURNING id"
            ).fetchone()[0]
            conn.execute(
                # The first account on this computer is the founder's.
                "INSERT INTO auth.users (tenant_id, email, password_hash, user_class) VALUES "
                "(%s, %s, %s, CASE WHEN EXISTS "
                "(SELECT FROM auth.users WHERE user_class = 'founder') "
                "THEN 'tester' ELSE 'founder' END)",
                (tenant, email.strip().lower(), _hasher.hash(password)),
            )
    except psycopg.errors.UniqueViolation as error:
        raise IdentityError("that email already has an account") from error


def reset_password(owner_url: str, email: str, password: str) -> None:
    """For a forgotten one. Runs as the database owner from the command line, and ends every
    sign-in of that account."""
    _good_password(password)
    with psycopg.connect(owner_url) as conn:
        found = conn.execute(
            "UPDATE auth.users SET password_hash = %s WHERE email = %s RETURNING id",
            (_hasher.hash(password), email.strip().lower()),
        ).fetchone()
        if found is None:
            raise IdentityError("there is no account with that email")
        conn.execute("DELETE FROM auth.sessions WHERE user_id = %s", found)
        conn.execute("DELETE FROM auth.sign_in_attempts WHERE email = %s", (email.strip().lower(),))


def _matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerificationError:
        return False


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def sign_in(db: Database, email: str, password: str) -> str:
    """Returns a new session token. Only its hash is stored."""
    email = email.strip().lower()
    found = _check(db, email, password)
    who = User(found["user_id"], found["tenant_id"], email)
    token = secrets.token_urlsafe(32)
    with db.space(who.tenant_id) as conn:
        if not conn.execute(
            "SELECT auth.sign_in(%s, %s, %s, %s) AS done",
            (who.id, found["password_hash"], _digest(token), SESSION_LIFE),
        ).fetchone()["done"]:
            raise WrongSignIn  # The password was changed a moment ago.
        audit.record(conn, who, "sign_in")
    return token


def _check(db: Database, email: str, password: str) -> dict:
    """The account, if the password is right. Wrong tries count wherever they are made."""
    # One transaction, so the check and the count cannot be split by another try.
    with db.shared() as conn:
        locked = conn.execute(
            "SELECT auth.is_locked(%s, %s, %s) AS yes", (email, MAX_FAILURES, LOCK_WINDOW)
        ).fetchone()["yes"]
        found = conn.execute("SELECT * FROM auth.find_user(%s)", (email,)).fetchone()
        right = not locked and _matches(found["password_hash"] if found else _DUMMY_HASH, password)
        if not locked and not (found and right):
            conn.execute("SELECT auth.record_failure(%s)", (email,))
    if locked:
        raise TooManyAttempts
    if not (found and right):
        raise WrongSignIn
    return found


def _open(conn: psycopg.Connection, user: User) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("SELECT auth.open_session(%s, %s, %s)", (user.id, _digest(token), SESSION_LIFE))
    return token


def change_password(db: Database, user: User, token: str, now: str, new: str) -> str:
    """Ends every sign-in of this person and gives a new token for this browser."""
    _good_password(new)
    _check(db, user.email, now)
    return _start_again(db, user, token, _hasher.hash(new), "password.change")


def end_others(db: Database, user: User, token: str) -> str:
    """The same, with the password as it is. Gives a new token for this browser."""
    return _start_again(db, user, token, None, "sessions.end")


def _start_again(db: Database, user: User, token: str, hashed: str | None, what: str) -> str:
    with db.space(user.tenant_id) as conn:
        try:
            conn.execute("SELECT auth.start_again(%s, %s)", (_digest(token), hashed))
        except psycopg.errors.RaiseException:  # Two presses: the first one ended this session.
            raise IdentityError("this sign-in has ended. Sign in again") from None
        audit.record(conn, user, what)
        return _open(conn, user)


def count_sessions(db: Database, user: User) -> int:
    with db.shared() as conn:
        return conn.execute("SELECT auth.count_sessions(%s) AS n", (user.id,)).fetchone()["n"]


def read_session(db: Database, token: str) -> User | None:
    with db.shared() as conn:
        row = conn.execute(
            "SELECT user_id AS id, tenant_id, email, user_class FROM auth.read_session(%s)",
            (_digest(token),),
        ).fetchone()
    return User(**row) if row else None


def sign_out(db: Database, user: User, token: str) -> None:
    with db.space(user.tenant_id) as conn:
        conn.execute("SELECT auth.close_session(%s)", (_digest(token),))
        audit.record(conn, user, "sign_out")
