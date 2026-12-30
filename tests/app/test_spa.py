"""The new app under /app is served as files, with the same doors and rules as the old pages."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from finbuzz.core.contracts import Result, Rights, SourceRef
from finbuzz.files.store import File
from finbuzz.services import kit
from finbuzz.services.registry import all_capabilities
from finbuzz.services.words import show
from finbuzz.web import forms, spa
from finbuzz.web.app import create_app
from finbuzz.web.said import values

from .conftest import HOME, PASSWORD

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
API = FRONTEND / "src" / "api"
ORIGIN = {"Origin": HOME}


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Finbuzz</title>")
    (tmp_path / "assets" / "main-abc123.js").write_text("export {}")
    (tmp_path / "secret.txt").write_text("not for the web")
    monkeypatch.setattr(spa, "BUILT", tmp_path)
    return tmp_path


def test_every_address_below_app_gives_the_same_page(asha, built) -> None:
    for place in (
        "/app",
        "/app/",
        "/app/services",
        "/app/c/risk.position_size",
        "/app/w/share/INFY",
    ):
        reply = asha.get(place)
        assert reply.status_code == 200, place
        assert "<title>Finbuzz</title>" in reply.text
        assert reply.headers["cache-control"] == "no-store"
        assert "default-src 'self'" in reply.headers["content-security-policy"]


def test_without_a_sign_in_the_app_leads_to_the_sign_in_page(client, built) -> None:
    for place in ("/app", "/app/c/risk.position_size"):
        reply = client.get(place)
        assert (reply.status_code, reply.headers["location"]) == (303, "/sign-in")
    assert client.get("/api/shell").status_code == 401


def test_an_asset_is_kept_for_a_year_and_nothing_else_is_given_out(client, asha, built) -> None:
    reply = client.get("/app/assets/main-abc123.js")
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("text/javascript")
    assert "max-age=31536000" in reply.headers["cache-control"]
    for name in ("gone-1.js", "..%2Fsecret.txt", "%2e%2e%2findex.html", "..", "a/b.js"):
        reply = client.get(f"/app/assets/{name}")
        assert "not for the web" not in reply.text and "<title>" not in reply.text.lower()[:200]
        assert reply.status_code in (303, 404)
        assert reply.headers["cache-control"] == "no-store"
    assert asha.get("/app/assets/a/b.js").status_code == 404


def test_before_it_is_built_the_app_says_what_to_do(asha, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(spa, "BUILT", tmp_path)
    reply = asha.get("/app")
    assert reply.status_code == 503 and "npm run build" in reply.text


def test_the_source_page_has_no_code_or_look_inside_it() -> None:
    page = (FRONTEND / "index.html").read_text()
    assert not re.search(r"<style|style=|<script(?![^>]*\bsrc=)|https?://|\bon\w+=", page)


def test_the_frame_knows_what_waits_and_whether_orders_are_stopped(asha, ravi) -> None:
    first = asha.get("/api/shell").json()
    assert first == {
        "email": "asha@example.com", "founder": True, "waiting": 0, "stop": "never set",
        "made_up": False,
    }  # fmt: skip
    asha.post("/stop", data={"reason": "test"}, headers=ORIGIN)
    assert asha.get("/api/shell").json()["stop"] == "stopped"
    assert ravi.get("/api/shell").json()["stop"] == "never set"


# The form


def test_a_form_reads_what_a_person_types_as_the_old_page_does(asha) -> None:
    shown = asha.get("/api/forms/risk.position_size").json()
    assert shown["off"] == "" and shown["has_example"]
    typed = {"entry": "1,500", "stop": "1,425", "account": "5,00,000", "risk_percent": "1"}
    reply = asha.post("/api/forms/risk.position_size", json={"sent": typed}, headers=ORIGIN)
    assert reply.status_code == 201, reply.text
    given = asha.get(f"/api/runs/{reply.json()['id']}").json()["input"]["given"]
    assert float(given["account"]) == 500000 and float(given["entry"]) == 1500


def test_a_fault_names_its_box(asha) -> None:
    typed = {"entry": "abc", "stop": "1425"}
    reply = asha.post("/api/forms/risk.position_size", json={"sent": typed}, headers=ORIGIN)
    assert reply.status_code == 422
    held = reply.json()["detail"]
    assert {"field": "entry", "where": "entry", "problem": "is not a number"} in held["problems"]
    assert held["doubt"] is False


def test_an_example_is_not_saved_as_the_persons_own(asha) -> None:
    [held] = [c for c in all_capabilities().values() if c.id == "journal.new_idea"]
    boxes = asha.get(f"/api/forms/{held.id}?example=true").json()["fields"]
    sent = {f["path"]: forms.sent_as(f) for f in forms.leaves(boxes)}
    where = f"/api/forms/{held.id}"
    reply = asha.post(where, json={"sent": sent, "example": True}, headers=ORIGIN)
    assert reply.status_code == 422 and reply.json()["detail"]["doubt"] is True
    # A box that is called like one of the page's own ticks changes nothing.
    sly = {**sent, "_mine": "on"}
    assert asha.post(where, json={"sent": sly, "example": True}, headers=ORIGIN).status_code == 422
    sure = {"sent": sent, "example": True, "mine": True}
    reply = asha.post(where, json=sure, headers=ORIGIN)
    assert reply.status_code == 201, reply.text


def test_a_form_needs_our_own_page_and_a_known_service(asha, client) -> None:
    assert asha.post("/api/forms/risk.position_size", json={"sent": {}}).status_code == 403
    assert asha.get("/api/forms/no.such").status_code == 404
    assert client.get("/api/forms/risk.position_size").status_code == 401


# The types of the new app say what the server says


def _type(name: str) -> str:
    text = (API / "types.ts").read_text()
    found = re.search(rf"export interface {name}(?: extends \w+)? \{{(.*?)\n\}}", text, re.DOTALL)
    assert found, f"types.ts has no {name}"
    return found[1]


def _has(name: str, fields) -> None:
    lacks = [f for f in fields if not re.search(rf"^  {f}\??:", _type(name), re.MULTILINE)]
    assert not lacks, f"{name} in types.ts lacks {lacks}"


@pytest.mark.parametrize("model", [kit.Fact, kit.Table, kit.Chart, kit.Answer, SourceRef, Rights])
def test_the_types_hold_every_field_of_an_answer(model) -> None:
    _has(model.__name__, model.model_fields)


def test_the_types_hold_every_field_of_a_result_a_file_and_a_run(asha) -> None:
    _has("Result", Result.model_fields)
    _has("File", File.__dataclass_fields__)
    given = {"given": all_capabilities()["sums.sip"].example}
    made = asha.post("/api/capabilities/sums.sip/runs", headers=ORIGIN, json=given).json()["id"]
    _has("Run", asha.get(f"/api/runs/{made}").json().keys())
    _has("RunLine", asha.get("/api/runs").json()["runs"][0])
    _has("Shell", asha.get("/api/shell").json())


def test_the_types_hold_every_field_of_a_capability_and_its_boxes(asha) -> None:
    every = all_capabilities().values()
    _has("Capability", {k for c in every for k in forms.describe(c)})
    _has(
        "Form",
        asha.get("/api/forms/files.read").json().keys() - forms.describe(next(iter(every))).keys(),
    )
    boxes = [f for c in every for f in _all(forms.fields(c))]
    _has("Field", {k for f in boxes for k in f})
    known = set(
        re.findall(
            r'"(\w+)"',
            re.search(r"type Widget =(.*?);", (API / "types.ts").read_text(), re.DOTALL)[1],
        )
    )
    assert {f["widget"] for f in boxes} <= known


def _all(fields: list[dict]):
    for f in fields:
        yield f
        yield from _all(f.get("fields", []))
        yield from _all(f.get("columns", []))
        for card in f.get("cards", []):
            yield from _all(card)


def test_the_client_has_every_route(settings) -> None:
    text = re.sub(r"\$\{[^}]*\}", "{}", (API / "client.ts").read_text())
    # An included router keeps its routes to itself.
    routes = [
        r for held in create_app(settings).routes
        for r in getattr(getattr(held, "original_router", None), "routes", [held])
        if isinstance(r, APIRoute) and r.path.startswith("/api/")
    ]  # fmt: skip
    assert len(routes) > 25
    lacks = [
        r.path for r in routes
        if not re.search(re.escape(re.sub(r"\{[^}]*\}", "{}", r.path)) + "[`\"?{]", text)
    ]  # fmt: skip
    assert not lacks


def test_a_figure_reads_the_same_on_both_sides() -> None:
    """The same list is checked against the app's own function by figures.test.ts."""
    for value, unit, said in json.loads((API.parent / "lib" / "figures.cases.json").read_text())[
        "cases"
    ]:
        assert show(value, unit) == said, (value, unit)


def test_the_values_before_a_yes_read_the_same_on_both_sides() -> None:
    """The same list is checked against the app's own function by said.test.ts."""
    cases = json.loads((API.parent / "run" / "said.cases.json").read_text())
    assert cases
    for case in cases:
        assert values(case["given"]) == case["said"], case["given"]


def test_signing_in_and_the_plain_address_open_the_app(client, asha, tmp_path, monkeypatch) -> None:
    (tmp_path / "index.html").write_text("<!doctype html>")
    monkeypatch.setattr(spa, "BUILT", tmp_path)
    reply = asha.get("/")
    assert (reply.status_code, reply.headers["location"]) == (303, "/app/")
    assert client.get("/").headers["location"] == "/sign-in"


def test_without_the_built_app_the_plain_address_shows_the_list(
    asha, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(spa, "BUILT", tmp_path)
    assert asha.get("/").headers["location"] == "/items"


def test_the_sign_in_page_loads_the_code_and_looks_of_the_app_and_works_without(
    client, built
) -> None:
    plain = client.get("/sign-in").text
    assert 'name="password"' in plain and "<script" not in plain
    (built / "manifest.json").write_text(json.dumps({
        "src/way-in/way-in.ts": {"file": "assets/way-1.js", "imports": ["_shared-2.js"],
                                 "css": ["assets/way-1.css"], "dynamicImports": ["src/main.tsx"]},
        "_shared-2.js": {"file": "assets/shared-2.js", "css": ["assets/tokens-2.css"]},
        "src/main.tsx": {"file": "assets/main-3.js", "css": ["assets/main-3.css"]},
    }))  # fmt: skip
    page = client.get("/sign-in").text
    assert '<script type="module" src="/app/assets/way-1.js"></script>' in page
    assert re.findall(r'stylesheet" href="([^"]+)', page) == [
        "/app/assets/tokens-2.css", "/app/assets/way-1.css",
    ]  # fmt: skip
    assert not re.search(r"<style|style=|<script(?![^>]*\bsrc=)|https?://|\bon\w+=", page)


def test_a_refused_sign_in_says_why_on_the_same_page(client, built) -> None:
    form = {"email": "nobody@example.com", "password": "wrong wrong wrong"}
    reply = client.post("/sign-in", data=form, headers=ORIGIN)
    assert reply.status_code == 401
    assert re.search(r'class="way-said[^"]*"[^>]*>That email and password do not match', reply.text)


def test_every_reply_says_whose_it_is(asha, ravi, client) -> None:
    mine, theirs = (who.get("/api/shell").headers["X-Finbuzz-Person"] for who in (asha, ravi))
    assert mine != theirs and asha.get("/api/runs").headers["X-Finbuzz-Person"] == mine
    assert "X-Finbuzz-Person" not in client.get("/sign-in").headers


def test_the_browser_itself_knows_who_is_signed_in(asha, ravi) -> None:
    """Out of Finbuzz's reach a page of the first person can still ask the browser."""
    asha.get("/api/shell"), ravi.get("/api/shell")
    for who in (asha, ravi):
        said = who.get("/api/shell").headers["X-Finbuzz-Person"]
        assert who.cookies["finbuzz_who"] == said
    asha.post("/sign-out", headers=ORIGIN, follow_redirects=False)
    assert "finbuzz_who" not in asha.cookies


def test_the_browser_knows_it_with_the_answer_of_the_sign_in(asha, ravi) -> None:
    """The network may go before the next page comes, with the page of the first still open."""
    first, second = (who.get("/api/shell").headers["X-Finbuzz-Person"] for who in (asha, ravi))

    def sign_in(password: str):
        given = {"email": "ravi@example.com", "password": password}
        return asha.post("/sign-in", data=given, headers=ORIGIN, follow_redirects=False)

    assert sign_in("not the password").status_code == 401
    assert asha.cookies["finbuzz_who"] == first
    reply = sign_in(PASSWORD)
    assert reply.status_code == 303 and asha.cookies["finbuzz_who"] == second
    assert "finbuzz_session" in str(reply.headers.get_list("set-cookie"))


def test_an_old_page_looks_who_is_signed_in(asha, client) -> None:
    assert '<script src="/static/who.js"' in asha.get("/account").text
    assert client.get("/static/who.js").status_code == 200
    assert "who.js" not in client.get("/sign-in").text
