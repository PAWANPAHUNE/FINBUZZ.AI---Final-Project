"""One portfolio by its name, one account of it, and what it was on an earlier day."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz import sandbox
from finbuzz.core.db import Database
from finbuzz.files import store as files
from finbuzz.services.portfolio import store

from . import file_samples as make
from .conftest import member
from .fake_data import FakeData, weekdays
from .portfolio_help import ISIN, TYPED, answer, facts, market, payload, saved, table
from .service_help import run_capability

START = date(2026, 1, 1)
USED = "Saved portfolio used"


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def steady(**prices: float) -> FakeData:
    """Shares whose real price is the same every day, up to today."""
    today = date.today()
    count = len([d for d in weekdays(START, 700) if d <= today])
    data = FakeData()
    for symbol, price in prices.items():
        data.share(symbol, start=START, closes=[price] * count, sector="Made up")
    return data


def health(db, user, data, **given) -> dict:
    return run_capability(db, user, "portfolio.health", given, data=data)


def ago(days: int) -> date:
    return date.today() - timedelta(days)


def test_the_answer_names_the_version_and_its_day(db, founder, web) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}],
          counted_on=str(ago(3)))  # fmt: skip
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 12}],
          counted_on=str(ago(1)))  # fmt: skip

    run = health(db, founder, data, portfolio="Main")

    assert facts(run)[USED] == f"Main, version 2, counted on {ago(1):%d %b %Y}"
    assert D(facts(run)["Value today"]) == 1200


def test_an_earlier_day_takes_the_version_and_the_prices_of_then(db, founder, web) -> None:
    today = date.today()
    count = len([d for d in weekdays(START, 700) if d <= today])
    data = FakeData()
    data.share("INFY", start=START, closes=[100.0] * (count - 20) + [150.0] * 20)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}],
          counted_on=str(ago(90)))  # fmt: skip
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 30}],
          counted_on=str(ago(5)))  # fmt: skip

    then = health(db, founder, data, portfolio="Main", on=str(ago(60)))

    assert facts(then)[USED] == f"Main, version 1, counted on {ago(90):%d %b %Y}"
    assert D(facts(then)["Value then"]) == 1000
    assert then["result"]["as_of"][:10] <= str(ago(60))
    assert D(facts(health(db, founder, data, portfolio="Main"))["Value today"]) == 4500


def test_a_statement_added_later_counts_from_its_own_day(db, founder, web) -> None:
    """Version 2 is older than version 1 by the day it was counted."""
    data = steady(INFY=100)
    for quantity, days in ((10, 10), (99, 40)):
        saved(db, web, founder, data=data, counted_on=str(ago(days)),
              holdings=[{"symbol": "INFY", "quantity": quantity}])  # fmt: skip

    for days, worth in ((5, 1000), (20, 9900)):
        assert D(facts(health(db, founder, data, on=str(ago(days))))["Value then"]) == worth


@pytest.mark.parametrize(
    ("on", "said"),
    [(300, "its first version counts from"), (-3, "this day is in the future")],
)
def test_a_day_without_holdings_is_refused(db, founder, web, on, said) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}],
          counted_on=str(ago(30)))  # fmt: skip

    run = health(db, founder, data, portfolio="Main", on=str(ago(on)))

    assert run["result"]["payload"] is None and said in run["reason"]


def test_a_deleted_portfolio_is_not_held_after_that(db, founder, web) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}],
          counted_on=str(ago(30)))  # fmt: skip
    gone = run_capability(db, founder, "portfolio.delete", {"name": "Main"}, data=data)
    assert answer(db, web, founder, gone, data=data)["status"] == "done"

    assert (
        "was deleted before that day" in health(db, founder, data, on=str(date.today()))["reason"]
    )
    # What was held before the deletion is still true of then.
    assert D(facts(health(db, founder, data, on=str(ago(10))))["Value then"]) == 1000


def test_a_wrong_name_gets_the_names_there_are(db, founder, web) -> None:
    data = steady(INFY=100)
    for name in ("Main", "Mother"):
        saved(db, web, founder, name, data=data, holdings=[{"symbol": "INFY", "quantity": 1}])

    run = health(db, founder, data, portfolio="Mian")

    assert run["reason"] == "there is no saved portfolio called Mian. You have Main, Mother"


TWO = [
    {"symbol": "INFY", "quantity": 10, "account": "Zerodha 1234"},
    {"symbol": "INFY", "quantity": 5, "account": "Upstox 9"},
    {"symbol": "ITC", "quantity": 20, "account": "Upstox 9"},
    {"symbol": "ITC", "quantity": 1},
]


def test_two_accounts_are_one_portfolio_and_each_can_be_seen_alone(db, founder, web) -> None:
    data = steady(INFY=100, ITC=10)
    saved(db, web, founder, data=data, holdings=TWO, cash=5000,
          limits=[{"what": "one_holding", "most": 90}])  # fmt: skip

    both = health(db, founder, data)
    one = health(db, founder, data, account="upstox 9")
    bare = health(db, founder, data, account="not named")

    assert D(facts(both)["Value today"]) == 6710 and facts(both)["Holdings"] == 2
    assert D(facts(one)["Value today"]) == 700 and D(facts(one)["Cash"]) == 0
    assert facts(one)[USED].endswith("; only account Upstox 9")
    assert [r[0] for r in table(one, "Holdings")] == ["INFY", "ITC"]
    assert any("belong to the whole portfolio" in n for n in payload(one)["notes"])
    assert D(facts(bare)["Value today"]) == 10


def test_an_unknown_account_gets_the_accounts_there_are(db, founder, web) -> None:
    data = steady(INFY=100, ITC=10)
    saved(db, web, founder, data=data, holdings=TWO)

    run = health(db, founder, data, account="Groww")

    assert "It has: Upstox 9, Zerodha 1234, not named" in run["reason"]


def test_all_together_names_every_version_and_leaves_plans_out(db, founder, web) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 1}],
          counted_on=str(ago(30)))  # fmt: skip
    saved(db, web, founder, "Mother", data=data, holdings=[{"symbol": "INFY", "quantity": 2}],
          counted_on=str(ago(2)))  # fmt: skip

    now, then = (health(db, founder, data, portfolio="*", **on)
                 for on in ({}, {"on": str(ago(10))}))  # fmt: skip

    assert D(facts(now)["Value today"]) == 300
    assert facts(now)[USED].count("version 1") == 2
    assert D(facts(then)["Value then"]) == 100
    assert any(n.startswith("Mother had no holdings yet") for n in payload(then)["notes"])


def test_nobody_reads_the_portfolio_of_another(db, founder, web, owner, settings) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 1}])
    other = member(settings, owner, "other@example.com")

    run = health(db, other, data)

    assert run["reason"] == "there is no saved portfolio called Main"


# A split after the holdings were counted


def halved(kind: str, factor: float, days: int = 10) -> FakeData:
    data = steady(INFY=1000, ITC=100)
    getattr(data, kind)("INFY", ago(days), factor)
    return data


@pytest.mark.parametrize(("kind", "factor"), [("split", 5), ("bonus", 2), ("bonus", 1.5)])
def test_a_split_after_the_count_changes_no_value(db, founder, web, kind, factor) -> None:
    data = halved(kind, factor)
    held = [{"symbol": "INFY", "quantity": 10, "average_cost": 900},
            {"symbol": "ITC", "quantity": 10, "average_cost": 100}]  # fmt: skip
    saved(db, web, founder, data=data, holdings=held, counted_on=str(ago(30)))

    run = health(db, founder, data)
    row = next(r for r in table(run, "Holdings") if r[0] == "INFY")

    assert D(facts(run)["Value today"]) == 11000
    assert D(row[3]) == 10 * D(str(factor)) and D(facts(run)["Gain on paper"]) == 1000
    assert run["result"]["status"] == "partial" and run["result"]["reason_code"] == "split_since"
    assert any(f"{kind} on {ago(10):%d %b %Y}" in n for n in payload(run)["notes"])


def test_a_part_of_a_share_is_not_counted(db, founder, web) -> None:
    data = halved("bonus", 1.5)
    saved(db, web, founder, data=data, counted_on=str(ago(30)),
          holdings=[{"symbol": "INFY", "quantity": 5}])  # fmt: skip

    run = health(db, founder, data)

    assert D(table(run, "Holdings")[0][3]) == 7
    assert any("A part of a share is paid in money" in n for n in payload(run)["notes"])


def test_a_split_before_the_count_is_already_in_it(db, founder, web) -> None:
    data = halved("split", 5, days=40)
    saved(db, web, founder, data=data, counted_on=str(ago(30)),
          holdings=[{"symbol": "INFY", "quantity": 50}])  # fmt: skip

    run = health(db, founder, data)

    assert D(facts(run)["Value today"]) == 10000 and "split" not in run["result"]["reason_code"]


def test_on_the_day_before_the_split_the_old_number_is_right(db, founder, web) -> None:
    data = halved("split", 5)
    saved(db, web, founder, data=data, counted_on=str(ago(30)),
          holdings=[{"symbol": "INFY", "quantity": 10}])  # fmt: skip

    then = health(db, founder, data, on=str(ago(15)))

    assert D(facts(then)["Value then"]) == 10000 and D(table(then, "Holdings")[0][3]) == 10


def test_splits_that_nobody_knows_are_said(db, founder, web) -> None:
    class Uncorrected(FakeData):
        def many_bars(self, symbols, start, end=None, *, adjusted=True, **more):
            return super().many_bars(symbols, start, end, adjusted=False, **more)

    data = steady(INFY=100)
    data.__class__ = Uncorrected
    saved(db, web, founder, data=data, counted_on=str(ago(30)),
          holdings=[{"symbol": "INFY", "quantity": 10}])  # fmt: skip

    run = health(db, founder, data)

    assert run["result"]["reason_code"] == "actions_unsure"
    assert any("had a split or bonus since" in n and "INFY" in n for n in payload(run)["notes"])


def test_two_versions_and_the_table_of_versions_show_their_days(db, founder, web) -> None:
    data = steady(INFY=100)
    for days in (40, 10):
        saved(db, web, founder, data=data, counted_on=str(ago(days)),
              holdings=[{"symbol": "INFY", "quantity": days}])  # fmt: skip

    run = run_capability(db, founder, "portfolio.show", {}, data=data)

    rows = [t for t in payload(run)["tables"] if t["title"] == "Versions"][0]
    at = rows["columns"].index("Counted on")
    assert [r[at] for r in rows["rows"]] == [str(ago(10)), str(ago(40))]


def test_typed_still_works(db, founder, web) -> None:
    saved(db, web, founder, holdings=TYPED)
    assert facts(health(db, founder, market()))[USED].startswith("Main, version 1")


# Bringing back an old version, and the day of a count


def test_an_old_version_that_comes_back_undoes_the_ones_after_it(db, founder, web) -> None:
    data = steady(INFY=100)
    for quantity, days in ((10, 40), (99, 20)):
        saved(db, web, founder, data=data, counted_on=str(ago(days)),
              holdings=[{"symbol": "INFY", "quantity": quantity}])  # fmt: skip
    saved(db, web, founder, data=data, bring_back=1)

    # The 99 were a mistake, so they were never held, also not on a day between the two.
    for on in ({}, {"on": str(ago(10))}, {"on": str(date.today())}):
        run = health(db, founder, data, **on)
        assert facts(run)[USED] == f"Main, version 3, counted on {ago(40):%d %b %Y}", on


def test_the_same_holdings_counted_later_are_a_new_version(db, founder, web) -> None:
    data, held = steady(INFY=100), [{"symbol": "INFY", "quantity": 10}]
    saved(db, web, founder, data=data, holdings=held, counted_on=str(ago(30)))
    same = run_capability(db, founder, "portfolio.save",
                          {"holdings": held, "counted_on": str(ago(30))}, data=data)  # fmt: skip
    saved(db, web, founder, data=data, holdings=held, counted_on=str(ago(3)))

    assert "is already saved" in payload(same)["headline"]
    assert (
        facts(health(db, founder, data))[USED] == f"Main, version 2, counted on {ago(3):%d %b %Y}"
    )


def test_nothing_is_counted_in_the_future(db, founder) -> None:
    given = {"holdings": [{"symbol": "INFY", "quantity": 1}], "counted_on": str(ago(-2))}
    run = run_capability(db, founder, "portfolio.save", given, data=steady(INFY=100))
    assert "in the future" in run["reason"]


def test_returns_on_an_earlier_day_leave_later_trades_out(db, founder, web) -> None:
    today = date.today()
    count = len([d for d in weekdays(START, 700) if d <= today])
    data = FakeData()
    data.share("INFY", start=START, closes=[100.0] * (count - 40) + [120.0] * 40)
    trades = [{"day": str(ago(200)), "side": "buy", "symbol": "INFY", "quantity": 10,
               "price": 100, "charges": 0},
              {"day": str(ago(30)), "side": "sell", "symbol": "INFY", "quantity": 10,
               "price": 120, "charges": 0}]  # fmt: skip
    held = [{"symbol": "INFY", "quantity": 10}]
    saved(db, web, founder, data=data, holdings=held, trades=trades, counted_on=str(ago(100)))

    run = run_capability(db, founder, "portfolio.returns", {"on": str(ago(90))}, data=data)

    # Ten shares at 100 and nothing sold yet: no gain, and no hint of the rise that came later.
    assert D(facts(run)["Gain"]) == 0 and D(facts(run)["Value then"]) == 1000
    assert "Not in the return" not in [t["title"] for t in payload(run)["tables"]]


# An older version that is brought back


def _brought(db, founder, web, data, version: int, **given) -> dict:
    return saved(db, web, founder, data=data, bring_back=version, **given)


def test_the_day_that_is_entered_with_an_older_version_counts(db, founder, web) -> None:
    data = steady(INFY=100)
    for quantity, days in ((10, 60), (20, 30)):
        saved(db, web, founder, data=data, counted_on=str(ago(days)),
              holdings=[{"symbol": "INFY", "quantity": quantity}])  # fmt: skip
    _brought(db, founder, web, data, 1, counted_on=str(ago(5)))

    worth = {n: D(facts(health(db, founder, data, on=str(ago(n))))["Value then"])
             for n in (45, 20, 3)}  # fmt: skip

    # Ten again since five days ago. What was held in between stays what it was.
    assert worth == {45: 1000, 20: 2000, 3: 1000}
    assert facts(health(db, founder, data))[USED].endswith(f"counted on {ago(5):%d %b %Y}")


def test_a_statement_without_a_day_keeps_the_day_it_was_saved_on(
    db, founder, web, settings
) -> None:
    """Brought back later it would else count from today, and nobody held it today."""
    if why := sandbox.unavailable():
        pytest.skip(why)
    files.use(settings.finbuzz_data_dir)
    bare = [["Symbol", "ISIN", "Quantity"], ["INFY", ISIN["INFY"], 10]]
    file = str(files.save(db, founder, "no-day.csv", make.csv(bare)).id)
    data = market()
    saved(db, web, founder, data=data, file=file)
    with db.space(founder.tenant_id) as conn:
        first = store.one(conn, "Main", 1)
    assert first["content"]["as_of"] is None
    assert store.counted_on(first | {"at": first["at"] - timedelta(40)}) == ago(40)
    same = run_capability(db, founder, "portfolio.save", {"name": "Main", "bring_back": 1},
                          data=data)  # fmt: skip
    assert "already saved" in payload(same)["headline"]
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 3}])
    _brought(db, founder, web, data, 1)

    with db.space(founder.tenant_id) as conn:
        back = store.newest(conn, "Main")
    assert back["content"]["as_of"] == store.counted_on(first).isoformat()


def test_the_newest_version_brought_back_is_already_saved(db, founder, web) -> None:
    data = steady(INFY=100)
    saved(db, web, founder, data=data, holdings=[{"symbol": "INFY", "quantity": 10}])
    run = run_capability(db, founder, "portfolio.save", {"name": "Main", "bring_back": 1},
                         data=data)  # fmt: skip
    assert "already saved" in payload(run)["headline"]


def test_a_deleted_portfolio_is_not_called_one_without_holdings_yet(db, founder, web) -> None:
    data = steady(INFY=100)
    for name in ("Main", "Mother"):
        saved(db, web, founder, name, data=data, counted_on=str(ago(30)),
              holdings=[{"symbol": "INFY", "quantity": 1}])  # fmt: skip
    gone = run_capability(db, founder, "portfolio.delete", {"name": "Mother"}, data=data)
    answer(db, web, founder, gone, data=data)

    said = payload(health(db, founder, data, portfolio="*", on=str(date.today())))["notes"]

    assert any(n.startswith("Mother was deleted before that day") for n in said)
    assert not any("no holdings yet" in n for n in said)
