"""The three dividend screens against the original scripts, on the same made-up companies."""

# ruff: noqa: F811
from __future__ import annotations

import importlib.util
import sys
from datetime import date as D
from datetime import timedelta
from pathlib import Path

import pytest

from finbuzz.services.income import screens
from finbuzz.services.saving import local_day

from .fake_data import FakeData, weekdays
from .service_help import run_capability

SKILLS = Path(__file__).parents[2] / "upstream/claude-trading-skills/skills"
here = pytest.mark.skipif(not SKILLS.exists(), reason="the upstream copy is not here")
TODAY = local_day("US")
"""These shares are American. In India the day begins half a day earlier."""
CLOSES = 1700
# growth of the dividend %, dividend of the last whole year, price, last month's fall %, then for
# the newest year in millions: revenue, profit, shares, equity, debt, current assets and
# liabilities, cash from the business, spent. Everything grew by `rise` % a year.
SHAPES = {
    "FINE": (14, 4.0, 90, 6, 1000, 150, 20, 1100, 300, 500, 300, 220, 40, 8),
    "SLOW": (4.5, 4.0, 90, 0, 1000, 150, 20, 1100, 300, 500, 300, 220, 40, 6),
    "FAST": (25, 2.0, 60, 9, 2000, 420, 60, 1900, 200, 900, 300, 500, 60, 18),
    "DEAR": (15, 1.2, 100, 7, 800, 90, 40, 300, 100, 300, 200, 120, 30, 9),
    "OWES": (13, 4.0, 90, 7, 1000, 150, 20, 1000, 2600, 500, 300, 220, 40, 8),
    "THIN": (12.5, 5.0, 80, 7, 1000, 110, 20, 1100, 300, 500, 300, 130, 60, 5),
    "LESS": (14, 4.0, 90, 6, 1000, 150, 20, 1100, 300, 500, 300, 220, 40, -4),
    "OVER": (16, 3.6, 84, 5, 1000, 180, 20, 1500, 200, 700, 300, 260, 40, 11),
}  # fmt: skip


def closes_of(price: float, fall: float) -> list[float]:
    """Up and down by turns, then a fall over the last ten days."""
    steady = [price * (1.02 if n % 2 else 1.0) for n in range(CLOSES - 10)]
    return steady + [price * (1 - fall / 100 * (n + 1) / 10) for n in range(10)]


def payments(growth: float, last_year: float) -> list[tuple[D, float]]:
    """Four a year for seven years. The last whole calendar year adds up to `last_year`."""
    rows = []
    for back in range(7, -1, -1):
        year = TODAY.year - back
        each = round(last_year / 4 * (1 + growth / 100) ** (1 - back), 4)
        rows += [(D(year, m, 10), each) for m in (2, 5, 8, 11) if D(year, m, 10) <= TODAY]
    return rows


@pytest.fixture(scope="module")
def data() -> FakeData:
    fake = FakeData(today=TODAY)
    start = TODAY - timedelta(CLOSES * 7 // 5 + 30)
    count = len([d for d in weekdays(start, CLOSES + 60) if d <= TODAY])
    for name, shape in SHAPES.items():
        growth, dps, price, fall, *money, rise = shape
        path = [price] * (count - CLOSES) + closes_of(price, fall)
        fake.share(name, start=start, closes=path, market="US", sector="Industrials",
                   industry="Machinery")  # fmt: skip
        for day, amount in payments(growth, dps):
            fake.dividend(name, day, amount, market="US")
        for back in range(4):
            end = D(TODAY.year - 1 - back, 6, 30)
            for field, value in statement(name, back).items():
                fake.figure(name, field, end, value, known_on=end + timedelta(60), market="US",
                            unit="USD")  # fmt: skip
    return fake


def statement(name: str, back: int) -> dict[str, float]:
    shape = SHAPES[name]
    revenue, profit, shares, equity, debt, assets, owed, cash, spent, rise = shape[4:]
    by = (1 + rise / 100) ** -back
    return {
        "revenue": revenue * by, "net_profit": profit * by, "shares": shares, "equity": equity,
        "total_debt": debt, "current_assets": assets, "current_liabilities": owed,
        "operating_cash_flow": cash * by, "capex": -spent * by,
        "dividends_paid": -shape[1] * shares,
    }  # fmt: skip


# The original scripts


def last_close(data: FakeData, name: str) -> float:
    return data.bars(name, D(2000, 1, 1), market="US").last.close


class Provider:
    """What the paid data service would answer about the same companies."""

    rate_limit_reached = False
    _last_error = None
    plan_restricted_ratios_skipped = 0

    def __init__(self, key: str) -> None:
        self.data = FakeProvider.data

    def screen_stocks(self, **limits) -> list[dict]:
        rows = []
        for name in SHAPES:
            now, price = statement(name, 0), self.price(name)
            pe, pb = (price * now["shares"] / now[n] for n in ("net_profit", "equity"))
            if pe <= limits.get("pe_max", 1e9) and pb <= limits.get("pb_max", 1e9):
                rows.append({"symbol": name, "companyName": name, "price": price, "pe": pe,
                             "priceToBook": pb, "sector": "Industrials"})  # fmt: skip
        return rows

    def price(self, name: str) -> float:
        return last_close(self.data, name)

    def get_income_statement(self, name, limit=5):
        rows = [statement(name, b) for b in range(4)]
        return [{"revenue": r["revenue"], "netIncome": r["net_profit"],
                 "eps": r["net_profit"] / r["shares"]} for r in rows]  # fmt: skip

    def get_balance_sheet(self, name, limit=5):
        r = statement(name, 0)
        return [{"totalDebt": r["total_debt"], "totalStockholdersEquity": r["equity"],
                 "totalCurrentAssets": r["current_assets"],
                 "totalCurrentLiabilities": r["current_liabilities"]}]  # fmt: skip

    def get_cash_flow(self, name, limit=5):
        r = statement(name, 0)
        return [{"operatingCashFlow": r["operating_cash_flow"], "capitalExpenditure": r["capex"],
                 "dividendsPaid": r["dividends_paid"]}]  # fmt: skip

    def get_key_metrics(self, name, limit=5):
        r = statement(name, 0)
        worth = self.price(name) * r["shares"]
        return [{"roe": r["net_profit"] / r["equity"], "peRatio": worth / r["net_profit"],
                 "netProfitMargin": r["net_profit"] / r["revenue"],
                 "pbRatio": worth / r["equity"]}]  # fmt: skip

    def get_dividend_history(self, name):
        growth, dps = SHAPES[name][:2]
        return {"historical": [{"date": d.isoformat(), "dividend": a, "frequency": "Quarterly"}
                               for d, a in payments(growth, dps)[::-1]]}  # fmt: skip

    def get_historical_prices(self, name, days=30):
        rows = self.data.bars(name, D(2000, 1, 1), market="US").rows[-days:]
        return [{"close": r.close} for r in rows[::-1]]

    def get_company_profile(self, name):
        return {"sector": "Industrials"}


class FakeProvider:
    data: FakeData


def original(skill: str, script: str):
    folder = SKILLS / skill / "scripts"
    for name in ("dividend_history", "_price_bars", "fmp_client"):
        sys.modules.pop(name, None)
    sys.path.insert(0, str(folder))
    try:
        spec = importlib.util.spec_from_file_location(f"upstream_{script}", folder / f"{script}.py")
        made = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(made)
    finally:
        sys.path.remove(str(folder))
    made.FMPClient = Provider
    return made


def ask(db, founder, name, data, **given):
    given = {"symbols": list(SHAPES), "market": "US"} | given
    run = run_capability(db, founder, f"income.{name}", given, data=data)
    assert run["result"]["payload"], run["reason"]
    return run["result"]


@here
def test_cheap_dividend_shares_as_the_original(db, founder, data):
    FakeProvider.data = data
    theirs = original("value-dividend-screener", "screen_dividend_stocks")
    found = {r["symbol"]: r for r in theirs.screen_value_dividend_stocks("none")}
    ours = {
        r["symbol"]: r for r in ask(db, founder, "value_screen", data)["payload"]["data"]["passed"]
    }
    assert set(ours) == set(found) and len(found) >= 3
    for name, theirs in found.items():
        mine = ours[name]
        assert mine["score"] == pytest.approx(theirs["composite_score"], abs=0.11), name
        assert mine["dividend_yield"] == pytest.approx(theirs["dividend_yield"], abs=0.01)
        assert mine["dividend_growth"] == pytest.approx(theirs["dividend_cagr_3y"], abs=0.01)
        assert mine["rsi"] == pytest.approx(theirs["rsi"], abs=0.02)
        assert mine["payout"] == pytest.approx(theirs["payout_ratio"], abs=0.1)
        assert mine["steadiness"] == theirs["stability_score"]


@here
def test_growers_that_have_fallen_as_the_original(db, founder, data):
    FakeProvider.data = data
    theirs = original("dividend-growth-pullback-screener", "screen_dividend_growth_rsi")
    found = [(r["symbol"], r["composite_score"])
             for r in theirs.screen_dividend_growth_pullbacks("none")]  # fmt: skip
    result = ask(db, founder, "pullback_screen", data)["payload"]["data"]
    ours = [(r["symbol"], r["score"]) for r in result["passed"]]
    assert sorted(ours) == sorted(found) and len(found) >= 3
    assert "debt is twice" in str(result["failed"]["OWES"])


@here
def test_growers_in_order_as_the_original(db, founder, data):
    theirs = original("dividend-growth-ranker", "screen_dividend_growth")
    day = data.bars("FINE", D(2000, 1, 1), market="US").last.day
    snapshot = {
        "schema_version": "g1-snapshot/v1", "as_of": day.isoformat(), "profile": "custom",
        "collected_at": f"{TODAY + timedelta(1)}T00:00:00+00:00",
        "universe": {"name": "made up", "source": "test", "effective_date": day.isoformat(),
                     "complete": True, "members": list(SHAPES)},
        "securities": [
            {"symbol": name, "identity_verified": True,
             "price": {"date": day.isoformat(), "basis": "decision_date", "currency": "USD",
                       "source": "test", "close": last_close(data, name)},
             "dividends": {"source": "test", "complete": True, "coverage_start": "2000-01-01",
                           "coverage_end": day.isoformat(), "basis": "decision_date",
                           "basis_date": day.isoformat(),
                           "events": [{"ex_date": d.isoformat(), "amount": a}
                                      for d, a in payments(*shape[:2])]}}
            for name, shape in SHAPES.items()
        ],
    }  # fmt: skip
    report = theirs.screen_snapshot(snapshot)
    result = ask(db, founder, "growth_rank", data, on=str(day))["payload"]["data"]
    assert [r["symbol"] for r in result["passed"]] == [r["symbol"] for r in report["selected"]]
    assert result["cash"] == pytest.approx(report["summary"]["bil_weight"] * 100)
    for mine, other in zip(result["passed"], report["selected"], strict=True):
        assert mine["dividend_growth"] == pytest.approx(other["dividend_cagr_3y"] * 100)
        assert mine["dividend_yield"] == pytest.approx(other["dividend_yield_previous_year"] * 100)


# India


@pytest.fixture
def indian(monkeypatch) -> FakeData:
    monkeypatch.setattr(screens, "local_day", lambda market: D(2026, 12, 24))
    fake = FakeData(today=D(2026, 12, 24))
    for name, sector in (("AAA", "Technology"), ("BANK", "Financial Services"), ("WHO", "")):
        fake.share(name, start=D(2020, 1, 1), days=1900, price=100, sector=sector)
        # Interim in November and final in July. By calendar year the sums would be others.
        for year, interim, final in ((2020, 1, 2), (2021, 1, 3), (2022, 2, 3), (2023, 2, 4),
                                     (2024, 2, 5), (2025, 3, 6), (2026, 3, 7)):  # fmt: skip
            fake.dividend(name, D(year, 7, 10), final)
            if year < 2026:
                fake.dividend(name, D(year + 1, 2, 5), interim)
    return fake


def test_an_indian_year_a_bonus_and_a_bank(db, founder, indian):
    indian.bonus("AAA", D(2026, 8, 3), 2)
    result = ask(db, founder, "growth_rank", indian, symbols=["AAA", "BANK", "WHO"], market="IN")
    data = result["payload"]["data"]
    (first,) = data["passed"]
    # 2022-23: 3 + 2 = 5 and 2025-26: 6 + 3 = 9, halved by the bonus; the price is 50 now.
    assert first["dividend_growth"] == pytest.approx(((9 / 5) ** (1 / 3) - 1) * 100)
    assert first["dividend_yield"] == pytest.approx(9)
    assert "finance" in data["failed"]["BANK"][0]
    assert "may be a bank" in data["unknown"]["WHO"][0]
    assert result["status"] == "partial"


def test_a_special_is_asked_about_and_then_left_out(db, founder, indian):
    indian.dividend("AAA", D(2024, 1, 16), 40)
    result = ask(db, founder, "growth_rank", indian, symbols=["AAA"], market="IN")
    assert result["reason_code"] == "special_unclear"
    assert result["payload"]["data"]["failed"]["AAA"] == [
        "the dividend of one year was lower than the year before"
    ]
    result = ask(db, founder, "growth_rank", indian, symbols=["AAA"], market="IN",
                 specials="AAA, 2024-01-16")  # fmt: skip
    assert [r["symbol"] for r in result["payload"]["data"]["passed"]] == ["AAA"]
    assert result["status"] == "ok"


def test_without_company_figures_nothing_is_called_cheap(db, founder, indian):
    result = ask(db, founder, "value_screen", indian, symbols=["AAA"], market="IN")
    assert result["payload"]["data"]["passed"] == []
    assert any("price to earnings is not known" in w
               for w in result["payload"]["data"]["unknown"]["AAA"])  # fmt: skip


def test_a_past_day_sees_nothing_later(db, founder, indian):
    result = ask(db, founder, "growth_rank", indian, symbols=["AAA"], market="IN", on="2025-06-30")
    row = result["payload"]["data"]["passed"][0]
    # 2021-22: 3 + 1 = 4 and 2024-25: 5 + 2 = 7.
    assert row["dividend_growth"] == pytest.approx(((7 / 4) ** (1 / 3) - 1) * 100)
