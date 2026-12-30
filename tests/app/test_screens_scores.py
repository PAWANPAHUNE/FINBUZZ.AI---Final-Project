# ruff: noqa: F811
"""Factor scores and safety flags, against places and flags found by hand."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz.data.contracts import Bar
from finbuzz.services.screens.factors import places

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401

START = date(2024, 1, 1)
DAYS = weekdays(START, 340)
ON = DAYS[-1].isoformat()


def test_places_share_a_tie():
    assert places({"A": 1, "B": 5, "C": 5, "D": 9}) == {"A": 0, "B": 50, "C": 50, "D": 100}
    assert places({"A": 1}) == {}


@pytest.fixture
def seven() -> FakeData:
    fake = FakeData(today=date(2025, 7, 1))
    for n in range(7):
        symbol = f"S{n}"
        # Rises by n thousandths a day: the momentum order is S0 to S6.
        fake.share(symbol, start=START, closes=[100 * (1 + n / 1000) ** d for d in range(340)])
        for name, value in {"net_profit": 10 + n, "equity": 100, "shares": 10}.items():
            fake.figure(symbol, name, date(2024, 3, 31), value, known_on=date(2024, 5, 30),
                        unit="shares" if name == "shares" else "INR")  # fmt: skip
    fake.index("NIFTY50", [f"S{n}" for n in range(7)], since=START)
    return fake


def test_factor_places_and_what_worked(do, seven):
    run = do("screens.factors", {"index": "NIFTY50", "on": ON}, data=seven)
    held = run["result"]["payload"]["data"]
    assert [held["scores"][f"S{n}"]["Momentum"] for n in range(7)] == [
        pytest.approx(100 * n / 6) for n in range(7)]  # fmt: skip
    assert held["scores"]["S6"]["Quality"] == 100 and held["scores"]["S0"]["Size"] == 100
    # The best third by momentum is S6 and S5, the worst S0 and S1. 91 days before is 65 sessions.
    then = next(d for d in reversed(DAYS) if (DAYS[-1] - d).days >= 91)
    past = len(DAYS) - 1 - DAYS.index(then)
    rise = [100 * ((1 + n / 1000) ** past - 1) for n in range(7)]
    by_hand = (rise[6] + rise[5]) / 2 - (rise[0] + rise[1]) / 2
    assert held["worked"]["Momentum"] == pytest.approx(by_hand)


def test_a_missing_figure_gives_no_full_score(do, seven):
    seven._figures = [f for f in seven._figures if (f[1], f[2].name) != ("S6", "equity")]
    run = do("screens.factors", {"index": "NIFTY50", "on": ON}, data=seven)
    row = next(r for r in rows(run, "Best score first, 100 is the best of the list")
               if r[0] == "S6")  # fmt: skip
    assert row[1] is None and "quality" in row[-1]
    assert run["result"]["reason_code"] == "missing_figures"


def test_flags_by_hand(do):
    fake = FakeData(today=date(2025, 7, 1))
    # Six days that end 5% higher at the high of the day, then nothing for four days.
    price, made = 100.0, []
    for n, day in enumerate(DAYS[-130:]):
        if 100 <= n < 106:
            price *= 1.05
        made.append(Bar(day=day, open=price, high=price, low=price * 0.99, close=price,
                        volume=0 if 110 <= n < 114 else 1000))  # fmt: skip
    fake.bars_of("THIN", made)
    fake.share("LARGE", start=START, days=340, price=100, volume=5_000_000, sector="Industrials")
    fake.share("THIN2", start=START, days=5)
    for name, value in {"net_profit": 5, "operating_cash_flow": 4, "equity": 10,
                        "total_debt": 30}.items():  # fmt: skip
        fake.figure("LARGE", name, date(2024, 3, 31), value, known_on=date(2024, 5, 30))
    given = {"symbols": ["THIN", "LARGE", "THIN2"], "on": ON, "under_watch": ["LARGE"]}
    run = do("screens.safety", given, data=fake)
    held = run["result"]["payload"]["data"]
    assert held["flags"]["LARGE"] == ["debt is 3.00 times the equity",
                                      "on the surveillance list you gave"]  # fmt: skip
    assert held["flags"]["THIN"] == ["only 0.01 crore traded a day",
                                     "no trade on 4 of the last 120 days",
                                     "6 closes at a daily limit"]  # fmt: skip
    assert len(held["unknown"]["THIN"]) == 2 and "THIN2" in held["left_out"]


def test_without_a_list_surveillance_is_not_called_fine(do):
    fake = FakeData(today=date(2025, 7, 1))
    fake.share("LARGE", start=START, days=340, volume=5_000_000)
    run = do("screens.safety", {"symbols": ["LARGE"], "on": ON}, data=fake)
    assert run["result"]["status"] == "partial"
    assert "Exchange surveillance was not checked" in run["result"]["payload"]["notes"][0]
