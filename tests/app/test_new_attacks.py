# ruff: noqa: F811
"""Attacks on what came after the safety repairs: the daily files, strategies from words, the yes
to a practice ticket and the forms of the new services. Nothing here reaches the outside."""

from __future__ import annotations

from threading import Barrier, Thread

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from finbuzz.core.db import Database
from finbuzz.data import collect
from finbuzz.data.fetcher import Fetcher
from finbuzz.harness import approvals
from finbuzz.models import prompts
from finbuzz.services.registry import all_capabilities
from finbuzz.services.strategy import words
from finbuzz.web import forms

from .conftest import signed_in
from .data_help import market, outside, web  # noqa: F401
from .fakes import Fake
from .gym_help import call, play, use
from .practice_help import DAYS
from .service_help import run_capability
from .test_collect import DAY, NSE, exchange, plugged_in  # noqa: F401
from .test_data_files import folder  # noqa: F401
from .test_gym_closed import PRICE, barred, leaks
from .test_gym_keeps import sent
from .test_practice_ticket import desk  # noqa: F401
from .test_strategy_words import FIRST, asked, reply, told
from .test_twice import ORIGIN

# The daily files


@pytest.fixture
def one(settings, market, web, folder):
    """Puts a question to the fetch program as a run would and lets it answer."""
    with psycopg.connect(settings.fetcher_url, autocommit=True, row_factory=dict_row) as conn:
        fetcher = Fetcher(settings.fetcher_url, settings, outside(settings, web))
        fetcher.begin(conn)

        def ask(db, key: str, dataset: str = "file", source: str = "nse_files") -> dict:
            with db.shared() as worker:
                worker.execute("SELECT market.ask(%s, %s, '', %s, %s)", (source, dataset, key, DAY))
            while fetcher.one(conn):
                pass
            return market.execute(
                "SELECT status, reason_code FROM market.requests WHERE key = %s "
                "ORDER BY id DESC LIMIT 1", (key,),
            ).fetchone()  # fmt: skip

        yield ask


@pytest.mark.parametrize("key", [
    "../../../etc/passwd", "cash/../../x", "https://example.com/x.csv", "CASH", "cash ", "",
    "{0.__class__}",
])  # fmt: skip
def test_no_other_file_can_be_asked_for(db, one, web, folder, key) -> None:
    before = sorted(folder.rglob("*"))
    assert one(db, key) == ("failed", "no_source")
    assert web.asked == [] and sorted(folder.rglob("*")) == before


def test_no_other_kind_of_question_reaches_the_exchange(db, one, web) -> None:
    assert one(db, "cash", dataset="anything")[0] == "failed"
    assert one(db, "cash", source="nowhere")[0] == "failed"
    assert web.asked == []


def test_a_run_cannot_put_a_finished_question_in_the_queue(db) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.shared() as worker:
        worker.execute("INSERT INTO market.requests (source, dataset, key, status) "
                       "VALUES ('nse_files', 'file', 'cash', 'done')")  # fmt: skip


@pytest.mark.parametrize("answer", [
    httpx.Response(302, headers={"location": "https://example.com/other.zip"}),
    httpx.Response(403, content=b"Access denied"),
    lambda _: httpx.Response(200, content=b"x" * (41 * 2**20)),
    b"<html>Access denied</html>",
])  # fmt: skip
def test_a_wrong_reply_leaves_no_file(db, one, web, folder, answer) -> None:
    web.on(f"{NSE}content/cm/BhavCopy_NSE_CM", answer)
    assert one(db, "cash")[0] == "failed"
    assert len(web.asked) == 1 and web.asked[0].startswith(NSE), "it is not followed or repeated"
    assert not [p for p in (folder / "auto").glob("*") if p.is_file()]


def test_asking_again_fetches_nothing_twice(db, one, exchange) -> None:
    assert one(db, collect.TODAY)[0] == "done"
    first = list(exchange.asked)
    assert len(first) == len(set(first)) == len(collect.FILES)
    assert one(db, collect.TODAY)[0] == "done"
    assert exchange.asked == first


# A strategy from words


def test_only_the_words_typed_for_it_go_to_the_model(db, founder) -> None:
    secret = "Sell the flat in Nashik for 91,00,000"
    note = {"text": secret, "title": "Mine"}
    assert run_capability(db, founder, "memory.save", note)["status"] == "done"
    idea = {"symbol": "TCS", "statement": "A secret thought of 4321"}
    run_capability(db, founder, "journal.new_idea", idea)
    run, groq = asked(db, founder, reply())
    assert told(run)
    [(_, request)] = groq.seen
    assert request.messages == [{"role": "user", "content": words.asked(FIRST["words"], "IN")}]
    assert request.system.strip() == prompts.SEEDS[words.PROMPT].strip()


def test_a_closed_figure_is_not_put_into_the_words(db, founder) -> None:
    wish = "Buy INFY above {{r1.0}} rupees, sell after 20 days, at most 1 share, 1% risk"
    groq = Fake(call(PRICE), call(use("strategy.from_words", words=wish)), "Done.", "Done.")
    run = play(db, founder, "Make rules from the INFY close", groq, data=barred())
    assert run["status"] == "done", run["reason"]
    assert not leaks(sent(groq))
    assert not [r for _, r in groq.seen if r.answer is words.Draft], "no model was asked"


# The yes to a practice ticket


def test_one_yes_places_one_order_also_when_two_programs_settle_at_once(desk) -> None:
    ticket = desk.ask(desk.write())
    desk.answer(ticket)
    start, wrong, states = Barrier(2), [], []

    def settle() -> None:
        try:
            start.wait()
            states.append(desk.settle(ticket)["state"])
        except Exception as error:
            wrong.append(error)

    both = [Thread(target=settle) for _ in range(2)]
    for one in both:
        one.start()
    for one in both:
        one.join(20)
    assert not wrong and states == ["placed", "placed"]
    assert len(desk.orders()) == 1


def test_a_yes_counts_once_and_for_its_own_ticket(desk) -> None:
    first, second = desk.write(), desk.write()
    asked_first = desk.ask(first)
    desk.answer(asked_first)
    web = Database(desk.settings.app_url)
    web.open()
    try:
        assert not approvals.decide(web, desk.founder, asked_first["approval_id"], True)
        assert not approvals.decide(web, desk.founder, asked_first["approval_id"], False)
    finally:
        web.close()
    assert desk.settle(second)["state"] == "waiting", "nobody was asked about the second"
    assert desk.settle(desk.ask(second, 3), 4)["state"] == "asked" and desk.orders() == []
    assert desk.settle(first, 4)["state"] == "placed"
    [made] = desk.orders()
    assert made["first_day"] == DAYS[4]


# The forms of all services


NEW = ("charts", "data.collect", "macro", "market", "news", "practice", "research", "screens",
       "strategy")  # fmt: skip


def _new() -> list[str]:
    return sorted(c for c in all_capabilities() if c.startswith(NEW))


@pytest.mark.parametrize("name", _new())
def test_the_form_of_a_new_service_starts_once_and_only_from_our_page(
    asha, client, settings, owner, name
) -> None:
    where = f"/api/forms/{name}"
    shown = asha.get(f"{where}?example=true").json()
    sample = {f["path"]: forms.sent_as(f) for f in forms.leaves(shown["fields"])}
    if "file" in sample and "text" not in sample:
        made = {"file": ("made-up.txt", b"Made-up text of a filing")}
        sample["file"] = asha.post("/api/files", files=made, headers=ORIGIN).json()["id"]
    body = {"sent": sample, "example": True, "mine": True}
    if shown["off"]:
        reply = asha.post(where, json=body, headers=ORIGIN | {"Idempotency-Key": "k"})
        assert reply.status_code == 403
        return
    assert asha.post(where, json=body).status_code == 403, "another page may not start it"
    head = ORIGIN | {"Idempotency-Key": "k"}
    first, second = (asha.post(where, json=body, headers=head) for _ in range(2))
    assert first.status_code == 201, first.text
    assert (second.status_code, second.json()["id"]) == (200, first.json()["id"])
    other = signed_in(client, settings, "ravi@example.com")
    assert other.get(f"/api/runs/{first.json()['id']}").status_code == 404
    assert owner.execute("SELECT count(*) FROM runs").fetchone() == (1,)
