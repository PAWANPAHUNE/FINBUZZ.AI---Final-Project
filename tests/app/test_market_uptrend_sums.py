"""The share of companies in an uptrend: hand-worked cases and the original script."""

from __future__ import annotations

import random

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import uptrend

from .market_help import original, report, sessions

HOME = "https://raw.githubusercontent.com/tradermonty/uptrend-dashboard/main/data"
SHEETS = {
    "Basic Materials": "sec_basicmaterials", "Communication Services": "sec_communicationservices",
    "Consumer Cyclical": "sec_consumercyclical", "Consumer Defensive": "sec_consumerdefensive",
    "Energy": "sec_energy", "Financial": "sec_financial", "Healthcare": "sec_healthcare",
    "Industrials": "sec_industrials", "Real Estate": "sec_realestate",
    "Technology": "sec_technology", "Utilities": "sec_utilities",
}  # fmt: skip


def wander(seed: int, count: int, on: pd.DatetimeIndex) -> pd.DataFrame:
    """SYNTHETIC: a ratio between 2% and 70% with its average, slope and trend."""
    chance = random.Random(seed)
    ratio, held, pull = chance.uniform(0.05, 0.5), [], 0.3
    for n in range(count):
        if n % 40 == 0:
            pull = chance.uniform(0.02, 0.65)
        ratio = min(0.7, max(0.02, ratio + 0.08 * (pull - ratio) + chance.gauss(0, 0.015)))
        held.append(round(ratio, 4))
    return uptrend.with_trend(pd.Series(held, on))


def texts(whole: pd.DataFrame, sectors: dict[str, pd.DataFrame]) -> tuple[str, str]:
    lines = ["worksheet,date,count,total,ratio,ma_10,slope,trend"]
    for sheet, rows in [("all", whole), *((SHEETS[n], r) for n, r in sectors.items())]:
        for day, r in rows.dropna().iterrows():
            lines.append(f"{sheet},{day.date()},{round(r['ratio'] * 1000)},1000,{r['ratio']},"
                         f"{r['average']},{r['slope']},{'up' if r['up'] else 'down'}")  # fmt: skip
    last = ["Sector,Ratio,10MA,Trend,Slope,Status"]
    for name, rows in sectors.items():
        r = rows.iloc[-1]
        last.append(f"{name},{r['ratio']},{r['average']},{'Up' if r['up'] else 'Down'},"
                    f"{r['slope']},Normal")  # fmt: skip
    return "\n".join(lines) + "\n", "\n".join(last) + "\n"


@original
@pytest.mark.parametrize("seed", range(4))
def test_the_uptrend_score_is_the_original_ones(seed: int) -> None:
    on = pd.DatetimeIndex(sessions(320))
    whole = wander(seed, 320, on)
    sectors = {n: wander(100 * seed + k, 320, on) for k, n in enumerate(SHEETS)}
    series, summary = texts(whole, sectors)
    theirs = report(upstream.run(
        "uptrend-analyzer", "uptrend_analyzer.py", ["--output-dir", "."],
        replies=[{"url": f"{HOME}/uptrend_ratio_timeseries.csv", "body": series},
                 {"url": f"{HOME}/sector_summary.csv", "body": summary}],
    ))["composite"]  # fmt: skip

    found = uptrend.health(whole.dropna(), uptrend.summary(sectors), uptrend.US_GROUPS)

    named = {"overall": "market_breadth", "sectors": "sector_participation",
             "rotation": "sector_rotation", "momentum": "momentum",
             "percentile": "historical_context"}  # fmt: skip
    for ours, name in named.items():
        # Theirs rounds each part to a whole number, some of them twice.
        assert found.parts[ours].score == pytest.approx(
            theirs["component_scores"][name]["score"], abs=0.56
        ), name
    assert found.warnings == [w["flag"] for w in theirs["active_warnings"]]
    assert found.score == pytest.approx(theirs["composite_score"], abs=0.6)


def test_who_is_in_an_uptrend_by_hand() -> None:
    """RISE goes from 100 to 200. FLAT never moves. FALL lost ground in the last 20 days."""
    on = pd.bdate_range("2024-01-01", periods=300)
    rise = pd.Series([100 + n / 2.99 for n in range(300)], on)
    fall = rise.where(rise.index < on[-20], rise.iloc[-21] * 0.99)
    closes = pd.DataFrame({"RISE": rise, "FLAT": 100.0, "FALL": fall, "NEW": rise.tail(50)})

    judged, up = uptrend.states(closes, pd.DataFrame(True, on, closes.columns))

    assert up.iloc[-1].to_dict() == {"RISE": True, "FLAT": False, "FALL": False, "NEW": False}
    # A share listed 50 days ago cannot be judged, so it is not in the count either.
    assert judged.iloc[-1].to_dict() == {"RISE": True, "FLAT": True, "FALL": True, "NEW": False}


def test_without_sectors_the_other_parts_count_and_nothing_gets_a_neutral_50() -> None:
    whole = wander(3, 320, pd.bdate_range("2024-01-01", periods=320)).dropna()

    found = uptrend.health(whole, uptrend.summary({}), uptrend.INDIA_GROUPS)

    assert found.parts["sectors"].score is None and found.parts["rotation"].score is None
    there = {n: p.score for n, p in found.parts.items() if p.score is not None}
    weight = sum(uptrend.WEIGHTS[n] for n in there)
    by_hand = sum(s * uptrend.WEIGHTS[n] for n, s in there.items()) / weight
    assert found.score == pytest.approx(by_hand, abs=0.06)
