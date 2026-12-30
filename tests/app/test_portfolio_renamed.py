"""A share that changed its name. Under both names it is one holding, and no figure misses it."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.core.db import Database
from finbuzz.models.contracts import Reply
from finbuzz.services import saving
from finbuzz.services.risk import limits
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from . import test_trades_from as trades
from .fake_data import FakeData, weekdays
from .fakes import Fake
from .portfolio_help import facts, payload, saved, table
from .service_help import run_capability
from .test_risk_gate import GOOD, OPEN, key, prices

OLD, NEW = "ZOMATO", "ETERNAL"
put = trades.put


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def data() -> FakeData:
    """ETERNAL was ZOMATO before. 100 every day; ITC is 50."""
    start = date.today() - timedelta(200)
    count = sum(d <= date.today() for d in weekdays(start, 300))
    made = FakeData()
    for symbol, price in ((NEW, 100.0), ("ITC", 50.0)):
        made.share(symbol, start=start, closes=[price] * count, sector="Made up")
    made.renamed(OLD, NEW)
    return made


@pytest.fixture
def ask(db, founder, data):
    return lambda name, **given: run_capability(db, founder, name, given, data=data)


BOTH = [
    {"symbol": OLD, "quantity": 10, "average_cost": 80, "account": "Zerodha"},
    {"symbol": NEW, "quantity": 30, "average_cost": 120, "account": "Upstox"},
    {"symbol": "ITC", "quantity": 120, "average_cost": 40},
]


def test_one_share_under_two_names_is_one_holding(ask, db, web, founder, data) -> None:
    saved(
        db,
        web,
        founder,
        data=data,
        holdings=BOTH,
        limits=[{"what": "one_holding", "most": 60}, {"what": "symbol", "name": OLD, "most": 30}],
    )

    run = ask("portfolio.health")

    assert facts(run)["Holdings"] == 2 and D(facts(run)["Value today"]) == 10000
    (row,) = [r for r in table(run, "Holdings") if r[0] in (OLD, NEW)]
    assert row[0] == NEW and D(row[3]) == 40
    # 40% of it: a limit on the old name must not read as nothing held.
    states = {r[0]: (r[1], D(r[2])) for r in table(run, "Your limits")}
    assert states["ETERNAL: at most 30%"] == ("broken", D(40))
    assert f"{OLD} is called {NEW} now" in str(payload(run)["notes"])


@pytest.mark.parametrize("given", [
    {"changes": [{"symbol": OLD, "quantity": 5}]},
    {"limits": [{"what": "symbol", "name": OLD, "most": 30}],
     "falls": [{"what": "all", "percent": 10}]},
    {"falls": [{"what": "symbol", "name": OLD, "percent": 10}]},
])  # fmt: skip
def test_an_old_name_that_is_typed_is_answered_with_the_new_one(
    ask, db, web, founder, data, given
) -> None:
    saved(db, web, founder, data=data, holdings=BOTH)
    run = ask("portfolio.what_if", **given)
    assert run["result"]["payload"] is None
    assert f"{OLD} is called {NEW} now" in run["reason"]


def test_a_share_that_should_stay_stays_under_its_old_name_too(ask, db, web, founder, data) -> None:
    saved(db, web, founder, data=data, holdings=BOTH)
    run = ask("portfolio.build", portfolio="Main", goal="even", keep=[OLD])
    assert run["result"]["payload"] is None
    assert f"{OLD} is called {NEW} now" in run["reason"]


def test_trades_under_the_old_name_explain_the_holding(ask, db, web, founder, data) -> None:
    day = (date.today() - timedelta(100)).isoformat()
    saved(db, web, founder, data=data, holdings=[{"symbol": NEW, "quantity": 10}], trades=[
        {"day": day, "side": "buy", "symbol": OLD, "quantity": 10, "price": 80, "charges": 0}
    ], income=[{"day": day, "symbol": OLD, "amount": 7}])  # fmt: skip

    made, same = ask("portfolio.returns"), ask("portfolio.reconcile")

    assert D(facts(made)["Gain"]) == 207 and made["result"]["status"] == "ok"
    assert payload(same)["headline"] == "Holdings and trades agree."


@pytest.mark.parametrize("way", ["file", "text", "portfolio"])
def test_bought_under_the_old_name_and_sold_under_the_new(
    ask, db, web, founder, data, put, way
) -> None:
    rows = [trades.HEAD, trades._row(OLD, 0, "buy", 10, 80, "1", isin=""),
            trades._row(NEW, 5, "sell", 10, 100, "2", isin="")]  # fmt: skip
    if way == "file":
        given = {"file": put(rows)}
    elif way == "text":
        given = {"trades": trades.make.csv(rows).decode()}
    else:
        saved(db, web, founder, data=data, holdings=BOTH, trades=[
            {"day": r[2], "side": r[4], "symbol": r[0], "quantity": r[5], "price": r[6]}
            for r in rows[1:]
        ])  # fmt: skip
        given = {"portfolio": "Main"}
    run = ask("risk.trade_coach", **given)
    assert run["result"]["payload"], run["reason"]
    assert facts(run)["Result before charges"] == 200
    assert f"{OLD} is called {NEW} now" in str(payload(run)["notes"])


@pytest.mark.parametrize(("held", "ordered"), [(OLD, NEW), (NEW, OLD), (OLD, OLD)])
def test_the_check_before_a_trade_counts_shares_under_either_name(
    db, web, founder, held, ordered
) -> None:
    """60 x 1500 alone is 9% of the account. With 100 more at 1500 it is 24%."""
    data = prices(**{NEW: 1500})
    data.renamed(OLD, NEW)
    with db.space(founder.tenant_id) as conn:
        limits._put(conn, key(), RiskLimits(account=1_000_000))
    saved(db, web, founder, data=data,
          holdings=[{"symbol": held, "quantity": 100, "average_cost": 1400}])  # fmt: skip
    given = {**OPEN, "orders": [{**GOOD, "symbol": ordered}], "portfolio": "Main"}
    run = run_capability(db, founder, "risk.check_trade", given, data=data)
    assert "with what you hold" in str(payload(run)["data"]["orders"]), payload(run)["data"]
    assert payload(run)["data"]["decision"] != "GO"


def test_the_journal_may_have_the_old_name(ask, db, web, founder, data) -> None:
    today = saving.local_day("IN")
    with db.space(founder.tenant_id) as conn:
        row = store.create(conn, store.Idea(symbol=OLD, statement="x", stop=70), key(), today)
        bought = store.Deal(quantity=10, price=80, day=today - timedelta(5))
        store.open_position(conn, row["id"], key(), bought, today)
    saved(db, web, founder, data=data, holdings=[{"symbol": NEW, "quantity": 10}])

    ideas = table(ask("portfolio.ideas"), "Ideas and holdings")
    beside = table(ask("portfolio.reconcile"), "Holdings against the journal")

    assert [(r[0], r[1]) for r in ideas] == [(NEW, "nothing to do")]
    assert [(r[0], r[-1]) for r in beside] == [(NEW, "same")]


@pytest.mark.parametrize(
    ("name", "says"), [(OLD, f"{OLD} is called {NEW} now"), ("NOSUCH", "nothing called NOSUCH")]
)
def test_a_question_about_a_name_that_is_not_in_use_is_not_answered_with_zero(
    ask, db, web, founder, data, name, says
) -> None:
    saved(db, web, founder, data=data, holdings=BOTH)
    groq = Fake(Reply(text="{}", data={"view": "symbol", "name": name}))
    run = run_capability(db, founder, "portfolio.ask", {"question": f"How much is in {name}?"},
                         data=data, groq=groq)  # fmt: skip
    assert run["result"]["payload"] is None and says in run["reason"], run["reason"]
