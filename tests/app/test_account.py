"""A new password, and the end of every other sign-in."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from finbuzz.core import identity
from finbuzz.core.db import Database

from .conftest import HOME, PASSWORD
from .test_sign_in import EMAIL, ORIGIN, attempt

COOKIE = "finbuzz_session"
NEW = "another long password"


def change(browser, now: str = PASSWORD, new: str = NEW, again: str | None = None):
    sent = {"now": now, "new": new, "again": new if again is None else again}
    return browser.post("/account/password", data=sent, headers=ORIGIN)


@pytest.fixture
def phone(asha, client) -> TestClient:
    """A second browser of the same person."""
    browser = TestClient(client.app, base_url=HOME, follow_redirects=False)
    assert attempt(browser, PASSWORD).status_code == 303
    return browser


def test_a_new_password_ends_every_other_sign_in(asha, phone, client) -> None:
    page = asha.get("/account").text
    assert "Here and in 1 other browser" in page and EMAIL in page
    copied = asha.cookies[COOKIE]
    reply = change(asha)
    assert reply.status_code == 303
    assert "every other sign-in is ended" in asha.get(reply.headers["location"]).text
    assert phone.get("/items").status_code == 303, "signed out"
    assert "Only here" in asha.get("/account").text
    # A stolen copy of the cookie of this very browser is dead too.
    thief = TestClient(client.app, base_url=HOME, follow_redirects=False)
    thief.cookies.set(COOKIE, copied)
    assert thief.get("/items").status_code == 303
    assert attempt(phone, PASSWORD).status_code == 401
    assert attempt(phone, NEW).status_code == 303
    said = [e["action"] for e in asha.get("/api/activity").json()["events"]]
    assert "password.change" in said


@pytest.mark.parametrize(
    ("sent", "why"),
    [({"now": "not it at all"}, "not your password"), ({"new": "short"}, "at least 12"),
     ({"again": "something else here"}, "differ"), ({"new": "x" * 1001}, "")],
)  # fmt: skip
def test_nothing_changes_when_something_is_wrong(asha, phone, sent, why) -> None:
    reply = change(asha, **sent)
    assert reply.status_code == 422 and why in reply.text
    assert phone.get("/items").status_code == asha.get("/items").status_code == 200
    assert attempt(phone, PASSWORD).status_code == 303


def test_guessing_the_password_of_an_open_browser_is_locked_too(asha) -> None:
    for _ in range(identity.MAX_FAILURES):
        assert change(asha, now="wrong wrong wrong").status_code == 422
    assert change(asha).status_code == 429


def test_only_the_others_are_ended(asha, phone, ravi) -> None:
    reply = asha.post("/account/others", headers=ORIGIN)
    assert reply.status_code == 303 and asha.get("/items").status_code == 200
    assert phone.get("/items").status_code == 303 and ravi.get("/items").status_code == 200
    assert attempt(phone, PASSWORD).status_code == 303


def test_another_site_cannot_send_it(asha, phone) -> None:
    for path in ("/account/others", "/account/password"):
        assert asha.post(path, headers={"Origin": "https://evil.example"}).status_code == 403
    assert phone.get("/items").status_code == 200


def test_a_forgotten_password_is_set_from_the_command_line(asha, client, settings) -> None:
    for _ in range(identity.MAX_FAILURES):
        attempt(client, "nope")
    identity.reset_password(settings.owner_url, EMAIL.upper(), NEW)
    assert asha.get("/items").status_code == 303 and attempt(client, NEW).status_code == 303
    with pytest.raises(identity.IdentityError, match="no account"):
        identity.reset_password(settings.owner_url, "nobody@example.com", NEW)


def test_no_program_and_no_ended_session_can_set_a_password(db, founder, settings) -> None:
    """`db` is the worker. It could otherwise take over the account."""
    token = b"x" * 32
    with pytest.raises(psycopg.Error), db.space(founder.tenant_id) as conn:
        conn.execute("SELECT auth.start_again(%s, 'x')", (token,))
    web = Database(settings.app_url)
    web.open()
    try:
        with pytest.raises(identity.IdentityError, match="has ended"):
            identity.end_others(web, founder, "no such token")
    finally:
        web.close()


def test_a_sign_in_that_a_new_password_overtakes_opens_nothing(
    asha, client, settings, monkeypatch
) -> None:
    """Checking takes a moment. The password is changed in it, to shut that person out."""
    real = identity._check

    def slow(db, email, password):
        found = real(db, email, password)
        identity.reset_password(settings.owner_url, EMAIL, NEW)
        return found

    monkeypatch.setattr(identity, "_check", slow)
    assert attempt(client, PASSWORD).status_code == 401
    monkeypatch.setattr(identity, "_check", real)
    assert attempt(client, NEW).status_code == 303


# The earlier texts of a note


def note(browser, text: str):
    return browser.post("/items/N-01", data={"note": text}, headers=ORIGIN)


def test_an_older_tab_does_not_lose_your_note(asha, ravi, owner) -> None:
    for text in ("first thought", "second thought", "second thought", "from an old tab"):
        note(asha, text)
    page = asha.get("/items/N-01").text
    assert "Earlier texts of this note (2)" in page
    assert page.index("from an old tab") < page.index("second thought") < page.index("first tho")
    note(asha, "")
    assert "from an old tab" in asha.get("/items/N-01").text, "also when it was emptied"
    assert "thought" not in ravi.get("/items/N-01").text
    assert "Earlier" not in asha.get("/items/N-02").text

    ravi.post("/items/N-01/before/delete", headers=ORIGIN)
    assert owner.execute("SELECT count(*) FROM item_notes_before").fetchone() == (3,)
    asha.post("/items/N-01/before/delete", headers=ORIGIN)
    assert "Earlier" not in asha.get("/items/N-01").text
    assert owner.execute("SELECT count(*) FROM item_notes_before").fetchone() == (0,)
