"""What a person reads holds names and words, never the names that the code uses."""

from __future__ import annotations

import re

import pytest

from .market_data import START
from .service_help import run_capability
from .test_macro_board import economy
from .test_macro_policy import JUNE
from .test_market_briefs import DAYS, SHORT, weekdays, world
from .test_news import answer

CODE = re.compile(r"\b[A-Za-z]+_[A-Za-z_]+\b|\bNIFTY[A-Z0-9]+\b|\b(?:in|us|fx)\.[a-z0-9]+\b")
FILE = re.compile(r"\S+\.csv|var/import/nse|https?://\S+")
DAY = str(weekdays(START, DAYS)[-1])
RUNS = [
    ("market.regime_daily", {**SHORT, "on": DAY}),
    ("market.breadth", {**SHORT, "on": DAY, "index": "NIFTY50"}),
    ("market.uptrends", {**SHORT, "on": DAY, "index": "NIFTY50"}),
    ("market.top_risk", {"on": DAY, "index": "NIFTY50"}),
    ("market.bubble", {"on": DAY}),
    ("market.breakouts", {"on": DAY, "index": "NIFTY50"}),
    ("market.falls", {"on": DAY, "index": "NIFTY50"}),
    ("market.distribution_days", {"on": DAY}),
    ("market.follow_through", {"on": DAY}),
    ("market.board", {"on": DAY}),
    ("market.morning_brief", {"on": DAY, "symbols": ["IT0"]}),
    ("market.closing_review", {"on": DAY, "symbols": ["IT0"], "index": "NIFTY50"}),
    ("market.drift_watch", {"on": DAY}),
    ("sectors.rotation", {"on": DAY, "index": "NIFTY50"}),
    ("sectors.flows", {"on": DAY}),
    ("macro.regime", {"on": DAY}),
    ("macro.policy_day", {"kind": "rbi", "text": JUNE, "day": "2025-06-06"}),
    ("macro.scenarios", {"headline": "RBI cuts repo rate"}),
    ("news.monitor", {"on": DAY, "symbols": ["IT0"]}),
    ("news.calendar", {"on": DAY, "symbols": ["IT0"]}),
]


def read(run: dict) -> list[str]:
    """Every line that the page shows."""
    if not (held := run["result"]["payload"]):
        return [run["reason"] or run["result"]["reason"]]
    lines = [held["headline"], *held["notes"]]
    for fact in held["facts"]:
        lines += [fact["label"], str(fact["value"]), fact["unit"], fact["how"]]
    for table in held["tables"]:
        lines += [table["title"], *table["columns"]]
        lines += [str(cell) for row in table["rows"] for cell in row]
    return lines


@pytest.mark.parametrize(("name", "given"), RUNS, ids=[r[0] for r in RUNS])
def test_no_name_from_the_code_is_shown(db, founder, name: str, given: dict) -> None:
    lines = read(run_capability(db, founder, name, given, data=world()))
    assert [x for x in lines if CODE.search(FILE.sub("", x or ""))] == []


def test_the_board_of_the_economy_names_its_series(db, founder) -> None:
    lines = read(run_capability(db, founder, "macro.board", {}, data=economy()))
    assert [x for x in lines if CODE.search(FILE.sub("", x or ""))] == []


def test_the_daily_regime_has_a_line_for_each_of_the_eight_scores(db, founder) -> None:
    run = run_capability(db, founder, "market.regime_daily", {**SHORT, "on": DAY}, data=world())
    held = answer(run)
    scores = next(t for t in held["tables"] if t["title"].startswith("Scores"))
    gaps = next(t for t in held["tables"] if t["title"] == "Not there, or old")
    assert len(scores["rows"]) == 8
    without = {r[0] for r in scores["rows"] if r[2] is None}
    assert without <= {r[0] for r in gaps["rows"]}


DRAWN = re.compile(r"\b(Weak|Moderate|Strong|Very weak|Under pressure|Failed|rising|falling|steady)"
                   r"\b|\d{2} [A-Z][a-z]{2} \d{4}")  # fmt: skip


@pytest.mark.parametrize("name", ["market.follow_through", "macro.board", "sectors.flows"])
def test_how_a_figure_was_worked_out_holds_no_data(db, founder, name: str) -> None:
    """A model may see labels and `how` even when it may not see the figures."""
    from .test_sectors import money

    given, data = {
        "market.follow_through": lambda: (dict(RUNS)[name], world()),
        "macro.board": lambda: ({}, economy()),
        "sectors.flows": lambda: ({}, money()),
    }[name]()
    held = run_capability(db, founder, name, given, data=data)["result"]["payload"]
    assert [f["how"] for f in held["facts"] if DRAWN.search(f["how"])] == []
