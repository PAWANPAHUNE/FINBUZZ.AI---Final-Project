"""Exposure, days to exit, moves and falls of the holdings a user enters."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from .fake_data import FakeData, weekdays
from .service_help import run_capability

START = date.today() - timedelta(287)
"""205 weekdays are 41 weeks: the made-up prices end in the last days, whatever day it is today."""


@pytest.fixture
def do(db, founder):
    def run(name: str, data=None, **given) -> dict:
        made = run_capability(db, founder, f"risk.{name}", given, data=data or FakeData())
        return made["result"] | {"reason": made["reason"]}

    return run


def answer(result: dict) -> dict:
    assert result["payload"], result["reason"]
    return result["payload"]["data"]


def row(symbol, quantity, price=None, **more) -> dict:
    return {"symbol": symbol, "quantity": quantity, "price": price, **more}


def market(days=205, **more) -> FakeData:
    fake = FakeData()
    fake.share("AAA", start=START, days=days, wiggle=1.5, seed=3, sector="IT")
    fake.share("BBB", start=START, days=days, wiggle=1, seed=4, sector="Banks")
    fake.share("NIFTY50", start=START, days=days, wiggle=1, seed=5, kind="index")
    return fake


def test_exposure_counts_cash_joins_double_rows_and_names_what_is_passed(do) -> None:
    rows = [row("AAA", 10, 100, sector="IT"), row("AAA", 10, 100), row("BBB", 10, 300, sector="IT")]
    data = answer(do("exposure", holdings=rows, cash=5000, most_position=30, most_sector=40))
    assert data["parts"] == {"AAA": 20, "BBB": 30} and data["sectors"] == {"IT": 50}
    # 30% is the limit itself, so only the sector is above.
    assert [p["what"] for p in data["passed"]] == ["sector"]
    assert data["hhi"] == pytest.approx(0.4**2 + 0.6**2)


def test_an_unknown_sector_is_never_a_pass(do) -> None:
    made = do("exposure", holdings=[row("AAA", 10, 100)], most_position=100)
    assert made["status"] == "partial" and "could be checked" in made["payload"]["headline"]


def test_a_fund_is_not_verified_whatever_its_label_says(do) -> None:
    fake = FakeData()
    fake.share("BANKBEES", kind="etf", sector="Financial services")
    fake.share("INFY")
    rows = [row("BANKBEES", 90, 100, sector="Banks"), row("INFY", 10, 100, sector="IT")]
    made = do("exposure", fake, holdings=rows, most_position=100, most_sector=35)
    data = answer(made)
    assert data["not_verified"] == ["BANKBEES"] and "Banks" not in data["sectors"]
    assert made["status"] == "partial" and "inside all" not in made["payload"]["headline"]
    assert "Contents not verified: BANKBEES" in str(made["payload"]["notes"])
    # Nobody knows this one, so the typed sector is no proof either.
    made = do("exposure", fake, holdings=[row("WHAT", 1, 100, sector="Banks")], most_position=100,
              most_sector=100)  # fmt: skip
    assert made["status"] == "partial" and "inside all" not in made["payload"]["headline"]


def test_a_share_without_a_price_stops_the_sum(do) -> None:
    made = do("exposure", market(), holdings=[row("AAA", 10, 100), row("CCC", 10)])
    assert made["payload"] is None and "CCC" in made["reason"]


def test_days_to_exit_uses_a_part_of_the_usual_volume(do) -> None:
    rows = [row("SMALL", 50000, 80, usual_volume=40000), row("BIG", 100, 80, usual_volume=1e6)]
    data = answer(do("days_to_exit", holdings=rows))
    assert data["days"] == {"SMALL": 13, "BIG": 1} and data["slow"] == ["SMALL"]


def test_days_to_exit_says_which_volume_is_not_known(do) -> None:
    fake = market()
    fake.share("DEAD", start=START, days=205, volume=0)
    # No trade for the last weeks of the period: its old volume helps nobody.
    fake.share("HALTED", start=START, days=180)
    names = {"DEAD", "NEW", "HALTED"}
    made = do("days_to_exit", fake, holdings=[row("AAA", 300000), *(row(n, 5) for n in names)])
    assert made["status"] == "partial"
    assert answer(made)["days"] == {"AAA": 3} and set(answer(made)["missing"]) == names


def test_moves_match_a_separate_calculation(do) -> None:
    fake = market()
    made = do("moves", fake, holdings=[row("AAA", 10, 100), row("BBB", 30, 100)])
    data = answer(made)

    a, b, index = (
        np.array([r.close for r in fake.bars(s, START).rows]) for s in ("AAA", "BBB", "NIFTY50")
    )
    mix = 0.25 * (a[1:] / a[:-1] - 1) + 0.75 * (b[1:] / b[:-1] - 1)
    ups = index[1:] / index[:-1] - 1
    assert data["volatility"] == pytest.approx(mix.std(ddof=1) * 252**0.5)
    assert data["var"] == pytest.approx(-np.sort(mix)[10] * 4000)  # 204 days: the 11th worst
    assert data["beta"] == pytest.approx(np.cov(mix, ups)[0, 1] / ups.var(ddof=1), abs=1e-3)
    assert sum(data["risk_shares"].values()) == pytest.approx(1)


def test_moves_say_how_much_of_the_value_they_cover(do) -> None:
    fake = market()
    fake.share("YOUNG", start=date.today() - timedelta(30), days=15)
    made = do("moves", fake, holdings=[row("AAA", 10, 100), row("YOUNG", 10, 100)], index="NONE")
    assert made["status"] == "partial" and answer(made)["covered"] == 0.5
    assert answer(made)["beta"] is None and "Beta is left out" in str(made["payload"]["notes"])


def test_the_worst_fall_and_the_way_back(do) -> None:
    line = [100, 120, 90, 100, 126]
    rows = [{"day": f"2026-01-0{n + 1}", "close": v} for n, v in enumerate(line)]
    data = answer(do("drawdown", values=rows))
    assert data["worst"] == -0.25 and data["now"] == 0
    assert (data["peak"], data["trough"], data["back"]) == (
        "2026-01-02",
        "2026-01-03",
        "2026-01-05",
    )
    assert do("drawdown", values=rows[::-1])["payload"] is None


def test_a_fall_that_is_nothing_is_not_written_with_a_minus(do) -> None:
    rows = [{"day": f"2026-01-{d:02d}", "close": 100 + d} for d in range(1, 9)]
    headline = do("drawdown", values=rows)["payload"]["headline"]
    assert "-0.00" not in headline and "0.00%" in headline


def test_a_fall_on_the_first_day_of_the_period_counts(do) -> None:
    fake = FakeData()
    closes = [100, 80, *(80 + n / 100 for n in range(140))]
    start = date.today() - timedelta(200)
    fake.share("UPCO", start=start, closes=closes)
    fake.share("NIFTY50", start=start, closes=closes)
    data = answer(do("moves", fake, holdings=[row("UPCO", 10, 100)], days=250))
    assert data["drawdown"] == pytest.approx(-0.2)


@pytest.mark.parametrize("close", [0, -5])
def test_a_last_price_of_nothing_is_a_missing_price(do, close) -> None:
    fake = FakeData()
    days = [d for d in weekdays(date.today() - timedelta(200), 200) if d <= date.today()]
    moving = [100.0 + n % 3 for n in range(len(days))]
    for symbol, last in (("GOOD", 100), ("BAD", close)):
        fake.share(symbol, start=days[0], closes=[*moving[: len(days) - 1], last])
    held = [row("GOOD", 10), row("BAD", 1000)]
    made = do("exposure", fake, holdings=held)
    assert made["payload"] is None and "BAD" in made["reason"]
    # The price is typed, but the changes come from the data.
    made = do("moves", fake, holdings=[row("GOOD", 10, 100), row("BAD", 10, 100)])
    text = str(made["payload"]) + made["reason"]
    assert made["status"] != "ok" and "BAD" in text
