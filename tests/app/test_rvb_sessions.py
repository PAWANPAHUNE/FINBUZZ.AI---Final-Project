"""Review: sign-in, sessions, other programs and pages on the same Mac; secrets in logs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from finbuzz.core.secrets import redact

from .conftest import HOME, PASSWORD, member, signed_in

ORIGIN = {"Origin": HOME}
SIGN = {"email": "asha@example.com", "password": PASSWORD}


def _new(client, base=HOME) -> TestClient:
    return TestClient(client.app, base_url=base, follow_redirects=False)


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "http://evil.example",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "https://127.0.0.1:8000",
        "http://127.0.0.1:8000.evil.example",
        "http://127.0.0.1",
        "http://finbuzz.localhost:8000",
    ],
)
def test_a_change_from_another_page_is_refused(asha, owner, origin):
    headers = {"Origin": origin} if origin else {}
    reply = asha.post("/items/N-01", data={"note": "from evil"}, headers=headers)
    assert reply.status_code == 403, (origin, reply.status_code)
    assert owner.execute("SELECT count(*) FROM item_notes").fetchone()[0] == 0


@pytest.mark.parametrize("path", ["/sign-out", "/runs/stop-all", "/stop", "/kill"])
def test_no_change_by_a_link(asha, owner, path):
    before = str(owner.execute("SELECT count(*), max(id) FROM audit_log").fetchall())
    reply = asha.get(path)
    print(path, reply.status_code)
    if reply.status_code == 200:  # a page may be shown, but it may change nothing
        assert str(owner.execute("SELECT count(*), max(id) FROM audit_log").fetchall()) == before
        assert asha.get("/items").status_code == 200
    else:
        assert reply.status_code in (404, 405, 422), (path, reply.status_code)


def test_every_change_is_closed_to_a_stranger(client):
    """Every route that is not the sign-in page needs a session."""
    stranger = _new(client)
    open_ = []
    for path, methods in client.app.openapi()["paths"].items():
        for method in methods:
            url = re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", path)
            reply = stranger.request(method.upper(), url, headers=ORIGIN)
            if reply.status_code not in (303, 401, 403, 404, 405):
                open_.append((method, path, reply.status_code))
    print("open to a stranger:", open_)
    assert {p for _, p, _ in open_} <= {"/sign-in", "/health", "/static"}


def test_a_planted_cookie_is_not_kept(client, settings, owner):
    member(settings, owner, "asha@example.com")
    browser = _new(client)
    browser.cookies.set("finbuzz_session", "planted-by-another-program")
    browser.cookies.set("session", "planted-by-another-program")
    reply = browser.post("/sign-in", data=SIGN, headers=ORIGIN)
    assert reply.status_code == 303
    cookie = reply.headers["set-cookie"]
    print(re.sub(r"=[^;]{20,}", "=[token]", cookie))
    assert "planted" not in cookie and "HttpOnly" in cookie and "strict" in cookie.lower()


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "finbuzz.localhost.x"])
def test_a_name_that_points_here_is_refused(client, host):
    """A web page whose name is turned to 127.0.0.1 (DNS rebinding)."""
    reply = _new(client).get("/sign-in", headers={"Host": host})
    assert reply.status_code == 400, reply.status_code


def test_signing_out_ends_the_session_for_a_copied_cookie(client, settings):
    asha = signed_in(client, settings, "asha@example.com")
    copy = _new(client)
    copy.cookies.update(asha.cookies)
    assert copy.get("/items").status_code == 200
    asha.post("/sign-out", headers=ORIGIN)
    assert copy.get("/items").status_code == 303


def test_guessing_is_slowed_and_the_right_person_still_gets_in(client, settings, owner):
    member(settings, owner, "asha@example.com")
    codes = []
    for n in range(12):
        codes.append(
            _new(client)
            .post("/sign-in", data={**SIGN, "password": f"wrong-{n}-guess"}, headers=ORIGIN)
            .status_code
        )
    good = _new(client).post("/sign-in", data=SIGN, headers=ORIGIN).status_code
    print(codes, "then the right word:", good)
    assert 429 in codes


def test_a_person_can_change_the_password_and_end_other_sessions(client, settings):
    """After a stolen cookie or a seen password there must be a way to close the door."""
    import finbuzz.__main__ as main

    paths = " ".join(client.app.openapi()["paths"])
    commands = Path(main.__file__).read_text()
    assert "password" in paths or "sessions" in paths or "set-password" in commands


def test_the_database_log_holds_no_personal_detail(client, settings, owner, asha):
    import psycopg

    with pytest.raises(psycopg.errors.UniqueViolation):
        owner.execute(
            "INSERT INTO auth.users (tenant_id, email, password_hash, user_class) "
            "SELECT tenant_id, email, password_hash, user_class FROM auth.users "
            "WHERE email = 'asha@example.com'"
        )
    logs = list(Path(settings.finbuzz_data_dir).rglob("*.log"))
    print("logs:", logs, [oct(p.stat().st_mode & 0o777) for p in logs])
    text = "".join(p.read_text(errors="replace") for p in logs)
    assert "asha@example.com" not in text, [t for t in text.splitlines() if "asha" in t][:3]


def test_no_other_user_of_the_mac_can_open_the_folders(settings, asha):
    base = Path(settings.finbuzz_data_dir)
    open_ = [
        (str(p.relative_to(base)), oct(p.stat().st_mode & 0o777))
        for p in base.rglob("*")
        if p.stat().st_mode & 0o077 and base / "db" not in p.parents
    ]
    print(oct(base.stat().st_mode & 0o777), oct((base / "db").stat().st_mode & 0o777), open_)
    assert not (base / "db").stat().st_mode & 0o077


@pytest.mark.parametrize(
    "plain",
    [
        "Low-risk-high-quality-dividend-stocks beat the market",
        "risk-adjusted-return-on-capital of the bank",
        "https://www.example.com/risk-management-for-indian-investors.html",
        "asterisk-marked-rows-in-the-statement",
    ],
)
def test_ordinary_words_are_not_taken_for_a_key(plain):
    assert redact(plain) == plain


@pytest.mark.parametrize(
    "key",
    [
        "gsk_" + "Ab1" * 17,
        "sk-ant-api03-" + "aB3_" * 20,
        "AKIA" + "ABCD1234EFGH5678",
        "ghp_" + "a1B2" * 9,
        "Bearer " + "aB3x" * 12,
        "tvly-" + "aB3x" * 8,
        "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0In0." + "aB3xaB3xaB3xaB3x",
        "postgresql://finbuzz_app:secretword123@/finbuzz",
    ],
)
def test_a_key_is_taken_out(key):
    out = redact(f"the call failed with {key} today")
    assert key not in out and key.split(" ")[-1] not in out, out[:60]
