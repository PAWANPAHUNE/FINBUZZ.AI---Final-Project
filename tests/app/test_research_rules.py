# ruff: noqa: F811
"""A value of the rule book beside the page of a saved document."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox

from .memory_help import home  # noqa: F401
from .research_help import FILL, do, put, rows, world  # noqa: F401

pytestmark = pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox")
PAPER = [
    [("head", "Memorandum on taxes"), FILL],
    [("head", "Securities transaction tax"),
     "On delivery of shares the purchase bears 0.1 per cent of the value.",
     ("head", "Notice period"), "Securities transaction tax returns on delivery and purchase are "
     "due in 0.1 years."],
    [("head", "Fees"), "The purchase of a fund bears 0.1 per cent."],
]  # fmt: skip


@pytest.fixture
def paper(do, put, world):
    world.set_rule("stt.delivery.buy", 0.1, unit="percent of value")
    world.set_rule("stt.future.sell", 0.02, unit="percent of value")
    run = do("research.save_rules", {"file": put(PAPER), "title": "Budget memorandum",
                                     "published_on": "2024-07-23"})  # fmt: skip
    assert run["result"]["payload"], run["reason"]


def test_the_page_with_the_same_figure_and_words_is_shown(do, paper):
    run = do("research.rule_page", {"rule": "stt.delivery.buy"})
    held = rows(run, "Pages")
    assert [(r[0], r[1], r[2]) for r in held] == [
        ("Budget memorandum", 2, "Securities transaction tax")
    ]
    assert "0.1 per cent" in held[0][3]


def test_no_page_is_said_and_never_called_proof(do, paper):
    run = do("research.rule_page", {"rule": "stt.future.sell"})
    assert (run["result"]["status"], run["result"]["reason_code"]) == ("partial", "no_page")


def test_a_paper_published_later_is_not_used(do, paper):
    run = do("research.rule_page", {"rule": "stt.delivery.buy", "on": "2024-07-22"})
    assert run["result"]["payload"] is None and "no rule document" in run["reason"]


def test_a_day_in_the_future_is_refused(do, put):
    given = {"file": put(PAPER), "title": "Budget memorandum",
             "published_on": date(2999, 1, 1).isoformat()}  # fmt: skip
    assert "future" in do("research.save_rules", given)["reason"]
