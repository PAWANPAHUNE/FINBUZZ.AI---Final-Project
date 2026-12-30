"""Breadth and uptrend measures: hand-worked cases and the original scripts on the same input."""

from __future__ import annotations

import csv
import io
import random
from datetime import date

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import breadth

from .market_help import original, report, sessions

HOME = "https://tradermonty.github.io/market-breadth-analysis"
FLAGS = {"bearish": "Bearish_Signal", "peak": "Is_Peak", "trough": "Is_Trough",
         "deep": "Is_Trough_8MA_Below_04"}  # fmt: skip


def days(count: int) -> pd.DatetimeIndex:
    return pd.bdate_range("2024-01-01", periods=count)


def made_up(seed: int, count: int = 420) -> pd.DataFrame:
    """SYNTHETIC: a breadth series that wanders, with an index that follows it loosely."""
    chance = random.Random(seed)
    share, price, shares, prices = chance.uniform(0.2, 0.8), 100.0, [], []
    pull = chance.uniform(0.15, 0.85)
    for n in range(count):
        if n % 60 == 0:
            pull = chance.uniform(0.05, 0.95)
        share = min(0.98, max(0.02, share + 0.05 * (pull - share) + chance.gauss(0, 0.03)))
        price *= 1 + chance.gauss((share - 0.5) / 60, 0.008)
        shares.append(share)
        prices.append(price)
    on = pd.DatetimeIndex(sessions(count))
    rows = breadth.lines(pd.Series(shares, on), pd.Series(prices, on))
    rows["trend"] = rows["trend"].replace(0, 1)
    rows["bearish"] = (rows["fast"] < rows["slow"] - 0.05) & (rows["fast"].diff(5) < 0)
    return rows


def as_csv(rows: pd.DataFrame) -> str:
    text = io.StringIO()
    out = csv.writer(text)
    out.writerow(["Date", "S&P500_Price", "Breadth_Index_Raw", "Breadth_Index_200MA",
                  "Breadth_Index_8MA", "Breadth_200MA_Trend", *FLAGS.values()])  # fmt: skip
    for day, r in rows.iterrows():
        out.writerow([day.date(), r["price"], r["raw"], r["slow"], r["fast"], r["trend"],
                      *(bool(r[f]) for f in FLAGS)])  # fmt: skip
    return text.getvalue()


@original
@pytest.mark.parametrize("seed", range(3))
def test_the_health_score_is_the_original_ones(seed: int) -> None:
    rows = made_up(seed)
    done = upstream.run(
        "market-breadth-analyzer", "market_breadth_analyzer.py", ["--output-dir", "."],
        replies=[
            {"url": f"{HOME}/market_breadth_data.csv", "body": as_csv(rows)},
            {"url": f"{HOME}/market_breadth_summary.csv", "body":
             "Metric,Value\nAverage Peaks (200MA),0.729\nAverage Troughs (8MA < 0.4),0.232\n"},
        ],
    )  # fmt: skip
    theirs = report(done)

    score, parts = breadth.health(rows, 0.729, 0.232)

    named = {"level": "breadth_level_trend", "crossover": "ma_crossover",
             "cycle": "cycle_position", "bearish": "bearish_signal",
             "percentile": "historical_percentile", "divergence": "divergence"}  # fmt: skip
    held = theirs["composite"]["component_scores"]
    for ours, name in named.items():
        if parts[ours].score is None:
            assert not held[name]["data_available"], name
        else:
            assert parts[ours].score == pytest.approx(held[name]["score"]), name
    assert score == pytest.approx(theirs["composite"]["composite_score"], abs=0.11)


def test_the_share_above_the_average_by_hand() -> None:
    """Three shares, an average of three days, and one share that joins on day 4."""
    on = days(5)
    closes = pd.DataFrame(
        {"UP": [1, 2, 3, 4, 5], "DOWN": [5, 4, 3, 2, 1], "LATE": [9, 9, 9, 12, 12]}, on, dtype=float
    )
    member = pd.DataFrame(True, on, closes.columns)
    member.loc[on[:3], "LATE"] = False

    taking = breadth.above_average(closes, member, 3)

    assert taking.share.tolist()[2:] == pytest.approx([1 / 2, 2 / 3, 2 / 3])
    assert taking.share.isna().tolist() == [True, True, False, False, False]
    assert taking.counted.tolist() == [0, 0, 2, 3, 3]
    assert taking.members.tolist() == [2, 2, 2, 3, 3]


def test_a_missing_price_is_not_a_share_below_its_average() -> None:
    on = days(4)
    closes = pd.DataFrame({"A": [1.0, 2, 3, 4], "GONE": [1.0, 2, 3, None]}, on)

    taking = breadth.above_average(closes, pd.DataFrame(True, on, closes.columns), 3)

    assert taking.share.iloc[-1] == 1.0
    assert (taking.counted.iloc[-1], taking.members.iloc[-1]) == (1, 2)


def test_the_trend_turns_only_after_a_clear_move() -> None:
    slow = pd.Series([0.500, 0.5005, 0.5012, 0.5020, 0.5015, 0.5009, 0.5012, 0.5020], days(8))

    assert breadth._trend(slow) == [0, 0, 1, 1, 1, -1, -1, 1]


def test_a_peak_is_not_known_before_the_line_has_fallen_from_it() -> None:
    """The slow line rises for 100 days and then falls by 0.001 a day."""
    slow = pd.Series(
        [0.4 + 0.002 * n for n in range(101)] + [0.6 - 0.001 * n for n in range(1, 40)]
    )

    seen = [bool(breadth._marks(slow[:end], breadth.PROMINENCE).any()) for end in (101, 110, 117)]

    assert seen == [False, False, True]


def test_without_the_published_flag_or_enough_days_a_part_is_left_out() -> None:
    rows = breadth.lines(pd.Series([0.5] * 30, days(30)), pd.Series([100.0] * 30, days(30)))

    score, parts = breadth.health(rows)

    left_out = {n for n, p in parts.items() if p.score is None}
    assert left_out == {"level", "cycle", "bearish", "percentile", "divergence"}
    # Only the crossover is left, so it is the whole score.
    assert score == parts["crossover"].score == 50


def test_nothing_known_is_no_score() -> None:
    assert breadth.weighted({"level": breadth.Part(None, "")}, breadth.WEIGHTS) is None
    assert date(2024, 1, 1) == days(1)[0].date()
