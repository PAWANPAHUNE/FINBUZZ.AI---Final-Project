"""What looks like a slip is named in the question before saving, and decides nothing."""

from __future__ import annotations

import html
import re
from datetime import date, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.files import store
from finbuzz.web import said

from . import file_samples as make
from .portfolio_help import ISIN, NOBODY, market, payload, saved, table, versions, waiting
from .service_help import run_capability

HEAD = ["Stock Name", "ISIN", "Quantity", "Average buy price", "Closing price", "Closing value"]
GOOD = {"symbol": "INFY", "quantity": 10, "average_cost": 1400}


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def ask(db, founder):
    """The doubts in the question, as the person sees them."""

    def run(data=None, name="Main", **given) -> list[str]:
        made = run_capability(
            db, founder, "portfolio.save", {"name": name, **given}, data=data or market()
        )
        assert made["status"] == "paused", made["reason"]
        (asked,) = [w for w in waiting(db, founder) if w["run_id"] == made["id"]]
        points = asked["given"]["draft"]["look_again"]
        assert ("look again" in asked["says"]) == bool(points)
        return points

    return run


@pytest.fixture
def put(db, founder, settings):
    if why := sandbox.unavailable():
        pytest.skip(why)
    store.use(settings.finbuzz_data_dir)
    return lambda rows: str(store.save(db, founder, "made-up.csv", make.csv(rows)).id)


def test_ordinary_holdings_raise_no_doubt(ask) -> None:
    assert ask(holdings=[GOOD, {"symbol": "ITC", "quantity": 5}]) == []


@pytest.mark.parametrize(
    ("cost", "says"), [(140, "less than an eighth"), (14000, "more than five times")]
)
def test_a_cost_with_a_digit_too_few_or_too_many_is_named(ask, cost, says) -> None:
    (point,) = ask(holdings=[{**GOOD, "average_cost": cost}])
    assert point.startswith("INFY: the average cost is") and says in point
    # The price itself is the market's and has rights of its own, so it is not quoted.
    assert not re.search(r"\d{3}", point)


def test_a_great_gain_or_loss_is_no_slip(ask) -> None:
    for cost in (6000, 400):
        assert ask(name=f"Cost {cost}", holdings=[{**GOOD, "average_cost": cost}]) == []


def test_without_a_price_it_says_that_nothing_was_compared(ask) -> None:
    data = market()
    data.share("OLDCO", start=date.today() - timedelta(900), days=100, price=10)
    (point,) = ask(data, holdings=[{"symbol": "OLDCO", "quantity": 5, "average_cost": 1}])
    assert "was not looked for: OLDCO" in point


def test_the_same_share_twice_in_one_account_is_named_and_not_in_two(ask) -> None:
    twice = [{**GOOD, "account": "A"}, {**GOOD, "account": "A"}]
    assert "every row counts: INFY" in ask(holdings=twice)[0]
    assert ask(name="Other", holdings=[twice[0], {**GOOD, "account": "B"}]) == []


def test_an_old_count_is_named(ask) -> None:
    day = date.today() - timedelta(40)
    (point,) = ask(holdings=[GOOD], counted_on=day.isoformat())
    assert "40 days ago" in point and f"{day:%d %b %Y}" in point


def test_what_changes_against_the_version_before_is_named(ask, db, web, founder) -> None:
    saved(db, web, founder, holdings=[GOOD, {"symbol": "ITC", "quantity": 5}])
    (point,) = ask(holdings=[{**GOOD, "quantity": 100}, {"symbol": "SBIN", "quantity": 1}])
    assert "INFY from 10 to 100; ITC is no longer there; SBIN is new" in point
    assert point.startswith("Compared with version 1 of ")


def test_a_statement_with_holes_says_what_is_missing(ask, put) -> None:
    file = put([
        ["Holdings statement for stocks as on 31-03-2026"], HEAD,
        ["INFY (made up)", ISIN["INFY"], 10, 1400, 120, 1200],
        ["Nobody Knows Ltd", NOBODY, 3, 50, 40, 120],
        ["Broken row", ISIN["ITC"], "many", 50, 40, 120],
    ])  # fmt: skip
    points = " | ".join(ask(file=file))
    for part in ("Nobody Knows Ltd", "could not be used", "31 Mar 2026"):
        assert part in points, part


def test_a_price_far_from_the_market_on_its_day_may_be_another_security(ask, put) -> None:
    """The ISIN of one share and the price of another: the row was matched, and wrongly read."""
    day = date.today() - timedelta(3)
    file = put([[f"Holdings statement for stocks as on {day:%d-%m-%Y}"], HEAD,
                ["INFY (made up)", ISIN["INFY"], 10, 1400, 120, 1200]])  # fmt: skip
    assert "may be another security" in ask(file=file)[0]


@pytest.mark.parametrize("what", ["holdings", "trades"])
def test_dollars_are_not_counted_as_rupees(db, founder, put, owner, what) -> None:
    if what == "holdings":
        given = {"file": put([["Symbol", "Quantity", "Average Cost (USD)"], ["INFY", 10, 15]])}
    else:
        rows = [["Symbol", "Trade Date", "Action", "Qty", "Price (USD)"],
                ["INFY", "2026-01-05", "BUY", 1, 10]]  # fmt: skip
        given = {"holdings": [GOOD], "trades_file": put(rows)}
    run = run_capability(db, founder, "portfolio.save", given, data=market())
    assert run["status"] == "done" and run["result"]["payload"] is None
    assert "USD" in run["reason"], run["reason"]
    assert versions(owner) == []


def test_a_draft_shows_its_doubts_before_anything_is_saved(db, founder) -> None:
    run = run_capability(
        db, founder, "portfolio.draft", {"holdings": [{**GOOD, "average_cost": 140}]}, data=market()
    )
    assert "average cost" in table(run, "Look again")[0][0]


def test_a_doubt_that_was_answered_with_yes_makes_no_new_version(db, web, founder) -> None:
    given = {"holdings": [{**GOOD, "average_cost": 140}]}
    saved(db, web, founder, **given)
    again = run_capability(db, founder, "portfolio.save", {"name": "Main", **given}, data=market())
    assert "already saved" in payload(again)["headline"]


def test_the_doubts_are_not_readable_in_the_database(db, founder, owner) -> None:
    run_capability(db, founder, "portfolio.save",
                   {"holdings": [{**GOOD, "average_cost": 140}]}, data=market())  # fmt: skip
    held = str(owner.execute("SELECT says, given FROM approvals").fetchall())
    assert "INFY" not in held and "average cost" not in held


# The page of the question


@pytest.fixture
def me(asha, owner) -> User:
    row = owner.execute("SELECT id, tenant_id FROM auth.users WHERE email = 'asha@example.com'")
    return User(*row.fetchone(), "asha@example.com", "founder")


def test_the_question_shows_the_rows_as_a_table_and_the_doubts_first(asha, me, db) -> None:
    run = run_capability(
        db, me, "portfolio.save",
        {"holdings": [{**GOOD, "average_cost": 140}, {"symbol": "ITC", "quantity": 5}],
         "limits": [{"what": "one_holding", "most": 60}]}, data=market(),
    )  # fmt: skip
    for where in ("/approvals", f"/runs/{run['id']}"):
        page = html.unescape(asha.get(where).text)
        assert "{'" not in page and "[{" not in page, where
        assert page.index("look again</dt>") < page.index("rows</dt>")
        rows = re.search(r"<dt>rows</dt>.*?</table>", page, re.DOTALL)[0]
        assert '<th scope="col">quantity</th>' in rows and "<td>INFY</td>" in rows
        assert "<td>ITC</td>" in rows


def test_hidden_signs_are_visible_in_every_part_of_a_question() -> None:
    bad = "a\u202eb"
    shown = str(said.values({
        "text": bad, "lines": [bad], "rows": [{"x": bad, bad: 1}], "deep": {"in": {"side": bad}},
        "mixed": [{"x": [bad, {"y": bad}]}],
    }))  # fmt: skip
    assert "\u202e" not in shown and "\\u202e" not in shown and shown.count("a[U+202E]b") == 7


def test_no_value_is_left_out_of_a_question() -> None:
    shown = said.values({"n": 0, "no": False, "nothing": None, "none": [], "in": {"a": 0, "b": ""}})
    assert [(v["name"], v.get("text")) for v in shown] == [
        ("n", "0"), ("no", "no"), ("nothing", ""), ("none", "none"), ("in", None),
    ]  # fmt: skip
    assert shown[-1]["inside"] == [{"name": "a", "text": "0"}]
