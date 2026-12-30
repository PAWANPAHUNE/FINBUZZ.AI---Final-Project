"""What a pretend order gets on one day. Every case was worked out by hand before the code."""

from __future__ import annotations

import random
from datetime import date
from decimal import Decimal as D

import pytest

from finbuzz.quant.fills import DayBar, Filled, Order, fill, locked, usable_from

DAY = date(2025, 6, 2)
BANDS = (2, 5, 10, 20)
STEP = D("0.05")


def order(side: str = "buy", quantity: int = 10, kind: str = "market", **more: object) -> Order:
    return Order(
        key="one", symbol="INFY", side=side, quantity=quantity, kind=kind,
        limit=more.get("limit"), stop=more.get("stop"),
        first_day=more.get("first_day", DAY), last_day=more.get("last_day", DAY),
    )  # fmt: skip


def bar(open_: object, high: object, low: object, close: object, volume: float = 1_000_000,
        last_close: object = 100) -> DayBar:  # fmt: skip
    return DayBar(DAY, open_, high, low, close, volume, last_close)


def done(what: Order, on: DayBar | None, step: object = STEP, slippage: float = 0,
         volume: float = 5, bands: tuple = BANDS, lot: int = 1) -> Filled:  # fmt: skip
    return fill(what, on, bands=bands, step=step, most_of_volume_percent=volume,
                slippage_bps=slippage, lot=lot)  # fmt: skip


# The market order


def test_a_market_order_gets_the_opening_price() -> None:
    held = bar(101, 104, 99, 103)
    assert done(order(), held) == Filled(10, D("101.00"), 0, "")
    assert done(order("sell"), held) == Filled(10, D("101.00"), 0, "")


def test_slippage_and_rounding_always_go_against_you() -> None:
    held = bar(101, 104, 99, 103)
    # 5 hundredths of a percent of 101 are 0.0505: 101.0505 and 100.9495.
    assert done(order(), held, slippage=5).price == D("101.10")
    assert done(order("sell"), held, slippage=5).price == D("100.90")
    assert done(order(), held, step="0.01", slippage=5).price == D("101.06")
    assert done(order("sell"), held, step="0.01", slippage=5).price == D("100.94")
    # 101 x 1.001 is 101.101, on steps of 0.5.
    assert done(order(), held, step="0.5", slippage=10).price == D("101.5")
    assert done(order("sell"), held, step="0.5", slippage=10).price == D("100.5")


def test_the_last_digits_of_a_source_do_not_cost_a_step() -> None:
    """Yahoo gives 1499.949951171875 for 1499.95."""
    low, high = 1499.949951171875, 1500.050048828125
    held = bar(low, 1510.0, 1490.0, 1505.0, last_close=1490.0)
    assert done(order("sell"), held).price == D("1499.95") == done(order(), held).price
    held = bar(high, 1510.0, 1490.0, 1505.0, last_close=1490.0)
    assert done(order(), held).price == D("1500.05") == done(order("sell"), held).price


# Volume


def test_only_a_part_of_the_volume_of_the_day() -> None:
    held = bar(101, 104, 99, 103, volume=1000)
    assert done(order(quantity=50), held) == Filled(50, D("101.00"), 0, "")
    assert done(order(quantity=51), held) == Filled(50, D("101.00"), 1, "thin")
    assert done(order(quantity=500), held, volume=2.5) == Filled(25, D("101.00"), 475, "thin")
    # 5% of 19 is less than one share, and nothing was traded at all.
    assert done(order(), bar(101, 104, 99, 103, volume=19)) == Filled(0, D(0), 10, "thin")
    assert done(order(), bar(101, 104, 99, 103, volume=0)) == Filled(0, D(0), 10, "thin")


def test_a_part_of_a_futures_order_is_whole_lots() -> None:
    held = bar(101, 104, 99, 103, volume=4000)
    assert done(order(quantity=300), held, lot=75) == Filled(150, D("101.00"), 150, "thin")
    assert done(order(quantity=150), held, lot=75).left == 0
    with pytest.raises(ValueError, match="lot"):
        done(order(quantity=100), held, lot=75)


# Locked at the band


@pytest.mark.parametrize("band", BANDS)
def test_a_share_locked_at_its_band(band: int) -> None:
    up, down = D(100) + band, D(100) - band
    top, bottom = bar(up, up, up, up), bar(down, down, down, down)
    assert (locked(top, BANDS, STEP), locked(bottom, BANDS, STEP)) == ("upper", "lower")
    # Nobody sells at the upper band, and nobody buys at the lower one.
    assert done(order(), top) == Filled(0, D(0), 10, "locked_upper")
    assert done(order("sell"), bottom) == Filled(0, D(0), 10, "locked_lower")
    assert done(order("sell"), top) == Filled(10, up, 0, "")
    assert done(order(), bottom) == Filled(10, down, 0, "")


def test_a_band_is_rounded_to_the_step() -> None:
    # 5% above 733.35 is 770.0175; the exchange stops at 770.00.
    held = bar(770, 770, 770, 770, last_close="733.35")
    assert locked(held, BANDS, STEP) == "upper"
    assert locked(bar("770.05", "770.05", "770.05", "770.05", last_close="733.35"),
                  BANDS, STEP) == "upper"  # fmt: skip
    assert locked(bar("770.10", "770.10", "770.10", "770.10", last_close="733.35"),
                  BANDS, STEP) == ""  # fmt: skip


def test_what_only_looks_locked() -> None:
    one_price = bar("103.10", "103.10", "103.10", "103.10")
    assert locked(one_price, BANDS, STEP) == "" and done(order(), one_price).quantity == 10
    # It reached the band but was also traded below.
    assert locked(bar(104, 105, 104, 105), BANDS, STEP) == ""
    # No move at all, and a market without bands.
    assert locked(bar(100, 100, 100, 100), BANDS, STEP) == ""
    assert locked(bar(105, 105, 105, 105), (), STEP) == ""


def test_a_cheap_share_is_not_locked_because_its_band_is_one_step_wide() -> None:
    """2% of 2.50 are 0.05, one price step. A day at one price is no lock without a move."""
    for last, now, step in (
        ("2.50", "2.50", STEP), ("1.00", "1.00", STEP), ("0.50", "0.50", D("0.01")),
        ("5.00", "5.05", STEP), ("5.00", "4.95", STEP), ("7.00", "7.05", STEP),
    ):  # fmt: skip
        still = bar(now, now, now, now, last_close=last)
        assert locked(still, BANDS, step) == "", (last, now)
        assert done(order("sell"), still, step=step).quantity == 10
    # 2% above 5.00 is 5.10. Above 4.00 it is 4.08, and 4.05 is the last price below that.
    for last, now, way in (("5.00", "5.10", "upper"), ("4.00", "4.05", "upper"),
                           ("5.00", "4.75", "lower"), ("4.00", "3.95", "lower")):  # fmt: skip
        assert locked(bar(now, now, now, now, last_close=last), BANDS, STEP) == way, (last, now)


def test_prices_under_one_dollar_have_four_digits_and_are_never_rounded_your_way() -> None:
    """US exchanges quote them in hundredths of a cent; our step there is a cent."""
    cent, held = D("0.01"), bar("0.1289", "0.1299", "0.1202", "0.1250", last_close="0.1289")
    assert held.open == D("0.1289")
    assert done(order("sell"), held, step=cent).price == D("0.12")
    assert done(order("sell", kind="limit", limit=D("0.10")), held, step=cent).price == D("0.12")
    assert done(order(), held, step=cent).price == D("0.13")
    low = bar("0.1211", "0.1299", "0.1202", "0.1250", last_close="0.1289")
    assert done(order(kind="limit", limit=D("0.13")), low, step=cent).price == D("0.13")
    assert done(order(kind="limit", limit=D("0.12")), low, step=cent).why == "limit_not_reached"
    # Below one cent there is no step to go down to. It never brings more than the market pays.
    tiny = bar("0.0040", "0.0050", "0.0030", "0.0040", last_close="0.0040")
    assert done(order("sell"), tiny, step=cent, slippage=100).price == D("0.0039")
    assert done(order(), tiny, step=cent).price == cent
    # Above it a source's own rounding is still taken away.
    assert bar(1.0000000149, 1.1, 0.99999994, 1.05, last_close=1.0).open == D("1.00")


# Stops


def test_a_stop_that_is_touched_sells_there() -> None:
    held = bar(101, 104, 95, 96)
    assert done(order("sell", kind="stop", stop=D(95)), held) == Filled(10, D("95.00"), 0, "")
    assert done(order("sell", kind="stop", stop=D("94.95")), held) == Filled(
        0, D(0), 10, "stop_not_reached"
    )
    # Once touched it is a market order, so slippage counts.
    assert done(order("sell", kind="stop", stop=D(95)), held, slippage=10).price == D("94.90")


def test_a_gap_through_a_stop_sells_at_the_opening() -> None:
    held = bar(90, 92, 88, 91)
    assert done(order("sell", kind="stop", stop=D(95)), held) == Filled(
        10, D("90.00"), 0, "gap_through_stop"
    )
    # An opening exactly at the stop is no gap.
    assert done(order("sell", kind="stop", stop=D(90)), held).why == ""


def test_a_stop_that_buys_works_the_other_way_round() -> None:
    held = bar(101, 104, 99, 103)
    assert done(order(kind="stop", stop=D(104)), held) == Filled(10, D("104.00"), 0, "")
    assert done(order(kind="stop", stop=D("104.05")), held).why == "stop_not_reached"
    assert done(order(kind="stop", stop=D(100)), held) == Filled(
        10, D("101.00"), 0, "gap_through_stop"
    )


def test_a_stop_does_not_help_in_a_share_that_is_locked() -> None:
    held = bar(90, 90, 90, 90)
    assert done(order("sell", kind="stop", stop=D(95)), held) == Filled(0, D(0), 10, "locked_lower")
    thin = bar(90, 92, 88, 91, volume=100)
    assert done(order("sell", kind="stop", stop=D(95)), thin) == Filled(5, D("90.00"), 5, "thin")


# Limits


def test_a_limit_is_filled_only_when_the_price_got_there() -> None:
    held = bar(101, 104, 99, 103)
    assert done(order(kind="limit", limit=D(99)), held) == Filled(10, D("99.00"), 0, "")
    assert done(order(kind="limit", limit=D("98.95")), held) == Filled(
        0, D(0), 10, "limit_not_reached"
    )
    assert done(order("sell", kind="limit", limit=D(104)), held).price == D("104.00")
    assert done(order("sell", kind="limit", limit=D("104.05")), held).why == "limit_not_reached"


def test_a_limit_is_never_filled_worse_than_it_says() -> None:
    held = bar(101, 104, 99, 103)
    # A better opening is taken, and slippage never breaks the limit.
    assert done(order(kind="limit", limit=D(102)), held, slippage=50).price == D("101.00")
    assert done(order("sell", kind="limit", limit=D(100)), held, slippage=50).price == D("101.00")
    # A limit between two steps goes to the harder one.
    assert done(order(kind="limit", limit=D("99.03")), held).price == D("99.00")
    assert done(order(kind="limit", limit=D("99.03")), bar(101, 104, "99.02", 103)).quantity == 0
    assert done(order("sell", kind="limit", limit=D("103.98")), held).price == D("104.00")


# What is no order, and what is no day


def test_without_a_bar_nothing_happens() -> None:
    assert done(order(), None) == Filled(0, D(0), 10, "no_bar")


def test_an_order_is_never_filled_outside_its_days() -> None:
    """The last guard against a purchase on the day of its own signal."""
    held = bar(101, 104, 99, 103)
    for first, last in ((date(2025, 6, 3), date(2025, 6, 3)), (date(2025, 5, 1), date(2025, 6, 1))):
        with pytest.raises(ValueError, match="days"):
            done(order(first_day=first, last_day=last), held)


@pytest.mark.parametrize(
    "wrong",
    [
        {"quantity": 0}, {"quantity": -5}, {"kind": "limit"}, {"kind": "stop"},
        {"limit": D(5)}, {"kind": "stop", "stop": D(0)}, {"kind": "limit", "limit": D(-1)},
        {"kind": "limit", "limit": D("NaN")}, {"side": "short"}, {"kind": "fast"},
        {"first_day": date(2025, 6, 3), "last_day": DAY}, {"quantity": 1.5},
    ],
)  # fmt: skip
def test_an_order_that_makes_no_sense_cannot_be_made(wrong: dict) -> None:
    with pytest.raises(ValueError):
        order(**wrong)


@pytest.mark.parametrize(
    "prices",
    [
        (float("nan"), 104, 99, 103), (101, 104, 99, float("inf")), (0, 104, 0, 103),
        (101, 98, 99, 103), (101, 104, 102, 103), (101, 104, 99, 105), (-1, 104, -1, 103),
    ],
)  # fmt: skip
def test_a_bar_that_no_day_can_have_is_refused(prices: tuple) -> None:
    with pytest.raises(ValueError):
        bar(*prices)
    with pytest.raises(ValueError):
        bar(101, 104, 99, 103, volume=float("nan"))
    with pytest.raises(ValueError):
        bar(101, 104, 99, 103, last_close=0)


def test_whatever_happens_the_fill_is_possible() -> None:
    chance = random.Random(11)
    seen = set()
    for _ in range(4000):
        a, b, c, d = sorted(chance.randint(1800, 2200) for _ in range(4))
        opened, closed = chance.sample([b, c], 2)
        if chance.random() < 0.2:
            a = d = opened = closed = chance.choice([1900, 2100, 2040])
        held = bar(D(opened) / 20, D(d) / 20, D(a) / 20, D(closed) / 20,
                   volume=chance.choice([0, 50, 400, 10**6]))  # fmt: skip
        side, kind = chance.choice(["buy", "sell"]), chance.choice(["market", "limit", "stop"])
        wanted = D(chance.randint(1800, 2200)) / 20
        slips = chance.choice([0, 5, 50])
        what = order(side, chance.randint(1, 60), kind,
                     **({} if kind == "market" else {kind: wanted}))  # fmt: skip
        got = done(what, held, slippage=slips)
        seen.add((got.why, got.quantity > 0))
        assert got.quantity + got.left == what.quantity and got.quantity >= 0
        assert got.quantity <= held.volume * D("0.05")
        assert (got.quantity == 0) == (got.price == 0)
        assert got.left == 0 or got.why not in ("", "gap_through_stop")
        if not got.quantity:
            continue
        assert got.price % STEP == 0
        worse = 1 if side == "buy" else -1
        if kind == "limit":
            assert (wanted - got.price) * worse >= 0 and held.low <= got.price <= held.high
        else:
            assert (got.price - (held.open if kind == "market" else wanted)) * worse >= 0
    assert len(seen) >= 8


# When money can be used


def test_money_of_a_sale_can_be_used_from_the_next_trading_day() -> None:
    sessions = [date(2025, 6, 5), date(2025, 6, 6), date(2025, 6, 9), date(2025, 6, 10)]
    friday = sessions[1]
    assert usable_from(friday, sessions, 1) == date(2025, 6, 9)
    assert usable_from(friday, sessions, 2) == date(2025, 6, 10)
    assert usable_from(friday, sessions, 0) == friday
    assert usable_from(friday, sessions[::-1], 1) == date(2025, 6, 9)
    # The list ends too early: the day is not known, and a guess would lend money.
    with pytest.raises(ValueError, match="trading days"):
        usable_from(sessions[-1], sessions, 1)
    with pytest.raises(ValueError):
        usable_from(friday, sessions, -1)
