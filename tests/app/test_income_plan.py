"""Income of a year and dividends used to buy more, by hand."""

# ruff: noqa: F811
from __future__ import annotations

from datetime import date as D

import pytest

from finbuzz.services.income import plan

from .fake_data import FakeData
from .service_help import run_capability

TODAY = D(2026, 12, 24)


@pytest.fixture
def fake(monkeypatch) -> FakeData:
    monkeypatch.setattr(plan, "local_day", lambda market: TODAY)
    made = FakeData(today=TODAY)
    made.share("AAA", start=D(2024, 1, 1), days=776, price=100)
    made.share("BBB", start=D(2024, 1, 1), days=776, price=50)
    for year in (2024, 2025, 2026):
        made.dividend("AAA", D(year, 7, 10), 4)
        made.dividend("BBB", D(year, 8, 5), 1)
        if year < 2026:
            made.dividend("AAA", D(year + 1, 2, 5), 2)
    made.bonus("BBB", D(2026, 10, 1), 2)
    made.event("dividend", D(2027, 2, 4), "Interim dividend of 2", "AAA")
    return made


def ask(db, founder, name, data, **given):
    run = run_capability(db, founder, f"income.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


def fact(result, label):
    return next(f["value"] for f in result["payload"]["facts"] if f["label"] == label)


def test_a_year_of_income_by_hand(db, founder, fake):
    result = ask(db, founder, "plan", fake, holdings="AAA, 100, 80\nBBB, 200", top_rate=30)
    # AAA: 100 x (2 + 4) = 600. BBB: 200 x 0.5 after the 1:1 bonus = 100.
    assert fact(result, "Dividends of a year") == 700
    # 100 x 100 + 200 x 25 = 15,000.
    assert fact(result, "Yield on today's value") == 4.67
    assert fact(result, "Left after tax") == round(700 * (1 - 0.312), 2)
    share = next(t for t in result["payload"]["tables"] if t["title"] == "By share")["rows"][0]
    assert share[:7] == ["AAA", 100, 6, 600, 6, 7.5, 85.71]
    months = result["payload"]["charts"][0]["series"]["Before tax"]
    assert (months[1], months[6], months[7]) == (200, 400, 100)
    coming = result["payload"]["tables"][1]["rows"]
    assert coming == [["AAA", "2027-02-04", "Interim dividend of 2"]]
    assert any("AAA pays more than" in n for n in result["payload"]["notes"])


def test_a_share_without_data_is_named_and_not_a_zero(db, founder, fake):
    result = ask(db, founder, "plan", fake, holdings="AAA, 100\nNONE, 5")
    assert result["status"] == "partial"
    assert "1 of your holdings could not be counted" in result["payload"]["headline"]
    assert "NONE" in result["payload"]["data"]["missing"]


def test_tax_taken_off_is_said_above_the_free_amount(db, founder, fake):
    result = ask(db, founder, "plan", fake, holdings="AAA, 2000")
    assert any("AAA: 10% is taken off" in n for n in result["payload"]["notes"])


def test_buying_more_by_hand(db, founder, fake):
    result = ask(db, founder, "reinvest", fake, symbol="BBB", quantity=1000, start="2025-01-01",
                 top_rate=0)  # fmt: skip
    # 1,000 on 4 Sep 2025 buys 20 at 50. 1,020 on 4 Sep 2026 buys 20 and leaves 20.
    # The bonus makes 2,080 shares at 25; without buying 2,000 and 2,000 rupees.
    assert fact(result, "Value with buying more") == 2080 * 25 + 20
    assert fact(result, "Value with the money kept") == 2000 * 25 + 2000


def test_a_start_before_the_first_price_is_refused(db, founder, fake):
    given = {"symbol": "BBB", "quantity": 1, "start": "2020-01-01"}
    run = run_capability(db, founder, "income.reinvest", given, data=fake)
    assert "later first day" in run["reason"]
