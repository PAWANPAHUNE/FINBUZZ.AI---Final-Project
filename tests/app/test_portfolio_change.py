"""Preview, drift, regular money, allocation by rule and a review of the risk."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.core.db import Database
from finbuzz.services.portfolio.change import dates_of

from .portfolio_help import answer, facts, market, payload, saved, table
from .service_help import run_capability
from .test_risk_gate import not_corrected

HELD = [{"symbol": "INFY", "quantity": 20, "average_cost": 1000},
        {"symbol": "HDFCBANK", "quantity": 30, "average_cost": 1000}]  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _run(db, founder, name: str, data, **given) -> dict:
    run = run_capability(db, founder, f"portfolio.{name}", given, data=data)
    assert run["status"] == "done", run["reason"]
    return run


def _price(data, symbol: str) -> D:
    return D(str(data.bars(symbol, date.today() - timedelta(20), adjusted=False).last.close))


def test_preview_lists_the_way_from_what_is_held_to_the_plan(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000)
    limits = [{"what": "group", "name": "banks", "most": 20}]
    built = _run(db, founder, "build", data, shares=["ITC", "SUNPHARMA"], limits=limits)
    run = run_capability(db, founder, "portfolio.save_plan", {"run": str(built["id"])}, data=data)
    answer(db, web, founder, run, data=data)

    seen = _run(db, founder, "preview", data, plan="Plan")

    plan = payload(built)["data"]["plans"][0]
    wanted = {(o["symbol"], o["side"], int(o["quantity"])) for o in plan["orders"]}
    assert {(r[0], r[1], int(r[2])) for r in table(seen, "Orders")} == wanted
    assert D(str(facts(seen)["Cash after it"])) == round(D(plan["draft"]["cash"]), 2)
    assert "Nothing was ordered" in " ".join(payload(seen)["notes"])
    # Sales come first, so that their money is there.
    sides = [r[1] for r in table(seen, "Orders")]
    assert sides == sorted(sides, reverse=True)


def test_preview_says_when_the_money_is_not_enough(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=100)
    saved(db, web, founder, "Dream", data=data, holdings=[{"symbol": "INFY", "quantity": 500}])
    seen = _run(db, founder, "preview", data, plan="Dream")
    checks = {r[0]: r[1] for r in table(seen, "Before you order")}
    assert checks["Money for all of it"] == "no"


TARGETS = [{"what": "symbol", "name": "INFY", "percent": 50},
           {"what": "symbol", "name": "HDFCBANK", "percent": 40},
           {"what": "cash", "percent": 10}]  # fmt: skip


def test_drift_beyond_the_band_brings_a_plan(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000, targets=TARGETS)
    seen = _run(db, founder, "rebalance", data, band=2)
    infy, bank = 20 * _price(data, "INFY"), 30 * _price(data, "HDFCBANK")
    rows = {r[0]: r for r in table(seen, "Drift")}
    share = 100 * infy / (infy + bank + 20000)
    assert float(rows["INFY"][2]) == pytest.approx(float(share), abs=0.01)
    after = payload(seen)["data"]["plans"][0]["shares"]
    assert abs(float(after["INFY"]) - 50) < abs(float(share) - 50)


def test_inside_the_band_nothing_is_proposed(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000, targets=TARGETS)
    seen = _run(db, founder, "rebalance", data, band=60)
    assert "plans" not in payload(seen)["data"] and "inside" in payload(seen)["headline"]


def test_drift_of_a_group_with_a_fund_is_not_known(db, founder, web) -> None:
    held = [*HELD, {"symbol": "MIXETF", "quantity": 100}]
    targets = [{"what": "group", "name": "banks", "percent": 50}]
    data = market()
    saved(db, web, founder, data=data, holdings=held, targets=targets)
    seen = _run(db, founder, "rebalance", data, band=60)
    assert table(seen, "Drift")[0][4] == "not verified" and seen["result"]["status"] == "partial"


def test_new_money_only_buys(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=TARGETS[:2])
    seen = _run(db, founder, "contribute", data, amount=30000, times=3)
    for plan in payload(seen)["data"]["plans"]:
        assert {o["side"] for o in plan["orders"]} == {"buy"}
        assert D(plan["turnover"]) + D(plan["charges"]) <= 30000
    assert len(table(seen, "Dates")) == 3


def test_dates_stay_on_the_day_of_the_month() -> None:
    assert dates_of(date(2026, 1, 31), "month", 3) == [
        date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)
    ]  # fmt: skip
    assert dates_of(date(2026, 11, 30), "quarter", 2)[1] == date(2027, 2, 28)


@pytest.mark.parametrize(("trend", "wanted"), [(0.3, "calm"), (-0.3, "careful")])
def test_allocation_follows_the_rule_and_not_a_feeling(db, founder, web, trend, wanted) -> None:
    data = market()
    start = date.today() - timedelta(460)
    count = sum((start + timedelta(n)).weekday() < 5 for n in range(461))
    data.share("NIFTY50", start=start, days=count, price=20000, trend=trend, seed=3, kind="index")
    saved(db, web, founder, data=data, holdings=HELD, cash=5000)
    seen = _run(db, founder, "shift", data, calm=90, careful=50)
    assert facts(seen)["Market by this rule"] == wanted
    if wanted == "careful":
        plan = payload(seen)["data"]["plans"][0]
        assert float(plan["shares"]["cash"]) >= 50


def test_risk_review_shows_where_it_comes_from_and_a_calmer_mix(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=[*HELD, {"symbol": "SBIN", "quantity": 100}],
          cash=1000)  # fmt: skip
    seen = _run(db, founder, "reduce_risk", data, shares=["ITC"])
    shares = [float(r[2]) for r in table(seen, "Where the risk comes from")]
    assert sum(shares) == pytest.approx(100, abs=0.1)
    now, after = (float(facts(seen)[k]) for k in ("Volatility now", "Volatility with the plan"))
    assert after < now


def test_a_line_that_may_miss_a_split_gives_no_rule(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=5000)
    run = run_capability(db, founder, "portfolio.shift", {"calm": 90, "careful": 50},
                         data=not_corrected(data, "NIFTY50"))  # fmt: skip
    assert run["result"]["payload"] is None and "may miss a split" in run["reason"]


# What the second review found


CASH_WISH = [{"what": "cash", "percent": 30}, {"what": "symbol", "name": "INFY", "percent": 35},
             {"what": "symbol", "name": "HDFCBANK", "percent": 35}]  # fmt: skip


def _cash_share(run: dict, plan: int = 0) -> float:
    return float(payload(run)["data"]["plans"][plan]["shares"]["cash"])


@pytest.mark.parametrize("name", ["build", "rebalance", "contribute"])
def test_a_wish_for_cash_is_reached_wherever_a_plan_is_made(db, founder, web, name) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=CASH_WISH)
    more = {"build": {}, "rebalance": {"anyway": True}, "contribute": {"amount": 40000}}[name]
    seen = _run(db, founder, name, data, **more)
    assert _cash_share(seen) == pytest.approx(30, abs=3)


def test_less_risk_leaves_the_wished_cash(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=CASH_WISH)
    seen = _run(db, founder, "reduce_risk", data)
    assert 20 < _cash_share(seen) <= 31.01


def test_a_wish_for_cash_gives_way_to_a_limit(db, founder, web) -> None:
    """At most 40% invested and 30% wished cash: the limit wins, and nothing clashes."""
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, targets=CASH_WISH,
          limits=[{"what": "all_holdings", "most": 40}])  # fmt: skip
    seen = _run(db, founder, "build", data)
    assert not payload(seen)["data"].get("clash") and _cash_share(seen) >= 60


@pytest.mark.parametrize("cash", [0, 20000, 500000])
def test_the_rule_only_sells_and_keeps_every_saved_limit(db, founder, web, cash) -> None:
    data = market()
    limits = [{"what": "all_holdings", "most": 50}, {"what": "group", "name": "banks", "most": 30}]
    saved(db, web, founder, data=data, holdings=HELD, cash=cash, limits=limits)
    seen = _run(db, founder, "shift", data, calm=90, careful=90)
    (plan, *_) = payload(seen)["data"]["plans"]
    assert {c["label"]: c["status"] for c in plan["limits"]} == {
        "everything but cash: at most 50%": "ok", "banks: at most 30%": "ok",
        "everything but cash: at most 90%": "ok",
    }  # fmt: skip
    assert _cash_share(seen) >= 50 and {o["side"] for o in plan["orders"]} <= {"sell"}


def test_a_saved_least_that_the_rule_breaks_is_named(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=1000,
          limits=[{"what": "all_holdings", "least": 80}])  # fmt: skip
    seen = _run(db, founder, "shift", data, calm=60, careful=60)
    assert (
        "at least 80%" in payload(seen)["headline"] and "at most 60%" in payload(seen)["headline"]
    )


def _checks(run: dict) -> dict:
    return {r[0]: r[1:] for r in table(run, "Before you order")}


def test_preview_tests_the_limits_of_the_holdings_too(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=100000,
          limits=[{"what": "symbol", "name": "INFY", "most": 5}])  # fmt: skip
    saved(db, web, founder, "Plan", data=data, holdings=HELD)
    fine, why = _checks(_run(db, founder, "preview", data))["Limits after it"]
    assert fine == "no" and "INFY" in why


def test_preview_calls_the_money_unknown_without_the_charges(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=100000)
    saved(db, web, founder, "Plan", data=data, holdings=[{**HELD[0], "quantity": 21}, HELD[1]])
    fine, why = _checks(_run(db, founder, "preview", data))["Money for all of it"]
    assert fine == "not known" and "brokerage" in why
    paid = {"flat": 20, "depository": 15}
    fine, _ = _checks(_run(db, founder, "preview", data, broker=paid))["Money for all of it"]
    assert fine == "yes"


def test_preview_uses_the_prices_of_today_and_not_of_the_plan(db, founder, web) -> None:
    """The prices moved between the proposal and the yes: the money no longer reaches."""
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=20000)
    built = _run(db, founder, "build", data, shares=["ITC"], goal="even",
                 limits=[{"what": "one_holding", "most": 60}])  # fmt: skip
    ask = run_capability(db, founder, "portfolio.save_plan", {"run": str(built["id"])}, data=data)
    dearer = market()
    for symbol in ("INFY", "HDFCBANK", "ITC"):
        rows = dearer._rows["IN", symbol]
        last = rows[-1]
        times = 1.6 if symbol == "ITC" else 1
        rows[-1] = last.model_copy(update={k: getattr(last, k) * times
                                           for k in ("open", "high", "low", "close")})  # fmt: skip
    done = answer(db, web, founder, ask, data=dearer)
    plan = payload(built)["data"]["plans"][0]
    assert D(facts(done)["Cash"]) == D(plan["draft"]["cash"])

    seen = _run(db, founder, "preview", dearer)

    bought = next(o for o in plan["orders"] if o["symbol"] == "ITC")
    paid = next(r for r in table(seen, "Orders") if r[0] == "ITC")
    assert D(str(paid[3])) > D(str(bought["price"])) * D("1.5")
    assert _checks(seen)["Money for all of it"][0] == "no"
