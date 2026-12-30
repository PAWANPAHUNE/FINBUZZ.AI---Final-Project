"""Answers that were found wrong, empty or of no use when a made-up person used every feature on
30 December 2026. Nothing here is real."""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.core.db import Database
from finbuzz.data import order
from finbuzz.data.contracts import Listed
from finbuzz.files import store
from finbuzz.services.options import common
from finbuzz.services.registry import all_capabilities
from finbuzz.services.saving import local_day

from . import file_samples as make
from .fake_data import FakeData, weekdays
from .portfolio_help import ISIN, facts, market, payload, saved, table
from .service_help import run_capability

HELD = [{"symbol": s, "quantity": q, "average_cost": 1000} for s, q in
        (("INFY", 20), ("HDFCBANK", 15), ("SBIN", 30), ("ITC", 60), ("SUNPHARMA", 15))]  # fmt: skip


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _run(db, founder, name: str, data, **given) -> dict:
    run = run_capability(db, founder, name, given, data=data)
    assert run["status"] == "done", run["reason"]
    return run


def _undated(db, web, founder, settings, data, **more) -> None:
    """Saved from a statement that does not say of which day it is."""
    store.use(settings.finbuzz_data_dir)
    rows = [["Symbol", "ISIN", "Quantity", "Average Price"],
            *([h["symbol"], ISIN[h["symbol"]], h["quantity"], 1000] for h in HELD)]  # fmt: skip
    kept = store.save(db, founder, "made-up.csv", make.csv(rows))
    saved(db, web, founder, data=data, file=str(kept.id), **more)


def test_monthly_money_leaves_the_saved_cash_alone(db, founder, web) -> None:
    """25,000 a month is 25,000, and not also the 50,000 that lie there already."""
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=50000)
    seen = _run(db, founder, "portfolio.contribute", data, amount=25000)
    for plan in payload(seen)["data"]["plans"]:
        assert 0 < D(plan["turnover"]) + D(plan["charges"]) <= 25000
    assert facts(seen)["Cash after it"] and D(facts(seen)["Cash after it"]) >= 50000
    assert "₹50,000" in " ".join(payload(seen)["notes"])


def test_monthly_money_and_saved_cash_go_to_wished_shares(db, founder, web) -> None:
    """Who wishes a part of cash says with it what the saved cash is for."""
    data = market()
    wished = [{"what": "symbol", "name": "INFY", "percent": 95}, {"what": "cash", "percent": 5}]
    saved(db, web, founder, data=data, holdings=HELD, cash=50000, targets=wished)
    seen = _run(db, founder, "portfolio.contribute", data, amount=25000)
    assert D(payload(seen)["data"]["plans"][0]["turnover"]) > 25000


def test_an_undated_statement_is_not_said_to_be_counted_on_a_day(
    db, founder, web, settings
) -> None:
    data = market()
    _undated(db, web, founder, settings, data, cash=10000)
    used = facts(_run(db, founder, "portfolio.health", data))["Saved portfolio used"]
    assert "counted on" not in used and "does not say of which day" in used
    accounts = _run(db, founder, "portfolio.accounts", data)
    assert {r[-1] for r in table(accounts, "Accounts")} == {"not stated"}
    assert payload(accounts)["headline"].startswith("1 portfolio with 5 securities is worth")
    shown = _run(db, founder, "portfolio.show", data, portfolio="Main")
    assert table(shown, "Versions")[0][3] == "not stated"


def test_every_holding_was_checked_when_only_the_day_is_not_known(
    db, founder, web, settings
) -> None:
    data = market()
    _undated(db, web, founder, settings, data, cash=900000)
    said = payload(_run(db, founder, "risk.exposure", data, portfolio="Main"))["headline"]
    assert said.startswith("No limit is broken") and "could be checked" not in said


def test_shares_that_agree_are_said_to_agree(db, founder, web, settings) -> None:
    data = market()
    day = date.today().replace(day=1).isoformat()
    trades = [{"symbol": h["symbol"], "side": "buy", "quantity": h["quantity"], "price": 1000,
               "day": day} for h in HELD]  # fmt: skip
    _undated(db, web, founder, settings, data, trades=trades)
    said = payload(_run(db, founder, "portfolio.reconcile", data))["headline"]
    assert said.startswith("All 5 shares agree with the trades")


def test_less_risk_shows_the_loss_it_makes_smaller_first(db, founder, web) -> None:
    data = market()
    saved(db, web, founder, data=data, holdings=HELD, cash=10000)
    seen = payload(_run(db, founder, "portfolio.reduce_risk", data))
    first, second = seen["facts"][:2]
    assert (first["label"], second["label"]) == (
        "Loss on a bad day now", "Loss on a bad day with the plan"
    )  # fmt: skip
    side = next(t["rows"] for t in seen["tables"] if t["title"] == "Side by side")
    assert D(str(second["value"])) == D(str(side[0][6]))


@pytest.mark.parametrize("today", [date(2026, 12, 30), date(2027, 1, 26), date(2028, 2, 29)])
def test_the_example_of_an_option_never_stands_on_a_contract_that_has_ended(
    monkeypatch, today
) -> None:
    monkeypatch.setattr(common, "local_day", lambda market: today)
    held = {i: c.example for i, c in all_capabilities().items() if i.startswith("options.")}
    days = {i: [date.fromisoformat(d) for d in re.findall(r"\d{4}-\d\d-\d\d", str(e))]
            for i, e in held.items()}  # fmt: skip
    assert sum(map(len, days.values())) >= 6
    assert not {i: d for i, ds in days.items() for d in ds if d < today}
    assert all(d.weekday() == 1 for i in held if i != "options.currency" for d in days[i])


def test_the_posture_is_said_in_words_and_not_in_names_of_the_code(db, founder) -> None:
    seen = payload(_run(db, founder, "risk.posture", market(), regime=80, top_risk=65, breadth=70))
    shown = str([seen["headline"], seen["facts"], seen["tables"], seen["notes"]])
    assert "new positions are allowed" in str(seen["facts"])
    assert not [w for w in ("NEW_ENTRY", "top_risk", "ftd", "'regime'") if w in shown]


def _late(monkeypatch, behind: int):
    """Two shares and the index whose newest price is `behind` trading days old."""
    today = local_day("IN")
    days = [d for d in weekdays(today - timedelta(700), 600) if d < today]
    data = FakeData(today=today)
    for seed, name in enumerate(("INFY", "HDFCBANK", "NIFTY50"), 1):
        data.share(name, start=days[0], days=len(days) - behind, price=100 * seed, trend=0.05,
                   seed=seed, kind="index" if name == "NIFTY50" else "share")  # fmt: skip
    monkeypatch.setattr(order, "over", lambda market, now: days[-1])
    return data, days


@pytest.mark.parametrize("name", ["screens.relative_strength", "charts.look"])
def test_a_source_that_is_late_gives_the_newest_day_it_has(db, founder, monkeypatch, name) -> None:
    """The market pages did; the screens and charts said that nothing can be read."""
    data, days = _late(monkeypatch, behind=2)
    given = {"symbols": ["INFY", "HDFCBANK"]} if "screens" in name else {"symbol": "INFY"}
    seen = payload(_run(db, founder, name, data, **given))
    assert f"{days[-3]:%d %b %Y}" in " ".join([seen["headline"], *seen["notes"]])
    assert any("are not there yet" in n for n in seen["notes"])
    asked = _run(db, founder, name, data, **given, on=days[-1].isoformat())
    assert asked["result"]["payload"] is None


def test_a_source_that_is_very_late_is_no_reading_of_today(db, founder, monkeypatch) -> None:
    data, _ = _late(monkeypatch, behind=9)
    run = _run(db, founder, "charts.look", data, symbol="INFY")
    assert run["result"]["payload"] is None


class _UpTo(FakeData):
    """Knows the splits up to a day, and doubts one dividend of long ago, as the engine does."""

    def actions(self, symbol, *, market="IN", known_on=None):
        found = super().actions(symbol, market=market, known_on=known_on)
        old, late = "the sources disagree about the dividend of 2024", "known up to 24 Dec 2026"
        ends = known_on is None or known_on > date(2026, 12, 24)
        return Listed(found, [old, *([late] if ends else [])], {old: date(2024, 6, 4)})


@pytest.mark.parametrize(("sold", "doubt"), [("2026-12-01", False), ("2026-12-28", True)])
def test_a_split_is_only_unsure_when_the_list_ends_before_the_last_trade(
    db, founder, sold, doubt
) -> None:
    data = _UpTo(today=date(2026, 12, 30))
    data.share("INFY", start=date(2026, 1, 1), days=250, price=100)
    trades = f"symbol,date,side,quantity,price\nINFY,2026-06-01,buy,10,100\nINFY,{sold},sell,10,120"
    said = " ".join(payload(_run(db, founder, "risk.trade_coach", data, trades=trades))["notes"])
    assert ("had a split or bonus in this time is not known" in said) is doubt
