"""Returns from dated trades, against a second way of working them out."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from finbuzz.core.db import Database
from finbuzz.finance import performance
from finbuzz.finance.performance import Deal, follow
from finbuzz.services.portfolio.returns import _falls

from .fake_data import FakeData, weekdays
from .portfolio_help import facts, payload, saved, table
from .service_help import run_capability

DAY = date(2025, 1, 6)


@pytest.fixture
def web(settings):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


def _deal(day: date, side: str, quantity, price, charges=0) -> Deal:
    return Deal(day, side, D(str(quantity)), D(str(price)), D(str(charges)))


def test_buy_and_hold_is_the_price_ratio() -> None:
    days = weekdays(DAY, 5)
    closes = dict(zip(days, [100, 110, 105, 120, 130], strict=True))
    made = follow([_deal(days[0], "buy", 10, 100)], closes, {}, {})
    assert made.growth == pytest.approx(1.3) and made.left == 10
    assert (made.paid, made.received, made.value) == (1000, 0, 1300)


def test_a_split_and_a_dividend_leave_no_false_gain() -> None:
    days = weekdays(DAY, 4)
    closes = dict(zip(days, [100, 100, 50, 49], strict=True))
    made = follow([_deal(days[0], "buy", 10, 100)], closes, {days[2]: 2}, {days[3]: 1})
    # 20 shares after the split, 1 rupee for each, and the price fell by just that.
    assert made.left == 20 and made.dividends == 20 and made.value == 980
    assert made.growth == pytest.approx(1.0) and made.gain == 0


def test_money_added_before_a_fall_shows_in_one_return_only() -> None:
    days = weekdays(DAY, 3)
    closes = dict(zip(days, [100, 200, 100], strict=True))
    made = follow([_deal(days[0], "buy", 1, 100), _deal(days[1], "buy", 10, 200)], closes, {}, {})
    assert made.growth == pytest.approx(1.0)
    assert made.gain == -1000


def test_selling_more_than_was_bought_is_refused() -> None:
    days = weekdays(DAY, 2)
    with pytest.raises(performance.NotExplained):
        follow([_deal(days[0], "buy", 1, 100), _deal(days[1], "sell", 2, 100)],
               dict.fromkeys(days, 100), {}, {})  # fmt: skip


def _by_hand(deals, closes, splits, dividends):
    """Day by day with units of a fund, a wholly other way to the same return."""
    held, units, nav, paid, got = 0.0, 0.0, 1.0, 0.0, 0.0
    for day in sorted(closes):
        held *= splits.get(day, 1)
        cash_in = held * dividends.get(day, 0)
        got += cash_in
        bought = sum(float(d.quantity * d.price + d.charges) for d in deals
                     if d.day == day and d.side == "buy")  # fmt: skip
        sold = sum(float(d.quantity * d.price - d.charges) for d in deals
                   if d.day == day and d.side == "sell")  # fmt: skip
        today = [d for d in deals if d.day == day]
        fresh = sum(float(d.quantity) for d in today if d.side == "buy")
        gone = sum(float(d.quantity) for d in today if d.side == "sell")
        # First the units that are there get their new value, and what leaves is paid out at it.
        if units:
            nav = ((held - gone) * closes[day] + sold + cash_in) / units
            units -= (sold + cash_in) / nav
        # New money then buys units at that value, and moves from its own price to the close.
        units += bought / nav
        held += fresh - gone
        if units:
            nav = held * closes[day] / units
        paid, got = paid + bought, got + sold
    return nav, paid, got, held * closes[max(closes)]


def test_random_trades_give_the_same_by_a_second_way() -> None:
    rng = random.Random(7)
    for _ in range(60):
        days = weekdays(DAY, 40)
        closes, price = {}, 100.0
        splits = {days[rng.randint(5, 30)]: 2} if rng.random() < 0.5 else {}
        for d in days:
            price = price * (1 + rng.gauss(0, 0.02)) / splits.get(d, 1)
            closes[d] = round(price, 2)
        deals, held = [], 0
        for d in days:
            held *= splits.get(d, 1)
            if rng.random() < 0.3 or d == days[0]:
                side = "sell" if held > 5 and rng.random() < 0.4 else "buy"
                n = rng.randint(1, held - 1) if side == "sell" else rng.randint(1, 30)
                held += n if side == "buy" else -n
                deals.append(_deal(d, side, n, round(closes[d] * rng.uniform(0.98, 1.02), 2), 2.5))
        dividends = {days[rng.randint(1, 39)]: 1.5}
        made = follow(deals, closes, splits, dividends)
        nav, paid, got, value = _by_hand(deals, closes, splits, dividends)
        assert made.growth == pytest.approx(nav, rel=1e-9)
        assert [float(x) for x in (made.paid, made.received, made.value)] == pytest.approx(
            [paid, got, value], rel=1e-9
        )


def test_the_same_money_in_an_index_adds_up_to_the_whole_gain() -> None:
    days = weekdays(DAY, 6)
    closes = dict(zip(days, [100, 105, 110, 90, 95, 120], strict=True))
    index = dict(zip(days, [1000, 1010, 1020, 990, 1000, 1050], strict=True))
    deals = [_deal(days[0], "buy", 10, 100), _deal(days[2], "sell", 5, 110)]
    made = follow(deals, closes, {}, {})
    same = performance.mirrored(deals, index, {})
    # By hand: 1 unit bought at 1000, half sold at 1020, half worth 1050.
    assert same == pytest.approx(0.5 * 1020 + 0.5 * 1050 - 1000)
    assert made.price_gain == pytest.approx(5 * 110 + 5 * 120 - 1000)


# The capability


def _data(**more) -> tuple[FakeData, list[date]]:
    today = date.today()
    days = [d for d in weekdays(today - timedelta(420), 420) if d <= today]
    data = FakeData(**more)
    n = len(days)
    data.share("UPCO", start=days[0], closes=[100 + i * 0.2 for i in range(n)],
               sector="Financial Services", industry="Private Sector Bank")  # fmt: skip
    data.share("FLAT", start=days[0], closes=[50.0] * n, sector="Healthcare")
    data.share("NIFTYBEES", start=days[0], closes=[200 + i * 0.1 for i in range(n)], kind="etf")
    data.share("NIFTYBANK", start=days[0], closes=[400 + i * 0.4 for i in range(n)], kind="index")
    return data, days


def _returns(db, founder, data, name="returns", **given) -> dict:
    run = run_capability(db, founder, f"portfolio.{name}", given, data=data)
    assert run["status"] == "done", run["reason"]
    return run


def test_returns_of_a_saved_portfolio(db, founder, web) -> None:
    data, days = _data()
    data.dividend("UPCO", days[50], 3)
    trades = [{"day": str(days[10]), "side": "buy", "symbol": "UPCO", "quantity": 10,
               "price": 102, "charges": 10}]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades,
          holdings=[{"symbol": "UPCO", "quantity": 10}])  # fmt: skip
    run = _returns(db, founder, data)

    last = 100 + (len(days) - 1) * 0.2
    seen = facts(run)
    assert float(seen["Money put in"]) == pytest.approx(1030)
    assert float(seen["Gain"]) == pytest.approx(10 * last + 30 - 1030, abs=0.01)
    assert float(seen["Dividends"]) == 30
    # The rate is right if today's value of all payments is zero.
    rate = float(payload(run)["data"]["xirr"])
    flows = [(days[10], -1030), (days[50], 30), (days[-1], 10 * last)]
    left = sum(a / (1 + rate) ** ((d - days[10]).days / 365) for d, a in flows)
    assert left == pytest.approx(0, abs=0.01)
    data_ = payload(run)["data"]
    assert data_["line"][-1][1] == pytest.approx(100 * (1 + data_["twr"]), abs=0.01)
    assert "worked out from" in " ".join(payload(run)["notes"])


def test_what_the_trades_do_not_explain_is_named_and_left_out(db, founder, web) -> None:
    data, days = _data()
    trades = [{"day": str(days[10]), "side": "buy", "symbol": "UPCO", "quantity": 10, "price": 102,
               "charges": 0}]  # fmt: skip
    held = [{"symbol": "UPCO", "quantity": 10}, {"symbol": "FLAT", "quantity": 7}]
    saved(db, web, founder, data=data, trades=trades, holdings=held)
    run = _returns(db, founder, data)
    ((symbol, why),) = table(run, "Not in the return")
    assert symbol == "FLAT" and "no trades" in why
    assert run["result"]["status"] == "partial"
    assert float(facts(run)["Money put in"]) == 1020


def test_a_recorded_dividend_is_not_counted_twice(db, founder, web) -> None:
    data, days = _data()
    data.dividend("UPCO", days[50], 3)
    trades = [{"day": str(days[10]), "side": "buy", "symbol": "UPCO", "quantity": 10, "price": 102,
               "charges": 0}]  # fmt: skip
    income = [{"day": str(days[60]), "symbol": "UPCO", "amount": 27}]
    saved(db, web, founder, data=data, trades=trades, income=income,
          holdings=[{"symbol": "UPCO", "quantity": 10}])  # fmt: skip
    assert float(facts(_returns(db, founder, data))["Dividends"]) == 27


def test_without_trades_there_is_no_return(db, founder, web) -> None:
    data, _ = _data()
    saved(db, web, founder, data=data, holdings=[{"symbol": "UPCO", "quantity": 10}])
    run = run_capability(db, founder, "portfolio.returns", {}, data=data)
    assert run["result"]["payload"] is None and "trades" in run["reason"]


def test_missing_charges_are_worked_out_or_named(db, founder, web) -> None:
    data, days = _data()
    trades = [{"day": str(days[-5]), "side": "buy", "symbol": "UPCO", "quantity": 10,
               "price": 102}]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades,
          holdings=[{"symbol": "UPCO", "quantity": 10}])  # fmt: skip
    run = _returns(db, founder, data)
    assert float(facts(run)["Charges"]) > 0
    held = [r[1] for r in table(run, "Where each figure comes from")]
    assert held[:2] == ["Money put in", "Gain"]
    assert "1 of 1 trades" in " ".join(payload(run)["notes"])


def test_the_return_is_split_and_the_parts_add_up(db, founder, web) -> None:
    data, days = _data()
    trades = [{"day": str(days[10]), "side": "buy", "symbol": "UPCO", "quantity": 100,
               "price": 102, "charges": 0},
              {"day": str(days[100]), "side": "sell", "symbol": "UPCO", "quantity": 40,
               "price": 120, "charges": 0}]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades,
          holdings=[{"symbol": "UPCO", "quantity": 60}])  # fmt: skip
    run = _returns(db, founder, data, "explain_return")
    parts = {r[0]: float(r[1]) for r in table(run, "Where the gain came from")}
    n = len(days) - 1
    etf = 10200 / 201
    market = 0.4 * etf * 210 + 0.6 * etf * (200 + n * 0.1) - 10200
    assert parts["The whole market"] == pytest.approx(market, abs=0.02)
    whole = parts.pop("Together")
    assert sum(parts.values()) == pytest.approx(whole, abs=0.03)
    assert whole == pytest.approx(float(facts(run)["Gain"]), abs=0.03)


def test_the_fall_below_the_high_ignores_money_that_was_added(db, founder, web) -> None:
    data, days = _data()
    n = len(days)
    # Up to 150, down to 75, back to 120. The money doubles while it falls.
    closes = [100 + 50 * i / (n // 2) if i <= n // 2 else 150.0 for i in range(n)]
    closes[-20:-5], closes[-5:] = [75.0] * 15, [120.0] * 5
    data.share("FALLS", start=days[0], closes=closes)
    trades = [{"day": str(days[at]), "side": "buy", "symbol": "FALLS", "quantity": 10,
               "price": closes[at], "charges": 0} for at in (0, n - 10)]  # fmt: skip
    saved(db, web, founder, data=data, trades=trades,
          holdings=[{"symbol": "FALLS", "quantity": 20}])  # fmt: skip
    shown = facts(_returns(db, founder, data))
    assert float(shown["Below its high now"]) == pytest.approx(100 * (120 / 150 - 1), abs=0.02)
    assert float(shown["Worst fall from a high"]) == pytest.approx(-50, abs=0.02)


def test_a_loss_from_the_first_day_on_is_below_the_start() -> None:
    assert _falls([(DAY, 98.0), (DAY, 99.0)]) == pytest.approx((-1.0, -2.0))
    assert _falls([(DAY, 101.0), (DAY, 103.0)]) == (0, 0)


# Shares that a bonus gives, in whole numbers


@pytest.mark.parametrize(
    ("factor", "had", "left"),
    [(4 / 3, 30, 40), (1.3333, 30, 40), (20 / 19, 19, 20), (1.0526, 19, 20), (1.5, 7, D("10.5")),
     (0.1, 50, 5), (1 / 3, 9, 3), (8 / 7, 70, 80), (2 * 4 / 3, 6, 16)],
)  # fmt: skip
def test_a_ratio_gives_whole_shares_to_the_last_digit(factor, had, left) -> None:
    days = weekdays(DAY, 3)
    made = follow(
        [_deal(days[0], "buy", had, 100)], dict.fromkeys(days, 100), {days[1]: factor}, {}
    )
    assert made.left == left


def test_a_part_of_a_share_is_cut_only_when_asked_for() -> None:
    days = weekdays(DAY, 4)
    deals, closes = [_deal(days[0], "buy", 10, 100)], dict.fromkeys(days, 75)
    made = follow(deals, closes, {days[1]: 4 / 3}, {}, whole=True)
    assert (made.left, made.value) == (13, 975) and float(made.cut) == pytest.approx(1 / 3)
    sold = [*deals, _deal(days[2], "sell", 13, 75)]
    assert follow(sold, closes, {days[1]: 4 / 3}, {}, whole=True).left == 0


def test_a_trade_on_a_weekend_counts_from_the_next_price_and_keeps_its_place() -> None:
    friday = date(2025, 1, 10)
    saturday, monday, tuesday = (friday + timedelta(n) for n in (1, 3, 4))
    closes = {friday: 100, monday: 55, tuesday: 60}
    # Bought in old shares on Saturday, split on Monday.
    made = follow([_deal(saturday, "buy", 10, 100)], closes, {monday: 2}, {})
    assert made.left == 20 and made.value == 1200 and made.gain == 200
    assert made.flows == ((saturday, D(-1000)),) and made.growth == pytest.approx(1.2)


def _flat(count: int = 280):
    days = [d for d in weekdays(date.today() - timedelta(400), count) if d <= date.today()]
    data = FakeData()
    data.share("UPCO", start=days[0], closes=[100.0] * len(days))
    return data, days


def _seen(db, web, founder, data, trades, held, **more) -> dict:
    held = [{"symbol": "UPCO", "quantity": held}]
    saved(db, web, founder, data=data, trades=trades, holdings=held, **more)
    return run_capability(db, founder, "portfolio.returns", {}, data=data)


def _bought(day, quantity=10, price=100) -> dict:
    return {"day": str(day), "side": "buy", "symbol": "UPCO", "quantity": quantity, "price": price,
            "charges": 0}  # fmt: skip


def test_a_bonus_that_leaves_a_part_of_a_share_is_explained(db, founder, web) -> None:
    data, days = _flat()
    data.bonus("UPCO", days[60], 4 / 3)
    run = _seen(db, web, founder, data, [_bought(days[5])], 13)
    assert D(facts(run)["Value now"]) == 975, run["reason"]
    assert "part of a share" in " ".join(payload(run)["notes"])


@pytest.mark.parametrize(
    ("entered", "total"),
    [([], 80), ([30], 80), ([50], 80), ([80], 80), ([45], 75), ([72], 72), ([50, 30], 80),
     ([30, 50], 80)],
)  # fmt: skip
def test_each_entry_stands_for_the_dividends_it_fits(db, founder, web, entered, total) -> None:
    """Dividends of 30 and 50 were due. An entry replaces those it fits best, after tax or not."""
    data, days = _flat()
    data.dividend("UPCO", days[50], 3)
    data.dividend("UPCO", days[80], 5)
    income = [{"day": str(days[90 + n]), "symbol": "UPCO", "amount": a}
              for n, a in enumerate(entered)]  # fmt: skip
    run = _seen(db, web, founder, data, [_bought(days[5])], 10, income=income)
    assert D(facts(run)["Dividends"]) == total, payload(run)["notes"]


def test_a_dividend_before_the_first_share_was_held_is_nobody_s(db, founder, web) -> None:
    """Sold out on the ex-day: the entry belongs to the other dividend."""
    data, days = _flat()
    data.dividend("UPCO", days[50], 3)
    data.dividend("UPCO", days[80], 5)
    trades = [_bought(days[60]), _bought(days[5], 1)]
    run = _seen(db, web, founder, data, trades, 11, income=[
        {"day": str(days[90]), "symbol": "UPCO", "amount": 55}])  # fmt: skip
    assert D(facts(run)["Dividends"]) == 58


def test_money_of_an_unknown_symbol_is_named(db, founder, web) -> None:
    data, days = _flat()
    run = _seen(db, web, founder, data, [_bought(days[5])], 10, income=[
        {"day": str(days[50]), "symbol": "UPC0", "amount": 500}])  # fmt: skip
    assert run["result"]["status"] == "partial"
    ((what, why),) = table(run, "Not in the return")
    assert what == "UPC0" and "500" in why


def test_what_is_not_sure_about_splits_and_dividends_reaches_the_reader(db, founder, web) -> None:
    data, days = _flat()
    real = data.actions

    def noted(symbol, **more):
        return type(real(symbol))(real(symbol, **more), notes=("made up: known up to May",))

    data.actions = noted
    run = _seen(db, web, founder, data, [_bought(days[5])], 10)
    assert "known up to May" in " ".join(payload(run)["notes"])
    assert run["result"]["status"] == "partial"


def test_charges_that_nobody_knows_leave_the_return_open(db, founder, web, monkeypatch) -> None:
    from finbuzz.data.contracts import DataGap
    from finbuzz.services.portfolio import returns

    def none(*_, **__):
        raise DataGap("no_rule", "made up: no rules of that day")

    monkeypatch.setattr(returns, "tariff", none)
    data, days = _flat()
    trade = {k: v for k, v in _bought(days[5]).items() if k != "charges"}
    run = _seen(db, web, founder, data, [trade], 10)
    assert run["result"]["status"] == "partial" and D(facts(run)["Charges"]) == 0
    assert "count as zero" in " ".join(payload(run)["notes"])
