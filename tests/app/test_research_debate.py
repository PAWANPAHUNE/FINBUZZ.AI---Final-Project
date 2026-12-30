"""The debate: struck claims, a judge that must hold its view in both orders, and no flattery."""

# ruff: noqa: F811
from __future__ import annotations

import json

import pytest

from finbuzz import sandbox
from finbuzz.models.contracts import Reply

from .fakes import Fake
from .memory_help import home  # noqa: F401
from .research_help import FILL, do, put, rows, saved, says, world  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
GOOD = "New orders grew by 22% and the second plant started on time"
BAD = "Our largest customer accounted for 38% of revenue in FY2025"
PAGES = [
    [("head", "Outlook"), f"{GOOD}. Demand was strong in all regions.", FILL],
    [("head", "Risk factors"), f"{BAD}. The price of steel is the other large risk.", FILL],
]  # fmt: skip


def scripted(judge, *, against: bool = True, extra: tuple = ()):
    """Answers as both sides and the judge, each told apart by what it was given."""

    def answer(request):
        given = json.loads(request.messages[0]["content"].split("\n\nYour last answer")[0])
        if "first" in given:
            data = judge(given)
            return Reply(text=json.dumps(data), data=data)
        quote = GOOD if given["side"] == "for" else BAD
        if given["side"] == "against" and not against:
            return says(missing="nothing")
        ref = next(p["ref"] for p in given["passages"] if quote in p["text"])
        what = "Orders and plants grew." if quote == GOOD else "It leans on one buyer."
        return says((what, ref, quote), *((s, ref, q) for s, q in extra))

    return Fake(answer)


def verdict(stronger: str, *strongest: str) -> dict:
    return {"stronger": stronger, "strongest": list(strongest), "weak": []}


def by_words(text: str):
    """A judge that holds its view: the list with these words wins, wherever it stands."""

    def judge(given: dict) -> dict:
        first = any(text in s["quote"] for s in given["first"])
        return verdict("first", "x1") if first else verdict("second", "y1")

    return judge


def run_it(do, put, claude) -> dict:
    saved(do, put(PAGES, "model"))
    return do("research.debate", {"symbol": "ALPHA"}, claude=claude)


def test_a_view_that_holds_in_both_orders_is_the_verdict(do, put):
    claude = scripted(by_words("38%"))
    run = run_it(do, put, claude)
    assert run["result"]["payload"], run["reason"]
    assert run["result"]["payload"]["headline"] == "The case against it was better proven."
    assert run["result"]["output_class"] == "security_opinion"
    [[_, quote, place, _]] = rows(run, "The case against")
    assert quote == BAD and place.endswith("page 2")
    judged = [json.loads(r.messages[0]["content"]) for _, r in claude.seen][-2:]
    assert judged[0]["first"][0]["quote"] == judged[1]["second"][0]["quote"] == GOOD


@pytest.mark.parametrize("who", ["first", "second"])
def test_a_judge_that_follows_the_order_gives_no_verdict(do, put, who):
    run = run_it(do, put, scripted(lambda _: verdict(who, "x1", "y1")))
    assert "order of the two sides" in run["result"]["payload"]["headline"]
    assert run["result"]["reason_code"] == "no_verdict"


def test_a_verdict_must_rest_on_a_statement_of_the_winner(do, put):
    def judge(given: dict) -> dict:
        first = any("38%" in s["quote"] for s in given["first"])
        return verdict("first", "y1", "z9") if first else verdict("second", "x1")

    run = run_it(do, put, scripted(judge))
    assert "named no statement" in run["result"]["payload"]["headline"]


def test_claims_without_proof_are_struck_and_never_reach_the_judge(do, put):
    extra = (("It will win.", "Everything about this company is excellent"),
             ("Orders grew by a third, 33%.", GOOD))  # fmt: skip
    claude = scripted(by_words("22%"), extra=extra)
    run = run_it(do, put, claude)
    assert len(rows(run, "Struck out for")) == 2 and run["result"]["status"] == "partial"
    judged = json.loads(claude.seen[-1][1].messages[0]["content"])
    assert len(judged["first"]) == len(judged["second"]) == 1


def test_one_side_alone_wins_nothing(do, put):
    run = run_it(do, put, scripted(by_words("22%"), against=False))
    assert "against had no statement with proof" in run["result"]["payload"]["headline"]


def test_filings_for_this_computer_only_are_never_sent(do, put):
    saved(do, put(PAGES, "local"))
    claude = Fake("must not be asked")
    run = do("research.debate", {"symbol": "ALPHA"}, claude=claude)
    assert claude.seen == [] and "Files page" in run["reason"]
