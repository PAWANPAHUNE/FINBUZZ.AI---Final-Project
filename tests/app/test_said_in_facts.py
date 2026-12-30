"""What a sum counts without having been told stands among its facts, not only in a note.

A model that retold "What will all charges be" wrote "depository charges are zero", although 3.50
rupees with GST were in the sum: the note said it, and no fact did.
"""

from __future__ import annotations

import pytest

from .fake_data import FakeData
from .service_help import run_capability

DEPOSITORY = "Depository charge for each share name sold, before GST"


@pytest.fixture
def facts(db, founder):
    def run(name: str, **given) -> dict:
        made = run_capability(db, founder, name, given, data=FakeData())["result"]
        assert made["payload"], made
        return {f["label"]: f for f in made["payload"]["facts"]}

    return run


COST = {"price": 1500, "quantity": 100, "exit_price": 1650}


def test_the_true_cost_says_which_charges_are_usual_and_which_were_entered(facts) -> None:
    usual = facts("risk.true_cost", **COST)
    assert "counted as zero" in usual["Brokerage"]["value"]
    assert usual[DEPOSITORY]["value"] == 3.5 and "CDSL alone" in usual[DEPOSITORY]["how"]
    assert "rule book" in usual["Rates of the taxes and exchange charges"]["value"]
    told = facts("risk.true_cost", **COST, broker={"flat": 20, "depository": 13})
    assert told["Brokerage"]["value"] == told[DEPOSITORY]["how"] == "as you entered it"
    assert told[DEPOSITORY]["value"] == 13
    assert DEPOSITORY not in facts("risk.true_cost", **COST, segment="intraday")


def test_a_us_trade_names_its_commission(facts) -> None:
    held = facts("risk.true_cost", **COST, market="US")
    assert "counted as zero" in held["Brokerage"]["value"] and DEPOSITORY not in held


@pytest.mark.parametrize(
    ("name", "given", "label"),
    [
        ("risk.position_size", {"account": 500000, "entry": 1500, "stop": 1425,
                                "risk_percent": 1}, DEPOSITORY),
        ("risk.futures_size", {"account": 1000000, "entry": 24000, "stop": 23900, "lot_size": 65},
         "Charges"),
        ("options.strategy", {"symbol": "NIFTY50", "spot": 24000, "strategy": "bull_call_spread",
                              "strikes": "24000; 24500", "premiums": "310; 120",
                              "expiry": "2027-01-26", "lot": 65}, "Brokerage"),
        ("sums.sip", {"monthly": 10000, "yearly_return": 12, "months": 120}, "Not taken off"),
    ],
)  # fmt: skip
def test_other_sums_say_it_too(facts, name, given, label) -> None:
    assert label in facts(name, **given)
