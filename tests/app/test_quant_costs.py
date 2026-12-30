"""Charges by the rules of each day, and what is said when the rule book does not reach back."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from finbuzz.data.contracts import DataGap
from finbuzz.quant import costs
from finbuzz.quant.costs import bill, first_ruled_day
from finbuzz.quant.spec import Costs
from finbuzz.services.kit import CannotDo
from finbuzz.services.risk.rates import DEPOSITORY, NAMES

from .fake_data import FakeData

FLAT = Costs(broker={"flat": 20, "depository": 0})
# The rates of tests/app/test_risk_size.py, given by the test so that no law can change them.
RATES = {"stt_buy": 0.1, "stt_sell": 0.1, "exchange": 0.00297, "sebi": 0.0001, "stamp_buy": 0.015,
         "gst": 18}  # fmt: skip


class Counted(FakeData):
    asked = 0

    def rule(self, name: str, on: date | None = None):
        self.asked += 1
        return super().rule(name, on)


def given(start: date | None = None, **changed: float) -> SimpleNamespace:
    fake = Counted()
    for field, name in NAMES["delivery"].items():
        fake.set_rule(name, (RATES | changed)[field], start=start)
    fake.set_rule(DEPOSITORY, 3.5, start=start)
    return SimpleNamespace(data=fake)


def real() -> SimpleNamespace:
    """The rule book as it is."""
    return SimpleNamespace(data=Counted())


def test_the_same_figures_as_the_service_for_the_cost_of_a_trade() -> None:
    ctx, day = given(), date(2026, 1, 5)
    bought, _ = bill(ctx, FLAT, "IN", "delivery", "buy", D(1500), 100, day)
    sold, _ = bill(ctx, FLAT, "IN", "delivery", "sell", D(1600), 100, day)
    # As in test_true_cost_adds_up_and_the_break_even_pays_every_charge.
    assert (bought.total, sold.total) == (D("201.54"), D("189.39"))
    assert bought.lines == {
        "Brokerage": D(20), "STT": D(150), "Exchange charge": D("4.46"), "SEBI fee": D("0.15"),
        "Stamp duty": D("22.50"), "Depository charge": D(0), "GST": D("4.43"),
    }  # fmt: skip
    # 20 + 160 + 4.75 + 0.16 + 3.50, and GST on 28.41.
    plan = Costs(broker={"flat": 20})
    sold, notes = bill(ctx, plan, "IN", "delivery", "sell", 1600.0, 100, day)
    assert sold.total == D(20) + 160 + D("4.75") + D("0.16") + D("3.50") + D("5.11")
    assert any("CDSL" in n for n in notes)


def test_no_plan_of_a_broker_is_said() -> None:
    _, notes = bill(given(), Costs(), "IN", "delivery", "buy", 100, 10, date(2026, 1, 5))
    assert any("Brokerage is counted as zero" in n for n in notes)


def test_each_day_has_the_rates_of_its_own_time() -> None:
    ctx = given(start=date(2024, 10, 1))
    fake, name = ctx.data, NAMES["delivery"]["stt_buy"]
    fake._rules[name] = []
    fake.set_rule(name, 0.1, start=date(2024, 10, 1), end=date(2025, 3, 31))
    fake.set_rule(name, 0.2, start=date(2025, 4, 1))

    def stt(day: date) -> D:
        return bill(ctx, FLAT, "IN", "delivery", "buy", 1000, 10, day)[0].lines["STT"]

    assert stt(date(2025, 3, 31)) == 10 and stt(date(2025, 4, 1)) == 20
    assert stt(date(2025, 3, 31)) == 10 and stt(date(2024, 10, 1)) == 10
    before = fake.asked
    for day in (date(2025, 1, 1), date(2025, 6, 1), date(2024, 12, 1), date(2026, 6, 1)):
        stt(day)
    assert fake.asked == before, "one tariff for each period is enough"


def test_older_orders_cost_what_the_oldest_rates_say_and_it_is_told() -> None:
    ctx, day = real(), date(2024, 10, 1)
    assert first_ruled_day(ctx, "IN", "delivery") == day
    assert first_ruled_day(ctx, "IN", "future") == day
    assert first_ruled_day(ctx, "US", "delivery") == date(2026, 4, 4)
    old, said = bill(ctx, FLAT, "IN", "delivery", "buy", 1500, 100, date(2018, 5, 2))
    then, plain = bill(ctx, FLAT, "IN", "delivery", "buy", 1500, 100, day)
    assert old == then and old.total > 150
    assert said == (
        "Charges before 01 Oct 2024 are counted at the rates of 01 Oct 2024; the older rates are "
        "not in the rule book.", *plain,
    )  # fmt: skip
    assert not any("older rates" in n for n in plain)
    _, last = bill(ctx, FLAT, "IN", "delivery", "buy", 1500, 100, date(2024, 9, 30))
    assert last == said


def test_the_rates_nobody_checked_are_named() -> None:
    _, notes = bill(real(), FLAT, "IN", "delivery", "buy", 1500, 100, date(2025, 6, 2))
    [said] = [n for n in notes if n.startswith("Not yet checked at the official page")]
    assert "Exchange charge" in said and "Securities transaction tax" not in said


def test_the_tax_on_a_future_changes_in_april_2026() -> None:
    ctx = real()

    def stt(day: date) -> D:
        return bill(ctx, FLAT, "IN", "future", "sell", 1000, 1000, day)[0].lines["STT"]

    assert [stt(date(2026, 3, 31)), stt(date(2026, 4, 1))] == [200, 500]
    assert stt(date(2023, 6, 1)) == 200  # The oldest day with every rate has 0.02%.


def test_us_fees() -> None:
    plan = Costs(broker={"per_share": "0.005"})
    sold, _ = bill(real(), plan, "US", "delivery", "sell", 110, 1000, date(2026, 6, 1))
    # As in test_us_costs_from_typed_fees: 5, 2.266 and 0.195, both rounded up to a cent.
    assert sold.lines == {"Commission": 5, "SEC fee": D("2.27"), "FINRA fee": D("0.20")}
    _, notes = bill(real(), plan, "US", "delivery", "sell", 110, 1000, date(2025, 6, 2))
    assert notes[0].startswith("Charges before 04 Apr 2026")
    with pytest.raises(CannotDo):
        bill(real(), plan, "US", "future", "sell", 110, 1000, date(2026, 6, 1))


def test_two_plans_and_two_runs_do_not_share_their_charges() -> None:
    ctx, day = given(), date(2026, 1, 5)
    dear = Costs(broker={"flat": 50, "depository": 0})
    one, _ = bill(ctx, FLAT, "IN", "delivery", "buy", 1500, 100, day)
    two, _ = bill(ctx, dear, "IN", "delivery", "buy", 1500, 100, day)
    assert two.lines["Brokerage"] - one.lines["Brokerage"] == 30
    other, _ = bill(given(stt_buy=1), FLAT, "IN", "delivery", "buy", 1500, 100, day)
    assert other.lines["STT"] == 1500 and one.lines["STT"] == 150


def test_the_depository_is_paid_once_a_day_for_each_name() -> None:
    ctx, day = given(), date(2026, 1, 5)
    for plan, dp in ((Costs(broker={"flat": 20, "depository": 15}), 15), (Costs(), D("3.50"))):

        def sold(again: bool, held: Costs = plan):
            return bill(ctx, held, "IN", "delivery", "sell", 1000, 5, day, sold_before=again)

        (first, notes), (second, same) = sold(False), sold(True)
        assert (first.lines["Depository charge"], second.lines["Depository charge"]) == (dp, 0)
        # Its GST goes with it, nothing else changes, and the notes stay.
        assert first.lines["GST"] > second.lines["GST"] and notes == same
        less = {"Depository charge", "GST"}
        assert {k: v for k, v in first.lines.items() if k not in less} == {
            k: v for k, v in second.lines.items() if k not in less
        }
        bought = [bill(ctx, plan, "IN", "delivery", "buy", 1000, 5, day, sold_before=b)[0]
                  for b in (False, True)]  # fmt: skip
        assert bought[0] == bought[1]
    plan = Costs(broker={"per_share": "0.005"})
    us = [bill(real(), plan, "US", "delivery", "sell", 110, 10, date(2026, 6, 1), sold_before=b)
          for b in (False, True)]  # fmt: skip
    assert us[0] == us[1]


def test_a_hole_in_the_rule_book_is_never_free() -> None:
    ctx = given(start=date(2024, 1, 1))
    name = NAMES["delivery"]["exchange"]
    ctx.data._rules[name] = []
    ctx.data.set_rule(name, 0.5, start=date(2024, 1, 1), end=date(2024, 3, 31))
    ctx.data.set_rule(name, 0.003, start=date(2024, 7, 1))
    assert first_ruled_day(ctx, "IN", "delivery") == date(2024, 7, 1)
    made, notes = bill(ctx, FLAT, "IN", "delivery", "buy", 1000, 100, date(2024, 5, 2))
    assert made.lines["Exchange charge"] == 3 and "older rates" in notes[0]


def test_without_any_rate_there_is_no_bill() -> None:
    ctx = given()
    ctx.data._rules[NAMES["delivery"]["gst"]] = []
    with pytest.raises(DataGap):
        bill(ctx, FLAT, "IN", "delivery", "buy", 1000, 100, date(2026, 1, 5))


def test_a_missing_depository_rate_is_said_and_stops_nothing() -> None:
    ctx = given()

    def rule(name: str, on: date | None = None, ask=ctx.data.rule):
        if name == DEPOSITORY:
            raise DataGap("unknown_rule", "the rule book has no such rule")
        return ask(name, on)

    ctx.data.rule = rule
    made, notes = bill(ctx, Costs(broker={"flat": 20}), "IN", "delivery", "sell", 1600, 100,
                       date(2026, 1, 5))  # fmt: skip
    assert made.lines["Depository charge"] == 0
    assert any("depository charge on a sale is left out" in n for n in notes)
    assert costs.first_ruled_day(ctx, "IN", "delivery") == date.min
