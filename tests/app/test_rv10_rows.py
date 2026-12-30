"""Review of part 10: what a normal person types into the line boxes, and money sizes."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from finbuzz.services import held
from finbuzz.services.goals.plan import PlanInput
from finbuzz.services.goals.worth import WorthInput
from finbuzz.services.options.expiry import ExpiryInput
from finbuzz.services.options.strategy import StrategyInput


class H(BaseModel):
    holdings: held.HOLDINGS


def read(make, **kw):
    try:
        return make(**kw)
    except ValidationError as e:
        return str(e)


def test_holding_with_a_missing_space():
    got = read(H, holdings="INFY, 100,1450")
    assert isinstance(got, str) or got.holdings[0].quantity == 100


def test_holding_without_space_four_digits():
    got = read(H, holdings="INFY, 10,1450.50")
    assert isinstance(got, str) or got.holdings[0].quantity == 10


def test_goal_with_a_missing_space():
    got = read(PlanInput, goals="House, 2500000,6")
    assert isinstance(got, str) or got.goals[0].cost == 2500000


def test_net_worth_with_a_missing_space():
    got = read(WorthInput, own="Savings, cash, 150000", owe="Home loan, 3200000,8.5, 41000")
    assert isinstance(got, str) or got.owe[0].left == 3200000


def test_leg_with_a_missing_space():
    got = read(StrategyInput, legs="sell, call, 24500,85, 1", expiry=date(2027, 1, 26))
    assert isinstance(got, str) or got.legs[0].strike == 24500


def test_expiry_leg_with_a_missing_space():
    got = read(
        ExpiryInput, symbol="NIFTY50", positions="sell, call, 24500,12, 2", expiry=date(2027, 1, 26)
    )
    assert isinstance(got, str) or got.positions[0].strike == 24500


@pytest.mark.parametrize("text", ["25 lakhs", "25L", "2.5 Cr", "50k", "25,00,000"])
def test_usual_ways_to_write_money(text):
    got = read(PlanInput, goals=f"House, {text}, 6")
    want = {
        "25 lakhs": 2500000,
        "25L": 2500000,
        "2.5 Cr": 25000000,
        "50k": 50000,
        "25,00,000": 2500000,
    }[text]
    assert not isinstance(got, str) and got.goals[0].cost == Decimal(want)
