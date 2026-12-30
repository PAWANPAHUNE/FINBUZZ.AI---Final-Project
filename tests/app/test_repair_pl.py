"""The second look of 30 December: a figure worked from example values is never the person's own.

Everything here is made up.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.core.db import Database
from finbuzz.models.contracts import Reply
from finbuzz.services.portfolio import store
from finbuzz.services.registry import get
from finbuzz.web import forms, mine

from .conftest import HOME
from .fakes import Fake
from .portfolio_help import answer, market, saved
from .service_help import run_capability
from .test_pages_work import user_of

ORIGIN = {"Origin": HOME}
TRADES = "symbol,date,side,quantity,price\nTCS,2025-05-02,buy,3,3000\nTCS,2025-09-01,sell,3,3300"


def _example_boxes(asha, capability_id: str) -> dict[str, str]:
    """What the page sends when nobody typed anything."""
    shown = asha.get(f"/api/forms/{capability_id}?example=true").json()["fields"]
    return {f["path"]: forms.sent_as(f) for f in forms.leaves(shown)}


def _title(asha, capability_id: str, sent: dict, **more) -> str:
    reply = asha.post(f"/api/forms/{capability_id}", json={"sent": sent, **more}, headers=ORIGIN)
    assert reply.status_code == 201, reply.text
    return asha.get(f"/api/runs/{reply.json()['id']}").json()["title"]


def test_one_changed_box_does_not_make_the_other_example_values_yours(asha) -> None:
    sent = _example_boxes(asha, "tax.india") | {"dividends": "20000"}
    assert _title(asha, "tax.india", sent, example=True).startswith("Example: ")


def test_an_answer_with_no_example_value_left_is_yours(asha) -> None:
    sent = _example_boxes(asha, "tax.india") | {"trades": TRADES, "year": "", "dividends": ""}
    assert not _title(asha, "tax.india", sent, example=True).startswith("Example: ")


def test_the_person_can_say_that_the_values_are_theirs(asha) -> None:
    sent = _example_boxes(asha, "tax.india") | {"dividends": "20000"}
    title = _title(asha, "tax.india", sent, example=True, mine=True)
    assert not title.startswith("Example: ")


def test_a_choice_that_stays_as_the_example_had_it_is_no_example_value(asha) -> None:
    sent = {"price": "900", "quantity": "7", "exit_price": "950"}
    sent = _example_boxes(asha, "risk.true_cost") | sent | {"broker.flat": ""}
    assert not _title(asha, "risk.true_cost", sent, example=True).startswith("Example: ")


def test_the_old_page_marks_them_as_well(asha) -> None:
    boxes = forms.fields(get("risk.true_cost"), example=True)
    sent = {f["path"]: forms.sent_as(f) for f in forms.leaves(boxes)}
    reply = asha.post(
        "/capabilities/risk.true_cost", data={**sent, "quantity": "7", "_example": "1"},
        headers=ORIGIN, follow_redirects=False,
    )  # fmt: skip
    run = reply.headers["location"].rsplit("/", 1)[-1]
    assert asha.get(f"/api/runs/{run}").json()["title"].startswith("Example: ")


# What the person saved stands in the boxes.

IDEA = {
    "symbol": "ITC", "statement": "Bounce (made up)", "planned_entry": 287, "stop": 275,
    "target": 310,
}  # fmt: skip
HELD = [{"symbol": "INFY", "quantity": 40, "average_cost": 1200},
        {"symbol": "HDFCBANK", "quantity": 60, "average_cost": 700}]  # fmt: skip


@pytest.fixture
def me(owner, asha):
    return user_of(owner, "asha@example.com")


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _form(asha, capability_id: str) -> dict:
    return asha.get(f"/api/forms/{capability_id}?example=true").json()


def _done(db, web, me, capability_id: str, given: dict) -> dict:
    data = market()
    run = run_capability(db, me, capability_id, given, data=data)
    while run["status"] == "paused":
        run = answer(db, web, me, run, data=data)
    assert run["status"] == "done", run["reason"]
    return run["result"]["payload"]["data"]


def _traded(db, web, me) -> None:
    idea = _done(db, web, me, "journal.new_idea", IDEA)["id"]
    first = {"quantity": 200, "price": 287, "day": "2026-08-03", "charges": 118}
    last = {"quantity": 200, "price": "266.6", "day": "2026-09-01", "charges": 131}
    _done(db, web, me, "journal.entry", {"idea": idea, "deal": first})
    _done(db, web, me, "journal.exit", {"idea": idea, "deal": last, "reason": "stop"})


def test_a_person_with_nothing_saved_has_nothing_in_the_boxes_but_the_example(asha) -> None:
    for capability_id in ("tax.india", "risk.trade_coach", "options.protect", "portfolio.build"):
        assert _form(asha, capability_id)["mine"] == {}, capability_id


def test_tax_and_habits_are_filled_from_the_journal(asha, me, db, web) -> None:
    _traded(db, web, me)
    _done(db, web, me, "risk.set_limits", {"account": 800000, "risk_per_trade": 1})

    tax = _form(asha, "tax.india")
    assert tax["mine_whole"]
    assert tax["mine"]["trades"].splitlines() == [
        "symbol,date,side,quantity,price,charges",
        "ITC,2026-08-03,buy,200,287,118",
        "ITC,2026-09-01,sell,200,266.6,131",
    ]
    assert tax["mine"]["dividends"] == "" and tax["mine"]["year"] == ""

    habits = _form(asha, "risk.trade_coach")["mine"]
    assert habits["trades"].startswith("symbol,trade_date,trade_type,quantity,price,charges\nITC,")
    assert (habits["account"], habits["most_loss"], habits["charges"]) == ("800000", "1", "")


def test_the_size_takes_the_account_from_the_saved_limits(asha, me, db, web) -> None:
    _done(db, web, me, "risk.set_limits", {"account": 800000, "risk_per_trade": "0.5"})
    form = _form(asha, "risk.position_size")
    assert not form["mine_whole"]
    assert form["mine"] == {"account": "800000", "risk_percent": "0.5", "most_position": "20"}


def test_protection_and_plans_start_from_what_is_owned(asha, me, db, web) -> None:
    saved(db, web, me, "Family", holdings=HELD)

    protect = _form(asha, "options.protect")
    mine = protect["mine"]
    assert (mine["symbol"], mine["shares"]) == ("INFY", "40"), "the most money is in INFY"
    assert mine["put_strike"] == mine["put_price"] == mine["spot"] == mine["lot"] == ""
    assert mine["expiry"] and protect["held"] == {"INFY": "40", "HDFCBANK": "60"}

    build = _form(asha, "portfolio.build")["mine"]
    assert build["portfolio"] == "Family" and build["new_money"] == "0"
    assert build["limits"] == "" and build["shares"] == ""


# Plans keep the person's saved limits, and say when nothing is broken.

SPREAD = [{"symbol": "INFY", "quantity": 40, "average_cost": 1200},
          {"symbol": "HDFCBANK", "quantity": 30, "average_cost": 1500},
          {"symbol": "SBIN", "quantity": 40, "average_cost": 700},
          {"symbol": "ITC", "quantity": 100, "average_cost": 400},
          {"symbol": "SUNPHARMA", "quantity": 20, "average_cost": 1500}]  # fmt: skip
BANKS_20 = [{"what": "group", "name": "banks", "most": 20}]


def _plan(db, web, me, service: str, data, **given) -> dict:
    calm = Fake(*[Reply(text='{"objections": []}', data={"objections": []})] * 2)
    run = run_capability(db, me, f"portfolio.{service}", given, data=data, claude=calm)
    assert run["status"] == "done", run["reason"]
    return run["result"]["payload"]


def _worth(data, plan: dict) -> dict[str, D]:
    def price(symbol: str) -> D:
        return D(str(data.bars(symbol, date.today() - timedelta(20), adjusted=False).last.close))

    found = {r["symbol"]: D(r["quantity"]) * price(r["symbol"]) for r in plan["draft"]["rows"]}
    return found | {"cash": D(plan["draft"]["cash"])}


def test_saved_limits_hold_beside_the_ones_typed_now(db, me, web) -> None:
    data = market()
    held = [{"symbol": "INFY", "quantity": 20, "average_cost": 1000},
            {"symbol": "HDFCBANK", "quantity": 30, "average_cost": 1000}]  # fmt: skip
    saved(db, web, me, data=data, holdings=held, cash=20000,
          limits=[{"what": "one_holding", "most": 25}])  # fmt: skip

    made = _plan(db, web, me, "build", data, portfolio="Main", limits=BANKS_20,
                 shares=["ITC", "SUNPHARMA", "SBIN"])  # fmt: skip

    for plan in made["data"]["plans"]:
        worth = _worth(data, plan)
        total = sum(worth.values())
        assert all(100 * w <= 25 * total for s, w in worth.items() if s != "cash"), worth
        assert "every single holding: at most 25%" in [c["label"] for c in plan["limits"]]


def test_no_plan_buys_one_share_beyond_the_risk_limit(db, me, web) -> None:
    data = market()
    held = [{"symbol": "INFY", "quantity": 10, "average_cost": 1000},
            {"symbol": "ITC", "quantity": 20, "average_cost": 400}]  # fmt: skip
    saved(db, web, me, data=data, holdings=held)
    _done(db, web, me, "risk.set_limits", {"account": 200000, "most_position": 15})

    made = _plan(db, web, me, "contribute", data, portfolio="Main", amount=60000,
                 shares=["SUNPHARMA", "SBIN"])  # fmt: skip

    for plan in made["data"]["plans"]:
        worth = _worth(data, plan)
        assert all(w <= 30000 for s, w in worth.items() if s != "cash"), worth


def test_within_the_limits_it_says_so_and_orders_nothing(db, me, web) -> None:
    data = market()
    saved(db, web, me, data=data, holdings=SPREAD, limits=[{"what": "one_holding", "most": 50}])

    made = _plan(db, web, me, "build", data, portfolio="Main")

    assert made["headline"].startswith("You are inside your limits.")
    assert made["data"]["inside_now"] is True
    assert made["data"]["plans"][0]["orders"] == []


def test_now_shows_only_what_is_owned_and_not_the_new_money(db, me, web) -> None:
    data = market()
    saved(db, web, me, data=data, holdings=SPREAD, cash=10000)
    held = _plan(db, web, me, "build", data, portfolio="Main", goal="even")

    made = _plan(db, web, me, "build", data, portfolio="Main", goal="even", new_money=200000)

    def now(answer: dict) -> dict:
        table = next(t for t in answer["tables"] if t["title"] == "Shares of the money")
        return {r[0]: r[1] for r in table["rows"]}

    def value(answer: dict) -> float:
        return next(f["value"] for f in answer["facts"] if f["label"] == "Value today")

    assert now(made) == now(held) and value(made) == value(held)


def test_to_hold_cash_every_share_gives_a_little_and_none_is_sold_out(db, me, web) -> None:
    data = market()
    saved(db, web, me, data=data, holdings=SPREAD)

    made = _plan(db, web, me, "rebalance", data, portfolio="Main",
                 targets=[{"what": "cash", "percent": 10}])  # fmt: skip

    first = made["data"]["plans"][0]
    left = {r["symbol"]: D(r["quantity"]) for r in first["draft"]["rows"]}
    for row in SPREAD:
        assert left[row["symbol"]] >= D("0.8") * row["quantity"], (row["symbol"], left)
    worth = _worth(data, first)
    assert 9 <= 100 * worth["cash"] / sum(worth.values()) <= 11


# What I own speaks of the person's own limit, not of a general mark.


def test_a_saved_limit_for_one_share_replaces_the_usual_mark(db, me, web) -> None:
    data = market()
    saved(db, web, me, data=data, holdings=SPREAD)

    def seen() -> dict:
        run = run_capability(db, me, "portfolio.health", {"portfolio": "Main"}, data=data)
        return run["result"]["payload"]["data"]

    usual = [c["limit"]["what"] for c in seen()["limits"]]
    assert "one_holding" in usual, "with nothing saved the usual mark stands"
    _done(db, web, me, "risk.set_limits", {"account": 800000, "most_position": 20})

    found = seen()

    assert "one_holding" not in [c["limit"]["what"] for c in found["limits"]]
    assert found["account_limit"] == {"state": "kept", "above": []}


# "Change what I own" shows what is owned, and saving it unchanged loses nothing.


def _newest(db, me) -> dict:
    with db.space(me.tenant_id) as conn:
        return store.newest(conn, "Main")["content"]


def test_the_boxes_of_a_save_hold_what_is_owned(asha, me, db, web) -> None:
    saved(
        db, web, me, holdings=HELD, cash=20000, limits=[{"what": "one_holding", "most": 70}],
        targets=[{"what": "cash", "percent": 10}],
        trades=[{"day": "2025-05-02", "side": "buy", "symbol": "INFY", "quantity": 40,
                 "price": 1200}],
        income=[{"day": "2025-06-10", "symbol": "INFY", "amount": 900}],
    )  # fmt: skip
    before = _newest(db, me)

    mine = _form(asha, "portfolio.save")["mine"]

    assert mine["name"] == "Main" and mine["cash"] == "20000"
    assert "HDFCBANK | 60 | 700" in mine["holdings"] and "1500" not in mine["holdings"]
    again = forms.read(get("portfolio.save"), mine)
    _done(db, web, me, "portfolio.save", again)
    after = _newest(db, me)
    for part in ("rows", "cash", "limits", "targets", "trades", "income"):
        assert after[part] == before[part], part


def test_a_save_stays_empty_where_the_boxes_could_not_hold_it_all(asha, me, db, web) -> None:
    """A price of the person's own has its day, and a box would give it today's."""
    fund = {"name": "Made-up Fund", "quantity": 10, "price": 100, "kind": "fund"}
    saved(db, web, me, holdings=[*HELD, fund])

    assert _form(asha, "portfolio.save")["mine"] == {}


def test_sell_now_or_wait_starts_from_what_is_owned(asha, me, db, web) -> None:
    saved(db, web, me, holdings=HELD)

    form = _form(asha, "tax.if_i_sell")
    mine = form["mine"]

    # The day it was bought is not saved, so the sentence asks for it.
    assert next(f["must"] for f in form["fields"] if f["path"] == "bought")
    assert (mine["symbol"], mine["quantity"], mine["paid"]) == ("INFY", "40", "1200")
    assert mine["bought"] == mine["price"] == ""


def test_what_no_model_may_see_is_not_averaged_into_a_box(monkeypatch) -> None:
    row = {"symbol": "INFY", "quantity": "10"}
    free = {"content": {"rows": [{**row, "average_cost": "1000"}]}}
    kept = {"content": {"rows": [{**row, "average_cost": "3000"}],
                        "sources": [{"rights": {"ai_process": False}}]}}  # fmt: skip
    monkeypatch.setattr(mine.portfolios, "current", lambda conn: [free, kept])

    assert mine._average(None, "INFY") == "1000"
