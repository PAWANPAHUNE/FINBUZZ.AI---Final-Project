"""Size and cost of one trade, against hand-worked and upstream results.

Upstream values come from `skills/position-sizer/scripts/position_sizer.py` at 314ee8b3, run on the
same inputs; each test names its options.
"""

from __future__ import annotations

import random
from decimal import Decimal as D
from functools import partial

import pytest

from finbuzz.finance import charges, sizing
from finbuzz.finance.charges import Bill, Plan, Rates, UsRates
from finbuzz.finance.money import exact, percent_of, to_tick, whole

# Test inputs from memory of a broker's example, not a statement of today's rates.
DELIVERY = Rates(
    stt_buy="0.1", stt_sell="0.1", exchange="0.00297", sebi="0.0001", stamp_buy="0.015", gst=18
)
FREE = Plan()


def test_money_is_exact_and_rounds_the_way_an_exchange_does() -> None:
    assert exact(0.1) + exact(0.2) == D("0.3")
    assert to_tick(D("1437.53"), 0.05) == D("1437.50")
    assert to_tick(D("1437.53"), 0.05, up=True) == D("1437.55")
    assert (whole(D("149.9"), 75), whole(D("74.9"), 75), whole(D(-3))) == (75, 0, 0)


def test_the_size_keeps_the_loss_inside_the_risk() -> None:
    # --account-size 500000 --entry 1500 --stop 1425 --risk-pct 1 gives 66 shares.
    assert sizing.fixed_fractional(500_000, 1500, 1425, 1) == 66
    # From docs/coverage: 5,00,000, entry 1000, stop 950, 1% gives 100 shares before costs.
    assert sizing.fixed_fractional(500_000, 1000, 950, 1) == 100
    # A short sale loses when the price rises.
    assert sizing.fixed_fractional(500_000, 950, 1000, 1, short=True) == 100


def test_charges_are_part_of_the_risk() -> None:
    def cost(shares: int) -> D:
        return sum(
            (charges.india("delivery", side, price, shares, DELIVERY, FREE).total
             for side, price in (("buy", 1000), ("sell", 950))), D(0),
        )  # fmt: skip

    shares = sizing.fixed_fractional(500_000, 1000, 950, 1, cost=cost)

    assert shares == 95
    assert shares * 50 + cost(shares) <= 5000 < 96 * 50 + cost(96)


@pytest.mark.parametrize(
    ("entry", "stop", "short"),
    [(100, 100, False), (100, 101, False), (100, 99, True), (100, 0, False)],
)
def test_a_stop_on_the_wrong_side_is_refused(entry: int, stop: int, short: bool) -> None:
    with pytest.raises(ValueError, match="stop must be"):
        sizing.distance(entry, stop, short=short)


def test_the_atr_stop_uses_the_exchange_tick() -> None:
    # --account-size 500000 --entry 1500 --atr 31.237 --atr-multiplier 2 --risk-pct 1: 80 shares.
    cents = sizing.atr_stop(1500, 31.237, 2, tick="0.01")
    assert cents == D("1437.52") and sizing.fixed_fractional(500_000, 1500, cents, 1) == 80
    assert sizing.atr_stop(1500, 31.237, 2, tick="0.05") == D("1437.50")
    assert sizing.atr_stop(1500, 31.237, 2, tick="0.05", short=True) == D("1562.50")
    with pytest.raises(ValueError):
        sizing.atr_stop(10, 6, 2)


def test_kelly_matches_upstream_and_never_buys_more_than_the_cash() -> None:
    # --win-rate 0.55 --avg-win 2.5 --avg-loss 1: full 37%, half 18.5%.
    assert sizing.kelly_percent(0.55, 2.5, 1) == 37
    assert sizing.kelly_percent(0.3, 1, 1) == 0
    # With --entry 100 --stop 95 upstream says 3,700 shares: 3,70,000 on an account of 1,00,000.
    by_risk = sizing.fixed_fractional(100_000, 100, 95, sizing.kelly_percent(0.55, 2.5, 1) / 2)
    held = sizing.capped(by_risk, 100, {"cash": D(100_000)})
    assert (held.by_risk, held.shares, held.binding) == (3700, 1000, "cash")


def test_the_tightest_limit_sets_the_size() -> None:
    # --account-size 100000 --entry 155 --stop 148.5 --risk-pct 1 --max-position-pct 10
    # --max-sector-pct 30 --current-sector-exposure 22: 51 shares, bound by the sector.
    by_risk = sizing.fixed_fractional(100_000, 155, 148.5, 1)
    limits = {"position": D(10_000), "sector": D(8_000)}

    held = sizing.capped(by_risk, 155, limits, shares_limits={"liquidity": D(500)})

    assert (by_risk, held.shares, held.binding) == (153, 51, "sector")
    assert sizing.capped(10, 155, limits).binding == "risk"
    assert sizing.capped(10, 155, {"sector": D(-5)}).shares == 0


def test_futures_are_sized_in_whole_lots() -> None:
    # futures_position_sizer.py --account-size 1000000 --entry 24000 --stop 23900 --symbol NIFTY
    # --direction LONG --risk-pct 1 --multiplier 75 --tick-size 0.05 --contract-currency USD: 1.
    assert sizing.futures_lots(1_000_000, 24000, 23900, 1, lot_size=75) == 1
    # Its worked example: ES 5000.25 / 4980, multiplier 50, 2% of 100,000 gives 1, and 1% gives 0.
    assert sizing.futures_lots(100_000, 5000.25, 4980, 2, lot_size=50) == 1
    assert sizing.futures_lots(100_000, 5000.25, 4980, 1, lot_size=50) == 0
    assert sizing.futures_lots(9_000_000, 24000, 23900, 1, lot_size=75, margin_each=200_000,
                               funds=500_000) == 2  # fmt: skip


def test_trades_round_toward_zero() -> None:
    # From docs/coverage: 0.30 against 0.10 with 10,00,000 at 250 buys 800, never 799.
    assert sizing.trade_to_weight(0.30, 0.10, 1_000_000, 250) == 800
    assert sizing.trade_to_weight(0.10, 0.30, 1_000_000, 251) == -796


def test_a_delivery_round_trip_matches_the_known_example() -> None:
    # Buy 400 at 1000, sell at 1100: STT 840, exchange 24.95, GST 4.64, SEBI 0.84, stamp 60.
    bill = charges.india("delivery", "buy", 1000, 400, DELIVERY, FREE).plus(
        charges.india("delivery", "sell", 1100, 400, DELIVERY, FREE)
    )
    assert bill.lines["STT"] == 840 and bill.lines["Stamp duty"] == 60
    assert bill.lines["Exchange charge"] == D("24.95") and bill.lines["SEBI fee"] == D("0.84")
    assert bill.lines["GST"] == D("4.64") and bill.total == D("930.43")


def test_brokerage_has_a_ceiling_and_the_depository_charge_carries_gst() -> None:
    plan = Plan(percent="0.03", most=20)
    assert plan.fee(D(10_000)) == 3 and plan.fee(D(1_000_000)) == 20
    assert Plan(flat=20).fee(D(1)) == 20
    rates = Rates(0, "0.1", 0, 0, 0, 18, dp="13.5")
    sold = charges.india("delivery", "sell", 100, 10, rates, FREE)
    assert sold.lines["Depository charge"] == D("13.5") and sold.lines["GST"] == D("2.43")
    # Nothing leaves the demat account on the same day.
    assert charges.india("intraday", "sell", 100, 10, rates, FREE).lines["Depository charge"] == 0


@pytest.mark.parametrize("short", [False, True])
def test_the_break_even_price_is_the_first_one_that_loses_nothing(short: bool) -> None:
    def bill(side: str, price: D) -> Bill:
        return charges.india("intraday", side, price, 50, DELIVERY, Plan(percent="0.03", most=20))

    price = charges.break_even(1000, 50, bill, tick="0.05", short=short)

    def left(at: D) -> D:
        gross = (1000 - at if short else at - 1000) * 50
        return gross - bill("sell" if short else "buy", D(1000)).total - bill(
            "buy" if short else "sell", at).total  # fmt: skip

    step = D("-0.05") if short else D("0.05")
    assert left(price) >= 0 > left(price - step)
    assert price % D("0.05") == 0


def _delivery(side: str, price: D, quantity: int) -> Bill:
    rates = Rates("0.1", "0.1", "0.00297", "0.0001", "0.015", 18, dp="13.5")
    return charges.india("delivery", side, price, quantity, rates, Plan(flat=20))


@pytest.mark.parametrize("short", [False, True])
@pytest.mark.parametrize("step", ["0.05", "0.01", "0.5"])
def test_the_break_even_price_is_on_the_grid_and_none_before_it_pays(short, step) -> None:
    chance, tick = random.Random(3), D(step)
    first, second = ("sell", "buy") if short else ("buy", "sell")
    for _ in range(60):
        # A filled price is an average, so it can lie between two steps.
        entry, count = D(chance.randint(5000, 300000)) / 100, chance.randint(1, 500)

        def left(at: D, entry: D = entry, count: int = count) -> D:
            gross = (entry - at if short else at - entry) * count
            paid = _delivery(first, entry, count).total + _delivery(second, at, count).total
            return gross - paid

        by_hand = to_tick(entry, tick, up=not short)
        while left(by_hand) < 0:
            by_hand += -tick if short else tick
        bill = partial(_bill_of, count)
        assert charges.break_even(entry, count, bill, tick=tick, short=short) == by_hand


def _bill_of(count: int, side: str, price: D) -> Bill:
    return _delivery(side, price, count)


def test_the_cash_limit_leaves_room_for_the_charges() -> None:
    def opening(count: int) -> D:
        return _delivery("buy", D(100), count).total

    held = sizing.capped(2000, 100, {"cash": D(100_000)}, cost=opening)
    assert held.shares * 100 + opening(held.shares) <= 100_000
    assert (held.shares + 1) * 100 + opening(held.shares + 1) > 100_000
    # Charges that alone are more than the money leave nothing.
    assert sizing.capped(10, 1, {"cash": D(15)}, cost=opening).shares == 0


def test_a_tiny_trade_can_cost_more_than_it_is_worth() -> None:
    with pytest.raises(ValueError, match="charges"):
        charges.break_even(1, 1, lambda *_: Bill({"Brokerage": D(20)}), short=True)
    assert charges.break_even(1, 1, lambda *_: Bill({"Brokerage": D(20)})) == 41


def test_us_fees_round_up_and_have_a_floor_and_a_ceiling() -> None:
    rates = UsRates(commission="0.005", least=1, most_percent=1, sec_percent="0.00278",
                    taf="0.000166", taf_most="8.30")  # fmt: skip
    sold = charges.us("sell", 100, 100, rates)
    assert sold.lines == {"Commission": D("1.00"), "SEC fee": D("0.28"), "FINRA fee": D("0.02")}
    assert charges.us("buy", 1, 10, rates).total == D("0.10")
    assert percent_of(1, D(10)) == D("0.1")


def test_the_volatility_target_moves_only_outside_its_band() -> None:
    first = sizing.volatility_target(0.20, 0.10, cap=1.5, band=0.10)
    assert (first.raw, first.after, first.moved) == (2.0, 1.5, True)
    # 1.10 - 1.00 is a little over 0.10 in a computer; upstream does not count it as a move.
    assert not sizing.volatility_target(0.22, 0.20, 1.5, 0.10, before=1.0).moved
    assert sizing.volatility_target(0.23, 0.20, 1.5, 0.10, before=1.0).after == 0.23 / 0.20
    with pytest.raises(ValueError, match="zero"):
        sizing.volatility_target(0.2, 0.0, 1, 0.1)
