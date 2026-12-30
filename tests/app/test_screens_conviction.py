# ruff: noqa: F811
"""The whole picture from five readings. The readings are stand-ins with the fields that part 8's
services return; the score comes from the original script and is worked out by hand here."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ConfigDict

from finbuzz import sandbox
from finbuzz.data.contracts import DataGap
from finbuzz.services import registry
from finbuzz.services.kit import Answer, Capability, Given
from finbuzz.upstream import source

from .fake_data import FakeData
from .memory_help import home  # noqa: F401
from .research_help import do, rows, world  # noqa: F401
from .test_screens_vcp import DAYS, drawn

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
DAY = DAYS[-1]
GOOD = {
    "market.breadth": {"score": 70, "zone": "Healthy", "above_200": 60, "above_50": 65},
    "market.uptrends": {"score": 60, "zone": "Bull", "warnings": [], "sectors": {}},
    "market.top_risk": {"score": 30, "safety": 70, "zone": "Early warning", "parts": {}},
    "macro.regime": {"regime": "broadening", "score": 80, "sureness": "moderate", "change": 40,
                     "missing": []},
    "market.follow_through": {"state": "follow-through", "status": "confirmed uptrend",
                              "dual": True, "quality": 80, "days_since": 10, "label": "Strong"},
}  # fmt: skip
SPREAD, PARTS = "How the original would spread the money", "The parts of the score"


class Any(Given):
    model_config = ConfigDict(extra="allow")


@pytest.fixture
def readings(monkeypatch) -> dict[str, dict]:
    """The stand-ins. A test may change them. An exception instead of values is raised."""
    held = {k: dict(v) for k, v in GOOD.items()}
    real = registry.get

    def get(name: str):
        if name not in held:
            return None if name.startswith(("market.", "macro.", "sectors.")) else real(name)

        def run(ctx, given) -> Answer:
            data = held[name]
            if isinstance(data, Exception):
                raise data
            own = {"status": data.pop("status_of_answer")} if "status_of_answer" in data else {}
            if own:
                own["reason_code"] = "made_up"
            return Answer(headline="made up", data={"day": DAY, **data}, as_of=DAY, **own)

        return Capability(name, "Stand-in", name, "made up", Any, run)

    monkeypatch.setattr(registry, "get", get)
    return held


@pytest.fixture
def market() -> FakeData:
    fake = FakeData(today=date(2025, 12, 1))
    fake.bars_of("M&M", drawn())
    fake.bars_of("FALLING", drawn([(100, 0), (50, len(DAYS) - 1)]))
    fake.share("NIFTY50", start=DAYS[0], days=len(DAYS), price=100, trend=0.02, kind="index")
    fake.index("NIFTY50", ["M&M", "FALLING"], since=date(2024, 1, 1))
    return fake


ASK = {"index": "NIFTY50", "on": DAY.isoformat(), "setups": False}


def whole(do, market, **more) -> dict:
    run = do("screens.conviction", {**ASK, **more}, data=market)
    assert run["result"] and run["result"]["payload"], run["reason"]
    return run


def test_the_score_by_hand(do, market, readings):
    run = whole(do, market)
    held = {r[0]: r[1] for r in rows(run, PARTS)}
    # Breadth and uptrends (70 + 60) / 2. Top risk 100 - 30. Rally 80 + (80 - 50) x 0.2 + 5 for
    # both indices. Kind of market 85 + (40 - 50) x 0.2.
    assert held["Breadth and uptrends"] == 65 and held["Safety from a top"] == 70
    assert held["A confirmed rally"] == 91 and held["Kind of market"] == 83
    # 70, 60, 70, 40 and 80 lie 13.56 apart on average: 100 - 13.56 x 3.33.
    assert held["How far the readings agree"] == pytest.approx(54.8)
    assert held["Themes"] is None and held["Good setups in shares"] is None
    # Weights 18, 18, 12, 18 and 12 of the 78 that are left.
    score = (65 * 18 + 70 * 18 + 91 * 12 + 83 * 18 + 54.8 * 12) / 78
    data = run["result"]["payload"]["data"]
    assert data["score"] == pytest.approx(score, abs=0.05) and data["zone"] == "sure"
    assert sum(r[1] for r in rows(run, SPREAD)) == pytest.approx(100)
    # Two parts were not counted, and the first line says so.
    assert run["result"]["status"] == "partial"
    assert "Only 5 of 7 parts" in run["result"]["payload"]["headline"]


def test_nothing_about_borrowing_or_a_quarter_in_one_share(do, market, readings):
    text = str(whole(do, market)["result"]["payload"]).lower()
    assert "leverage" not in text and "swing hard" not in text and "single position" not in text


@pytest.mark.parametrize("name", GOOD)
def test_without_one_of_the_five_there_is_no_score(do, market, readings, name):
    readings[name] = DataGap("no_prices", "no prices of that day")
    run = do("screens.conviction", ASK, data=market)
    assert (run["result"] or {}).get("payload") is None
    assert "no prices of that day" in run["reason"] and "five readings" in run["reason"]


def test_a_copy_without_part_8_says_what_is_missing(do, market, readings):
    readings.clear()
    run = do("screens.conviction", ASK, data=market)
    assert run["reason"].count("does not have that reading yet") == 5


def test_an_unsure_kind_of_market_an_old_reading_and_a_strange_word_are_not_used(
    do, market, readings
):
    readings["macro.regime"] |= {"sureness": "very low", "without": "bonds"}
    assert "too few signs agree" in do("screens.conviction", ASK, data=market)["reason"]
    readings["macro.regime"] |= {"sureness": "high", "regime": "sideways"}
    assert "a word nobody here knows" in do("screens.conviction", ASK, data=market)["reason"]
    readings["macro.regime"] |= GOOD["macro.regime"]
    readings["market.breadth"] |= {"status_of_answer": "stale"}
    assert "its figures are old" in do("screens.conviction", ASK, data=market)["reason"]


def test_readings_of_two_days_are_not_mixed(do, market, readings):
    readings["market.breadth"] |= {"day": DAYS[-2]}
    assert "different days" in do("screens.conviction", ASK, data=market)["reason"]


def test_themes_and_setups_count_when_they_are_there(do, market, readings):
    readings["sectors.themes"] = {"score": 60, "themes": {
        "Defence": {"heat": 80, "move": 5.0, "stage": "Early", "age": 10},
        "Paper": {"heat": 40, "move": -2.0, "stage": "Exhausting", "age": 90},
    }}  # fmt: skip
    run = whole(do, market, setups=True)
    held = {r[0]: r[1] for r in rows(run, PARTS)}
    # One rising theme with a heat of 80: 80 x 0.7, 5 for an early one, 3 for a hot one, 8 off for
    # one near its end.
    assert held["Themes"] == 56
    assert held["Good setups in shares"] > 0 and rows(run, "Not counted") == []
    assert run["result"]["status"] == "ok"


def test_a_day_without_a_follow_through_day_is_a_state(do, market, readings):
    readings["market.follow_through"] = {
        "state": "no signal",
        "status": "",
        "dual": False,
        "quality": None,
        "days_since": None,
        "label": None,
    }
    held = {r[0]: r[1] for r in rows(whole(do, market), PARTS)}
    assert held["A confirmed rally"] == 40
