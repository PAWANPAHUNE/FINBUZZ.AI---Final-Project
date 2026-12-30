from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi.testclient import TestClient

from finbuzz.core.config import Settings
from finbuzz.core.identity import MAX_FAILURES, MAX_PASSWORD, IdentityError, create_user

from .conftest import HOME, PASSWORD, signed_in

ORIGIN = {"Origin": HOME}
EMAIL = "asha@example.com"


def attempt(client: TestClient, password: str, email: str = EMAIL):
    return client.post("/sign-in", data={"email": email, "password": password}, headers=ORIGIN)


@pytest.mark.parametrize("path", ["/", "/items/N-01", "/activity"])
def test_a_page_sends_a_visitor_to_sign_in(client: TestClient, path: str) -> None:
    reply = client.get(path)

    assert (reply.status_code, reply.headers["location"]) == (303, "/sign-in")


@pytest.mark.parametrize("path", ["/api/items", "/api/items/N-01", "/api/activity"])
def test_the_api_refuses_a_visitor(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


def test_every_route_needs_a_sign_in_unless_listed(client: TestClient) -> None:
    # An asset is code and looks of the pages, the same for everybody. Nothing of a person.
    public = {"/sign-in", "/health", "/app/assets/{name}"}
    routes = [
        (method, path)
        for path, methods in client.app.openapi()["paths"].items()
        for method in methods
        if path not in public
    ]
    replies = {
        r: client.request(r[0], r[1].replace("{key}", "N-01"), headers=ORIGIN) for r in routes
    }

    # A saved note also answers 303, so the address matters as well as the number.
    assert len(replies) >= 8
    assert [
        r
        for r, reply in replies.items()
        if reply.status_code != 401 and reply.headers.get("location") != "/sign-in"
    ] == []


def test_the_right_password_opens_the_app_and_sign_out_closes_it(asha: TestClient) -> None:
    cookie = asha.cookies["finbuzz_session"]
    assert asha.get("/items").status_code == 200

    asha.post("/sign-out", headers=ORIGIN)
    asha.cookies.set("finbuzz_session", cookie)

    assert asha.get("/items").status_code == 303


def test_a_wrong_password_and_an_unknown_email_look_the_same(
    client: TestClient, settings: Settings
) -> None:
    create_user(settings.owner_url, EMAIL, PASSWORD)
    wrong, unknown = attempt(client, "nope"), attempt(client, "nope", "nobody@example.com")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.text.replace(EMAIL, "") == unknown.text.replace("nobody@example.com", "")


def test_repeated_failures_lock_the_account_for_a_while(
    client: TestClient, settings: Settings
) -> None:
    create_user(settings.owner_url, EMAIL, PASSWORD)
    for _ in range(MAX_FAILURES):
        attempt(client, "nope")

    assert attempt(client, PASSWORD).status_code == 429


def test_many_tries_at_once_cannot_beat_the_lock(client: TestClient, settings: Settings) -> None:
    create_user(settings.owner_url, EMAIL, PASSWORD)
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(lambda _: attempt(client, "nope").status_code, range(12)))

    assert codes.count(401) == MAX_FAILURES


@pytest.mark.parametrize(("minutes_since_last", "code"), [(14, 429), (16, 303)])
def test_the_lock_lasts_15_minutes_from_the_last_wrong_try(
    client: TestClient,
    settings: Settings,
    owner: psycopg.Connection,
    minutes_since_last: int,
    code: int,
) -> None:
    create_user(settings.owner_url, EMAIL, PASSWORD)
    for minutes_before_last in (14, 9, 6, 3, 0):
        owner.execute(
            "INSERT INTO auth.sign_in_attempts VALUES (%s, now() - make_interval(mins => %s))",
            (EMAIL, minutes_since_last + minutes_before_last),
        )

    assert attempt(client, PASSWORD).status_code == code


def test_a_refused_form_does_not_repeat_the_password(client: TestClient) -> None:
    reply = attempt(client, "s3cret" * 400)

    assert reply.status_code == 422
    assert "s3cret" not in reply.text


def test_an_account_cannot_be_made_that_could_never_sign_in(settings: Settings) -> None:
    with pytest.raises(IdentityError, match="most"):
        create_user(settings.owner_url, EMAIL, "x" * (MAX_PASSWORD + 1))


def test_an_expired_session_no_longer_works(asha: TestClient, owner: psycopg.Connection) -> None:
    owner.execute("UPDATE auth.sessions SET expires_at = now() - interval '1 second'")

    assert asha.get("/api/items").status_code == 401


def test_the_database_never_holds_the_password_or_the_session_token(
    asha: TestClient, owner: psycopg.Connection
) -> None:
    rows = owner.execute(
        "SELECT u.password_hash, encode(s.token_hash, 'escape') "
        "FROM auth.users u JOIN auth.sessions s ON s.user_id = u.id"
    ).fetchone()

    assert rows[0].startswith("$argon2id$")
    assert asha.cookies["finbuzz_session"] not in rows[1]


def test_the_cookie_cannot_be_read_by_scripts_or_sent_from_other_sites(
    client: TestClient, settings: Settings
) -> None:
    create_user(settings.owner_url, EMAIL, PASSWORD)
    header = attempt(client, PASSWORD).headers["set-cookie"].lower()

    assert "httponly" in header and "samesite=strict" in header


@pytest.mark.parametrize("origin", [{}, {"Origin": "https://evil.example"}])
def test_a_change_sent_from_another_site_is_refused(asha: TestClient, origin: dict) -> None:
    assert asha.post("/items/N-01", data={"note": "x"}, headers=origin).status_code == 403


def test_a_strange_host_name_is_refused(client: TestClient) -> None:
    assert client.get("/sign-in", headers={"Host": "evil.example"}).status_code == 400


def test_a_short_password_or_a_repeated_email_is_refused(
    owner: psycopg.Connection, settings: Settings
) -> None:
    with pytest.raises(IdentityError, match="12"):
        create_user(settings.owner_url, EMAIL, "short")
    create_user(settings.owner_url, EMAIL, PASSWORD)
    with pytest.raises(IdentityError, match="already"):
        create_user(settings.owner_url, EMAIL.upper(), PASSWORD)


def test_two_browsers_can_be_signed_in_at_once(client: TestClient, settings: Settings) -> None:
    first = signed_in(client, settings, "one@example.com")
    second = signed_in(client, settings, "two@example.com")

    assert first.get("/items").status_code == second.get("/items").status_code == 200
