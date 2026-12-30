"""The loss stop. The first limits are upstream's: 2% a day, 5% a week, 8% a month, two in a row."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from pydantic import ValidationError

from finbuzz.data.contracts import Bar
from finbuzz.services import saving
from finbuzz.services.risk import breaker, limits, switch
from finbuzz.services.risk.breaker import Closed, Trip, broken, is_over, lost
from finbuzz.services.risk.limits import RiskLimits
from finbuzz.services.theses import store

from .fake_data import FakeData, weekdays
from .service_help import go_on, run_capability

# A Wednesday in the middle of a month.
TODAY = date(2026, 3, 11)
MON, TUE = date(2026, 3, 9), date(2026, 3, 10)
OWN = RiskLimits(account=100000)


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    for module in (saving, breaker):
        monkeypatch.setattr(module, "local_day", lambda market, at=None: TODAY)


def key() -> str:
    return uuid4().hex


def clock(hour: int, day: date = TODAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=saving.ZONES["IN"])


def flat() -> FakeData:
    """UPCO stood at 100 all the time, so a sale changes the account by its result only."""
    return held([100] * 8)


def trade(conn, end, net=None, quantity=100, entry=100, start=MON, symbol="UPCO", at=None) -> dict:
    """One trade with this result, or one that is still open when `net` is None."""
    row = store.create(conn, store.Idea(symbol=symbol, statement=key()), key(), start)
    bought = store.Deal(quantity=quantity, price=entry, day=start)
    row = store.open_position(conn, row["id"], key(), bought, TODAY)
    if net is None:
        return row
    price = Decimal(entry) + Decimal(net) / quantity
    return store.reduce(
        conn, row["id"], key(), store.Deal(quantity=quantity, price=price, day=end, at=at), TODAY
    )


@pytest.fixture
def space(db, founder):
    def use(*trades, own=OWN):
        with db.space(founder.tenant_id) as conn:
            limits._put(conn, key(), own)
            return [trade(conn, *t) if isinstance(t, tuple) else trade(conn, **t) for t in trades]

    return use


def judge(db, founder, data=None, **given) -> dict:
    run = run_capability(db, founder, "risk.loss_stop", given, data=data or flat())
    assert run["result"]["payload"], run["reason"]
    return run["result"]["payload"]["data"]


# The rules alone


@pytest.mark.parametrize(
    ("sales", "rules"),
    [
        ([(TODAY, -1999.99)], []),
        ([(TODAY, -2000)], ["daily_loss"]),
        ([(MON, -3000), (TODAY, -1999)], []),
        ([(MON, -3000), (TUE, 1), (TODAY, -2001)], ["daily_loss", "weekly_loss"]),
        ([(date(2026, 3, 2), -4500), (MON, -3500)], ["monthly_loss"]),
        ([(date(2026, 2, 27), -9000)], []),
    ],
)
def test_limits_by_day_week_and_month(sales, rules) -> None:
    rows = [Closed(d, n) for d, n in sales]
    own = OWN.model_copy(update={"losing_streak": 9})
    found = {
        p: lost(sum(r.net for r in rows if start <= r.day), 0)
        for p, start in breaker.starts(TODAY, TODAY).items()
    }
    assert [t.rule for t in broken(own, TODAY, TODAY, found, rows)] == rules


@pytest.mark.parametrize("percent", [0.1, 0.3, 0.7, 1.1, 2.2, 3.3])
def test_a_loss_exactly_at_the_limit_stops(percent) -> None:
    """In binary fractions 1.1% of 1,00,000 is a little more than 1,100."""
    limits = RiskLimits(account=100000, daily_loss=percent, weekly_loss=50, monthly_loss=50)
    exact = round(1000 * percent, 2)
    for loss, count in ((exact, 1), (exact - 0.01, 0)):
        found = breaker.broken(limits, TODAY, TODAY, {"day": loss, "week": 0, "month": 0}, [])
        assert len(found) == count


def test_break_even_ends_a_row_of_losses() -> None:
    rows = [Closed(MON, -1), Closed(TUE, 0), Closed(TODAY, -1)]
    assert breaker.losing_row(rows) == 1
    [trip] = broken(OWN, TODAY, TODAY, {}, [*rows, Closed(TODAY, -5)])
    assert trip.rule == "losing_streak" and trip.observed == 2


def test_gains_on_paper_never_hide_a_loss_nor_the_other_way() -> None:
    assert lost(-2000, 5000) == 2000 and lost(5000, -2000) == 2000
    assert lost(-1000, -1500) == 2500 and lost(10, 10) == 0 and lost(2000, 0, -3000) == 3000


def test_a_stop_ends_only_when_a_new_session_week_or_month_has_begun() -> None:
    friday, sunday, monday = date(2026, 3, 6), date(2026, 3, 8), MON
    sessions = [friday, monday, TUE]
    daily, weekly = Trip("daily_loss", friday, 1, 1), Trip("weekly_loss", friday, 1, 1)
    assert not is_over(daily, sunday, sessions) and is_over(daily, monday, sessions)
    assert not is_over(weekly, sunday, sessions) and is_over(weekly, monday, sessions)
    monthly = Trip("monthly_loss", friday, 1, 1)
    assert not is_over(monthly, date(2026, 3, 31), weekdays(friday, 60))
    assert is_over(monthly, date(2026, 4, 1), weekdays(friday, 60))
    row = Trip("losing_streak", friday, 2, 2, 1)
    assert not is_over(row, monday, sessions) and is_over(row, TUE, sessions)
    # Without a calendar nothing is released.
    assert not is_over(daily, TUE, [])


# With the journal


def test_an_empty_journal_needs_a_look_and_missing_limits_are_said(db, founder, space) -> None:
    run = run_capability(db, founder, "risk.loss_stop", {}, data=FakeData(today=TODAY))
    assert run["reason"] == "save your risk limits first"
    space()
    made = judge(db, founder)
    assert made["decision"] == "REVIEW_REQUIRED" and made["allowed"] is False


def test_a_small_loss_is_allowed_and_a_large_one_stops_the_day(db, founder, space) -> None:
    space((TODAY, -500))
    assert judge(db, founder)["decision"] == "TRADING_ALLOWED"
    space((TODAY, -1500))
    made = judge(db, founder)
    assert made["decision"] == "HALTED" and made["losses"]["day"] == 2000


def test_a_stop_stays_when_the_limits_are_raised_or_a_gain_follows(
    db, founder, space, monkeypatch
) -> None:
    def at(net, hour) -> dict:
        return {"end": TODAY, "net": net, "at": clock(hour)}

    space(at(-1000, 10), at(1000, 11))
    assert judge(db, founder)["decision"] == "TRADING_ALLOWED"
    space(at(-2500, 12))
    assert judge(db, founder)["decision"] == "HALTED"
    space(at(9000, 13), own=OWN.model_copy(update={"daily_loss": Decimal(50)}))
    assert judge(db, founder)["decision"] == "HALTED"

    monkeypatch.setattr(breaker, "local_day", lambda market: TODAY + timedelta(1))
    later = held([100] * 9, TODAY + timedelta(1))
    assert judge(db, founder, later)["decision"] == "TRADING_ALLOWED"


def test_a_row_of_losses_pauses(db, founder, space) -> None:
    space((TUE, -10), (TODAY, -10))
    made = judge(db, founder)
    assert made["decision"] == "COOLDOWN" and made["row"] == 2


def held(closes, today=TODAY) -> FakeData:
    fake = FakeData(today=today)
    days = weekdays(date(2026, 3, 2), len(closes))
    fake.bars_of("UPCO", [Bar(day=d, open=c, high=c, low=c, close=c, volume=1)
                          for d, c in zip(days, closes, strict=True)])  # fmt: skip
    return fake


def test_a_fall_of_what_is_held_counts_from_the_start_of_each_period(db, founder, space) -> None:
    space({"end": None, "start": date(2026, 3, 4)})
    # 2 Mar to 11 Mar: bought at 100 on the 4th, 98 last Friday, 95 yesterday, 74 today.
    made = judge(db, founder, held([100, 100, 100, 99, 98, 97, 95, 74]))
    assert made["losses"] == {"day": 2100, "week": 2400, "month": 2600}
    assert made["decision"] == "HALTED"


def test_a_position_without_a_price_asks_for_it_and_never_allows(db, founder, space) -> None:
    space({"end": None})
    made = judge(db, founder, FakeData(today=TODAY))
    assert made["decision"] == "REVIEW_REQUIRED" and "UPCO" in made["reasons"][0]
    assert made["active"] == []
    # What nobody can work out is shown as not known, never as zero.
    assert made["losses"] == {"day": None, "week": None, "month": None}
    # A typed value cannot be checked without prices, so it asks for a look and never allows.
    typed = {"day": 0, "week": 0, "month": 0}
    made = judge(db, founder, FakeData(today=TODAY), open_change=typed)
    assert made["decision"] == "REVIEW_REQUIRED" and "UPCO" in made["reasons"][0]
    typed = {"day": -2100, "week": -2100, "month": -2100}
    made = judge(db, founder, FakeData(today=TODAY), open_change=typed)
    assert made["decision"] == "HALTED"


def test_a_typed_change_never_hides_a_fall_in_the_prices(db, founder, space) -> None:
    space({"end": None, "start": date(2026, 3, 4)})
    typed = {"day": 0, "week": 0, "month": 0}
    made = judge(db, founder, held([100, 100, 100, 99, 98, 97, 95, 60]), open_change=typed)
    assert made["decision"] == "HALTED" and made["losses"]["day"] == 3500


@pytest.mark.parametrize("close", [float("nan"), float("inf")])
def test_a_bar_has_a_number_for_a_price(close) -> None:
    with pytest.raises(ValidationError):
        Bar(day=TODAY, open=1, high=1, low=1, close=close, volume=1)


@pytest.mark.parametrize("close", [0, -5, float("nan"), float("inf")])
def test_a_price_that_is_no_price_counts_as_missing(db, founder, space, close) -> None:
    # Even when a source gets one past that check.
    space({"end": None, "start": date(2026, 3, 4)})
    fake = held([100] * 8)
    bad = Bar.model_construct(day=TODAY, open=1, high=1, low=1, close=close, volume=1)
    rows = fake._rows["IN", "UPCO"]
    real = fake.many_bars

    def many(names, *args, **more):
        found, gaps = real(names, *args, **more)
        return {s: b.model_copy(update={"rows": (*rows[:-1], bad)}) for s, b in found.items()}, gaps

    fake.many_bars = many
    made = judge(db, founder, fake)
    assert made["decision"] == "REVIEW_REQUIRED" and "UPCO" in made["reasons"][0]
    assert made["losses"]["day"] is None


def test_what_was_sold_today_counts_from_yesterdays_close(db, founder, space) -> None:
    # Bought at 100, 150 yesterday, sold at 120 today: a gain on the trade, a loss of 3,000 today.
    space({"end": TODAY, "net": 2000, "start": date(2026, 3, 4)})
    made = judge(db, founder, held([100, 100, 100, 110, 120, 130, 150, 120]))
    assert made["losses"]["day"] == 3000 and made["decision"] == "HALTED"
    assert made["losses"]["week"] == 0 and made["active"][0]["rule"] == "daily_loss"


def test_a_sale_whose_price_of_yesterday_is_not_known_needs_a_look(db, founder, space) -> None:
    space((TODAY, 100))
    made = judge(db, founder, FakeData(today=TODAY))
    assert made["decision"] == "REVIEW_REQUIRED" and made["losses"]["day"] is None
    assert "UPCO" in made["reasons"][0]


def test_a_trade_of_one_day_needs_no_price(db, founder, space) -> None:
    space({"end": TODAY, "net": -500, "start": TODAY})
    made = judge(db, founder, FakeData(today=TODAY))
    assert made["decision"] == "TRADING_ALLOWED" and made["losses"]["day"] == 500


def test_losses_in_a_row_follow_the_time_of_the_sale_not_of_the_typing(db, founder, space) -> None:
    space(*({"end": TODAY, "net": n, "at": clock(h)} for n, h in ((-10, 14), (-10, 15), (5, 10))))
    made = judge(db, founder)
    assert made["decision"] == "COOLDOWN" and made["row"] == 2


def test_an_unknown_order_within_a_day_needs_a_look_and_is_not_kept(db, founder, space) -> None:
    space((TODAY, -10), (TODAY, -10), (TODAY, 5))
    made = judge(db, founder)
    assert made["decision"] == "REVIEW_REQUIRED" and made["active"] == []
    assert "times" in made["reasons"][0]


def crash_after_first_look(monkeypatch, db, founder, capability, given, data):
    """Starts a run that dies just before its answer is saved."""
    from finbuzz.harness.engine import advance
    from finbuzz.services import run as service_run
    from finbuzz.services.registry import get

    real, first = breaker._journal, [True]

    def dies(*args):
        if first:
            first.pop()
            raise SystemExit("the computer stops")
        return real(*args)

    monkeypatch.setattr(breaker, "_journal", dies)
    run_id = service_run.start(db, founder, capability, given)

    def work(run):
        made = service_run.perform(run, get(run.row["ref"]), data)
        run.update(result=made.model_dump(mode="json"))

    with pytest.raises(SystemExit):
        advance(db, founder.tenant_id, run_id, {}, work, sleep=lambda _: None)
    return run_id


def test_a_run_that_goes_on_looks_again(db, founder, space, monkeypatch) -> None:
    space((TODAY, 100))
    run_id = crash_after_first_look(monkeypatch, db, founder, "risk.loss_stop", {}, flat())
    space((TODAY, -5000))
    made = go_on(db, founder, run_id, data=flat())["result"]["payload"]["data"]
    assert made["decision"] == "HALTED" and made["losses"]["day"] >= 4900


# Limits, sales and corrections


def change(db, founder, name, given, data=None) -> dict:
    return run_capability(db, founder, name, given, data=data or flat())


def test_raised_limits_do_not_forgive_a_loss_that_nobody_looked_at(db, founder, space) -> None:
    space((TODAY, -2500))
    wide = {"account": 100000, "daily_loss": 50, "weekly_loss": 60, "monthly_loss": 70}
    run = change(db, founder, "risk.set_limits", wide)
    assert run["result"]["payload"] is None and "daily loss limit broken" in run["reason"]
    made = judge(db, founder)
    assert made["decision"] == "HALTED" and made["active"][0]["threshold"] == 2000


def test_limits_are_not_widened_while_the_losses_are_not_known(db, founder, space) -> None:
    space({"end": None})
    none = FakeData(today=TODAY)
    run = change(db, founder, "risk.set_limits", {"account": 200000}, none)
    assert run["result"]["payload"] is None and "looser" in run["reason"]
    # Tighter limits are always taken.
    tight = {"account": 100000, "daily_loss": 1}
    assert change(db, founder, "risk.set_limits", tight, none)["result"]["payload"]


def test_a_sale_keeps_the_stop_at_once(db, founder, space) -> None:
    [row] = space({"end": None})
    given = {"idea": str(row["id"]), "deal": {"quantity": 100, "price": 75, "day": str(TODAY)}}
    # Without any price data: the sale itself is enough.
    assert change(db, founder, "journal.exit", given, FakeData(today=TODAY))["result"]["payload"]
    with db.space(founder.tenant_id) as conn:
        rules = {r["rule"] for r in conn.execute("SELECT rule FROM risk_trips").fetchall()}
    assert rules == {"daily_loss"}


def correct(db, founder, row, right, data=None) -> dict:
    with db.space(founder.tenant_id) as conn:
        entry = [e for e in store.history(conn, row["id"]) if e["quantity"]][-1]["id"]
    given = {"idea": str(row["id"]), "entry": entry, "right": right, "reason": "Typo"}
    run = change(db, founder, "journal.correct", given, data)
    assert run["result"]["payload"], run["reason"]
    return run


def test_only_a_correction_lifts_a_stop_that_rested_on_a_wrong_entry(db, founder, space) -> None:
    [row] = space((TODAY, -9000))
    assert judge(db, founder)["decision"] == "HALTED"
    correct(db, founder, row, {"price": 101})
    made = judge(db, founder)
    assert made["decision"] == "TRADING_ALLOWED" and made["active"] == []
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM risk_trips").fetchone()["n"] == 3
        lifts = conn.execute(
            "SELECT e.replaces, e.price FROM risk_lifts l JOIN thesis_events e "
            "ON e.id = l.correction_id"
        ).fetchall()
    assert len(lifts) == 3 and lifts[0]["replaces"] and lifts[0]["price"] == 101
    # A real loss of the same day stops again, and that one stays.
    space((TODAY, -2600))
    assert judge(db, founder)["decision"] == "HALTED"
    space({"end": TODAY, "net": 9000, "at": clock(15)})
    assert judge(db, founder)["decision"] == "HALTED"


def test_a_correction_does_not_lift_a_stop_that_would_stand_anyway(db, founder, space) -> None:
    space((TODAY, -2100))
    [row] = space((TODAY, -50))
    assert judge(db, founder)["decision"] == "HALTED"
    space({"end": TODAY, "net": 5000, "at": clock(15)})  # a later gain is no correction
    correct(db, founder, row, {"price": 101})
    assert judge(db, founder)["decision"] == "HALTED"


def test_a_correction_that_shows_a_larger_loss_stops_at_once(db, founder, space) -> None:
    [row] = space((TODAY, 500))
    assert judge(db, founder)["decision"] == "TRADING_ALLOWED"
    correct(db, founder, row, {"price": 50}, FakeData(today=TODAY))
    with db.space(founder.tenant_id) as conn:
        assert conn.execute("SELECT count(*) AS n FROM risk_trips").fetchone()["n"] >= 1
    assert judge(db, founder)["decision"] == "HALTED"


def test_a_program_cannot_lift_a_stop_without_a_correction(db, founder, space) -> None:
    [row] = space((TODAY, -9000))
    judge(db, founder)
    with db.space(founder.tenant_id) as conn:
        entry = store.history(conn, row["id"])[-1]["id"]
        trip = conn.execute("SELECT id FROM risk_trips LIMIT 1").fetchone()["id"]
    with pytest.raises(psycopg.errors.RaiseException), db.space(founder.tenant_id) as conn:
        conn.execute(
            "INSERT INTO risk_lifts (tenant_id, trip_id, correction_id, observed) "
            "VALUES (current_tenant(), %s, %s, 0)", (trip, entry),
        )  # fmt: skip


def test_a_slip_in_a_typed_value_stops_now_but_not_for_the_month(db, founder, space) -> None:
    space((TODAY, 100))
    slip = {"day": -100, "week": -100, "month": -90000}
    made = judge(db, founder, open_change=slip)
    assert made["decision"] == "HALTED" and made["active"][0]["rule"] == "monthly_loss"
    assert judge(db, founder)["decision"] == "TRADING_ALLOWED"


def test_a_split_that_is_not_recorded_is_no_loss_and_leaves_no_stop(db, founder, space) -> None:
    [row] = space({"end": None, "start": date(2026, 3, 4)})
    with db.space(founder.tenant_id) as conn:
        more = store.Deal(quantity=100, price=100, day=MON)
        store.add(conn, row["id"], key(), more, TODAY)
    fake = held([100] * 8)
    fake.split("UPCO", TUE, 2)
    made = judge(db, founder, fake)
    assert made["decision"] == "REVIEW_REQUIRED" and "split or bonus of UPCO" in made["reasons"][0]
    assert made["active"] == []

    with db.space(founder.tenant_id) as conn:
        store.split(conn, row["id"], key(), TUE, Decimal(2), TODAY)
    made = judge(db, founder, fake)
    assert made["decision"] == "TRADING_ALLOWED" and made["losses"]["month"] == 0


def test_yesterdays_prices_are_said_and_never_count_as_today(db, founder, space) -> None:
    space({"end": None, "start": date(2026, 3, 4)})
    run = run_capability(
        db, founder, "risk.loss_stop", {}, data=held([100, 100, 100, 99, 98, 97, 74])
    )
    payload = run["result"]["payload"]
    assert payload["data"]["losses"]["day"] is None and payload["data"]["at_least"]["week"] == 2400
    # A fall of today that nobody can see yet is no permission to trade.
    assert payload["data"]["decision"] == "REVIEW_REQUIRED"
    assert payload["data"]["allowed"] is False and run["result"]["status"] == "partial"
    behind = held([100, 100, 100, 99, 98, 97, 74])
    # What you type now fills the gap, but a loss that the prices do show still counts.
    typed = {"day": 0, "week": -2400, "month": -2600}
    assert judge(db, founder, behind, open_change=typed)["decision"] == "TRADING_ALLOWED"
    typed = {"day": -2100, "week": -2400, "month": -2600}
    assert judge(db, founder, behind, open_change=typed)["decision"] == "HALTED"
    made = judge(db, founder, behind, open_change={"day": 0, "week": 0, "month": 0})
    assert made["losses"]["week"] == 2400


def test_the_kill_switch_halts(db, founder, space) -> None:
    space((TODAY, 100))
    with db.space(founder.tenant_id) as conn:
        switch.stop(conn, "Holiday", "k")
    made = judge(db, founder)
    assert made["decision"] == "HALTED" and "Holiday" in made["reasons"][0]


def test_a_trial_saves_nothing(db, founder, space) -> None:
    space((TODAY, 100))
    given = {"limits": {"account": 100000}, "on": str(TODAY),
             "trades": [{"day": str(TODAY), "net": -2100}]}  # fmt: skip
    run = run_capability(db, founder, "risk.try_loss_stop", given)
    assert run["result"]["payload"]["data"]["decision"] == "HALTED"
    assert judge(db, founder)["decision"] == "TRADING_ALLOWED"
