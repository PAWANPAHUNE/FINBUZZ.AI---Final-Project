"""What a demerger, a rights issue and the end of a share do to the account of a test."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from finbuzz.data.contracts import Action
from finbuzz.quant.cheats import same_when_cut
from finbuzz.quant.engine import run

from .quant_help import MADE_UP, VOLUME, flat, free_rules, no_charges, prices

BUY = free_rules(enter="close > 0", exit={"after_days": 500}, size={"weight_percent": 100})


def with_action(rows: list, kind: str, day: int, value: float):
    """`rows` are real prices. Only what falls to the holder is corrected, as the loader does it."""
    held = prices({"ONE": rows}, splits={"ONE": {day: value}} if kind != "end" else {})
    act = Action(kind=kind, ex_day=held.days[day], value=value, source=MADE_UP)
    held.actions["ONE"][:] = [act]
    return held


def test_the_part_that_left_is_booked_as_money() -> None:
    """1,000 shares at 100. A quarter of the company leaves, so 80 is left of 100."""
    held = with_action([*flat(100, 5), *flat(80, 5)], "demerger", 5, 1.25)
    made = run(BUY, held, cash=D(100_050), bill=no_charges)
    [share] = made.held
    assert share.quantity == 1000 and share.last == 80 and share.price == 80
    assert made.received == 20_000 and made.value[-1] == made.value[0]
    assert any("20.0% of its price went to the holder" in n for n in made.notes)


def test_a_stop_of_the_evening_before_does_not_sell_on_a_demerger() -> None:
    rules = free_rules(enter="close > 0", exit={"stop_percent": 10}, size={"weight_percent": 100})
    held = with_action([*flat(100, 5), *flat(80, 5)], "demerger", 5, 1.25)
    made = run(rules, held, cash=D(100_050), bill=no_charges)
    assert not made.trades and made.held[0].quantity == 1000


def test_a_share_that_ends_is_sold_at_its_last_price() -> None:
    held = with_action([*flat(100, 4), (100, 105, 99, 104), None, None, None], "end", 5, 104)
    made = run(BUY, held, cash=D(100_050), bill=no_charges)
    [trade] = made.trades
    assert trade.closed.price == 104 and trade.closed.day == held.days[5] and not made.held
    assert made.cash == 50 + 104_000 == made.value[-1]
    assert any("is not traded any more, and it was held" in n for n in made.notes)
    assert not any("no price" in n for n in made.notes)


def test_a_demerger_changes_the_old_prices_and_no_volume() -> None:
    """As the loader gives them. The limit of a fill and a rule on turnover read the true volume."""
    held = with_action([*flat(100, 5), *flat(80, 5)], "demerger", 5, 1.25)
    held.volume[:5] /= 1.25
    assert {held.bar(n, "ONE").volume for n in range(1, 10)} == {VOLUME}
    for n in (3, 7):
        now, then = held.view(n), held.cut(n).view(n)
        # Seen from its own evening the turnover of a day is the real one.
        for one in (now, then):
            turnover = one.series("close")[-1, 0] * one.series("volume")[-1, 0]
            assert turnover == pytest.approx(held.price[n, 0] * VOLUME)
    assert held.cut(3).bar(2, "ONE").volume == held.cut(7).bar(2, "ONE").volume == VOLUME
    rules = free_rules(
        enter="volume > 0.9 * sma(volume, 3) and close * volume > 1", exit={"after_days": 500}
    )
    assert same_when_cut(rules, held, sample=10) == []
