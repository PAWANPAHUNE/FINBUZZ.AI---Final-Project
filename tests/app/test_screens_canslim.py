# ruff: noqa: F811
"""CANSLIM on made-up shares whose growth, highs and score were worked out by hand."""

from __future__ import annotations

from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import DataGap, Figure
from finbuzz.services.screens import earnings
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, rows, typed, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
START = date(2024, 6, 3)
DAYS = weekdays(START, 320)
QUARTERS = [date(2024, 9, 30), date(2024, 12, 31), date(2025, 3, 31), date(2025, 6, 30),
            date(2025, 9, 30)]  # fmt: skip
YEARS = [date(2022, 3, 31), date(2023, 3, 31), date(2024, 3, 31), date(2025, 3, 31)]
ASK = {"symbols": ["M&M", "SLOW"], "on": "2025-08-20"}
TITLE = "Scores, best first"


def results(fake: FakeData, symbol: str, quarters: list, years: list) -> None:
    ends = [date(2024, 6, 30), *QUARTERS[:-1]]
    for period, days, values in (("quarter", ends, quarters), ("year", YEARS, years)):
        for end, value in zip(days, values, strict=True):
            known = date(end.year + (end.month > 10), (end.month + 1) % 12 + 1, 10)
            for name, times in (("eps", 1), ("revenue", 100), ("net_profit", 50)):
                amount = value * times
                fake.figure(symbol, name, end, amount, known_on=known, period=period)


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.share("M&M", start=START, days=320, trend=0.25, wiggle=1)
    fake.share("SLOW", start=START, days=320, trend=-0.05, wiggle=1, seed=5)
    fake.share("NIFTY50", start=START, days=320, trend=0.05, kind="index")
    results(fake, "M&M", [10, 11, 12, 13, 16], [20, 26, 34, 45])
    results(fake, "SLOW", [10, 10, 10, 10, 10], [20, 19, 21, 20])
    return fake


def test_growth_is_that_of_the_same_quarter_a_year_before(do, market):
    owned = typed("screens.canslim", "institutions", "M&M, 120, 45.0\nSLOW, 80, 35")
    run = do("screens.canslim", {**ASK, "institutions": owned}, data=market)
    assert run["result"]["payload"], run["reason"]
    best, slow = rows(run, TITLE)
    assert best[0] == "M&M" and slow[0] == "SLOW"
    # Profit and sales are 16 against 10, so 60% more, the best step of the original's table; the
    # yearly growth is (45/20)^(1/3) - 1 = 31%, 70 points, and 10 for no year of decline.
    assert best[3] == 100 and best[4] == 80 and slow[3] == 0
    # The weights of the original: 15, 20, 15, 15, 20, 10 and 5 percent.
    market_score = next(
        f["value"] for f in run["result"]["payload"]["facts"] if f["label"].startswith("Market sc")
    )
    whole = sum(w * s for w, s in zip((15, 20, 15, 15, 20, 10, 5), [*best[3:9], market_score],
                                      strict=True)) / 100  # fmt: skip
    assert best[1] == pytest.approx(whole, abs=0.06)


def test_without_institutions_there_is_no_grade(do, market):
    run = do("screens.canslim", ASK, data=market)
    assert run["result"]["status"] == "partial"
    for row in rows(run, TITLE):
        assert row[1].startswith("at least") and row[2] == "no grade" and row[8] == "not known"


def test_a_result_published_later_is_not_used(do, market):
    market.figure("M&M", "eps", date(2025, 6, 30), 99, known_on=date(2025, 8, 25), period="quarter")
    before = do("screens.canslim", ASK, data=market)
    assert rows(before, TITLE)[0][3] == 100
    early = do("screens.canslim", {**ASK, "on": "2025-08-05"}, data=market)
    # On that day the quarter to June was not out, and only four quarters are known.
    assert early["result"]["payload"] is None and "4 quarters" in early["reason"]


@pytest.mark.parametrize("restated", [True, False])
def test_a_split_between_the_results_changes_nothing(do, market, restated):
    plain = do("screens.canslim", ASK, data=market)
    market.split("M&M", date(2025, 5, 2), 5)
    market._figures = [
        (m, s, f.model_copy(update={"value": f.value / 5}))
        if s == "M&M" and f.name == "eps" and (restated or f.period_end > date(2025, 5, 2))
        else (m, s, f)
        for m, s, f in market._figures
    ]
    split = do("screens.canslim", ASK, data=market)
    assert rows(split, TITLE)[0][3:5] == rows(plain, TITLE)[0][3:5]


def test_quarters_in_two_currencies_are_not_compared():
    rows = [Figure(name=n, period_end=end, period="quarter", value=1, known_on=end, unit=unit,
                   source=FakeData().ref("figures"))
            for end, unit in ((date(2025, 3, 31), "INR"), (date(2024, 12, 31), "USD"))
            for n in ("eps", "revenue")]  # fmt: skip
    with pytest.raises(DataGap, match="more than one currency"):
        earnings._of("quarter", rows, [], date(2025, 5, 1))
