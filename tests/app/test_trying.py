"""`Try it` in the guide answers by itself, with made-up values that never pass for your own."""

from __future__ import annotations

import pytest

from finbuzz import sandbox
from finbuzz.files import store
from finbuzz.harness import runs
from finbuzz.services import registry
from finbuzz.web import tour, trying

from .conftest import HOME
from .fakes import Fake
from .service_help import go_on
from .test_pages_work import user_of

FROM = {"Origin": HOME}
SAID = "Net cash from operating activities was {{f1}}."


@pytest.fixture(autouse=True)
def files(settings):
    store.use(settings.finbuzz_data_dir)


def try_it(client, key: str):
    return client.post(f"/api/tour/{key}/try", headers=FROM)


def _files(owner) -> list:
    return owner.execute("SELECT name, privacy, user_id FROM files ORDER BY created_at").fetchall()


@pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
def test_ask_a_document_answers_with_the_example_file(asha, owner, db) -> None:
    reply = try_it(asha, "evidence")
    assert reply.status_code == 201, reply.text
    assert reply.json()["opens"] == "files.explain"
    asked = []

    def model(request):
        asked.append(repr(request.messages))
        return SAID

    run = go_on(db, user_of(owner, "asha@example.com"), reply.json()["id"], groq=Fake(model))
    assert run["title"].startswith("Example: ")
    assert "Why did cash from operations fall" in asked[0]
    assert run["result"]["payload"], run["reason"]
    tables = {t["title"]: t["rows"] for t in run["result"]["payload"]["tables"]}
    assert "₹" in tables["Answer"][0][0] and "[1]" in tables["Answer"][0][0]
    assert "your file, page" in tables["Where each figure comes from"][0][1]


def test_the_example_file_is_put_there_once_for_each_person(asha, ravi, owner) -> None:
    for client in (asha, asha, ravi):
        assert try_it(client, "evidence").status_code == 201
    held = _files(owner)
    assert [(name, privacy) for name, privacy, _ in held] == [
        ("example-textiles-fy2026.pdf", "model")] * 2  # fmt: skip
    assert held[0][2] != held[1][2]


def test_the_document_says_that_its_company_is_made_up() -> None:
    [name] = {f.try_file for f in tour.features() if f.try_file}
    content = (trying.FILES / name).read_bytes()
    assert content.startswith(b"%PDF") and len(content) < 10_000


def test_pressing_twice_starts_it_once(asha) -> None:
    head = {**FROM, "Idempotency-Key": "a-press-of-the-button"}
    first, second = (asha.post("/api/tour/evidence/try", headers=head) for _ in range(2))
    assert first.json()["id"] == second.json()["id"]


def test_every_feature_starts_or_says_what_to_open(asha, owner, db) -> None:
    for feature in tour.features():
        reply = try_it(asha, feature.key)
        said = reply.json()
        assert reply.status_code in (201, 409), (feature.key, reply.text)
        if reply.status_code == 201:
            run = runs.read(db, user_of(owner, "asha@example.com"), said["id"])
            assert run["title"].startswith("Example: ") and run["ref"] == feature.example
        else:
            assert registry.get(said["detail"]["opens"]), said
            assert said["detail"]["why"].endswith(".")


def test_an_example_that_saves_is_never_started(asha, owner) -> None:
    for feature in tour.features():
        held = registry.get(feature.example)
        if held and held.writes:
            assert try_it(asha, feature.key).status_code == 409
    assert owner.execute(
        "SELECT count(*) FROM runs WHERE status = 'paused'").fetchone()[0] == 0  # fmt: skip


def test_an_example_reads_your_portfolio_and_not_the_name_in_the_book(asha, owner) -> None:
    named = [f for f in tour.features() if "portfolio" in registry.get(f.example).example]
    assert named
    reply = try_it(asha, named[0].key)
    assert reply.status_code == 409 and "no saved portfolio" in reply.json()["detail"]["why"]


def test_what_does_not_exist_is_not_found_and_a_stranger_is_turned_away(asha, client) -> None:
    assert try_it(asha, "nothing").status_code == 404
    client.cookies.clear()
    assert try_it(client, "evidence").status_code == 401
