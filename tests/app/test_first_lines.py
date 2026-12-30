"""A figure that rests on something missing says so in the first line, and the result is partial."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.funds import mine
from finbuzz.services.income import bonds, us_tax

from .fake_data import FakeData
from .service_help import run_capability
from .test_options_plans import END, TODAY, today  # noqa: F401


@pytest.fixture(autouse=True)
def other_days(monkeypatch):
    for module in (bonds, us_tax, mine):
        monkeypatch.setattr(module, "local_day", lambda market: TODAY)


def data():
    fake = FakeData(today=TODAY)
    for symbol, price in (("BIGIT", 1500), ("INFY", 1500)):
        fake.share(symbol, start=D(2024, 12, 2), days=538, price=price, wiggle=0.8)
    fake.share("NIFTY50", kind="index", start=D(2024, 12, 2), days=538, price=24000, wiggle=0.8)
    fake.share("120503", kind="fund", name="Made Up Fund - Direct Plan - Growth", days=5)
    fake.fund("120503", [50.0] * 5, D(2026, 12, 17))
    return fake


BOND = "A, 1000, 8, 2030-06-15, {}"
PROTECT = {"symbol": "BIGIT", "spot": 1500, "shares": 800, "expiry": END, "lot": 400,
           "put_strike": 1425, "call_strike": 1575, "call_price": 25}  # fmt: skip
SPREAD = {"symbol": "NIFTY50", "spot": 24000, "expiry": END, "lot": 65,
          "strikes": "24000; 24500", "strategy": "bull_call_spread", "volatility": 15}  # fmt: skip
PUT = {"symbol": "BIGIT", "spot": 1500, "expiry": END, "lot": 400}
CASES = [
    ("funds.mine", {"holdings": "120503, 10\n999999, 5"}, "999999"),
    ("goals.net_worth", {"own": "Flat, property, 100", "owe": "Card, 50\nCar, 40, 9"}, "Card"),
    ("options.protect", PROTECT, "price of the put was worked out"),
    ("options.strategy", SPREAD, "2 of its prices were worked out"),
    ("options.expiry", PUT | {"positions": "sell, call, 1510, 25, 1"},
     "deliver 400 shares that you do not own"),
    ("options.expiry", PUT | {"positions": "sell, put, 1510, 25, 1", "cash": 1000},
     "pay ₹6,04,000 for shares"),
    ("options.hedge", {"holdings": "INFY, 4000\nNOBODY, 10", "expiry": END, "lot": 65,
                       "future_price": 24120}, "NOBODY"),
    ("options.currency", {"pair": "USDINR", "amount": 50000, "due": "2027-01-20", "spot": 90,
                          "direction": "pay", "agreed": True}, "today's rate"),
    ("income.us_tax", {"holdings": "JNJ"}, "1 stay open"),
]  # fmt: skip


@pytest.mark.parametrize(("name", "given", "says"), CASES)
def test_the_first_line_says_what_is_missing(db, founder, name, given, says):
    run = run_capability(db, founder, name, given, data=data())
    assert run["result"]["payload"], (run["reason"], run["result"]["reason_code"])
    assert says in run["result"]["payload"]["headline"], run["result"]["payload"]["headline"]
    assert run["result"]["status"] == "partial" and run["result"]["reason_code"]


def test_the_kind_of_a_us_holding_is_never_taken_as_a_stock(db, founder):
    run = run_capability(db, founder, "income.us_tax", {"holdings": "O, , taxable, days: 75"},
                         data=data())["result"]["payload"]  # fmt: skip
    assert run["headline"].startswith("For someone taxed in the United States 0 of 1")
    assert "write what it is" in run["tables"][0]["rows"][0][-1]


def test_a_common_stock_is_told_about_the_longer_time_of_preferred(db, founder):
    why = {}
    for more in ("", ", preferred: no", ", preferred: yes"):
        run = run_capability(
            db,
            founder,
            "income.us_tax",
            {"holdings": f"JNJ, stock, taxable, days: 75{more}"},
            data=data(),
        )
        why[more] = run["result"]["payload"]["tables"][0]["rows"][0]
    assert why[""][4] == us_tax.QUALIFIED and "Preferred stock can need more" in why[""][-1]
    assert "Preferred" not in why[", preferred: no"][-1]
    assert (
        why[", preferred: yes"][4] == us_tax.OPEN and "long_period" in why[", preferred: yes"][-1]
    )
