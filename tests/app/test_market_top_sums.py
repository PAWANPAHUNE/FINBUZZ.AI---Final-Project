"""The six parts of the top risk score: by hand and against the original."""

from __future__ import annotations

import random

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import tops

from .market_help import original, report
from .test_market_rally_sums import FMP, half_days, plain, wandering

DEFENSIVE, OFFENSIVE = ("XLU", "XLP", "XLV", "VNQ"), ("XLK", "XLC", "XLY", "QQQ")
LEADERS = ("ARKK", "WCLD", "IGV", "XBI", "SOXX", "SMH", "KWEB", "TAN")


def test_heavy_falls_and_stalls_are_counted_by_hand() -> None:
    closes, volumes = [100.0] * 30, [100.0] * 30
    closes[25:] = [99.0, 99.05, 98.0, 98.0, 98.0]
    volumes[25:] = [110, 120, 130, 90, 80]
    found = tops.selling(plain(closes, volumes))
    assert (found.heavy, found.stalled, found.recent) == (2, 1, 3)
    part = tops.distribution(found, found)
    # 2.5 days count 30 points, and 15% more as all are recent: 34.5. The original rounds a half to
    # the even number.
    assert part.score == 34
    assert tops.distribution(found, None).score is None


def test_an_index_without_volume_gives_no_reading() -> None:
    rows = plain([100.0] * 30, [100.0] * 29 + [0])
    assert tops.selling(rows) is None


def test_missing_parts_are_left_out_and_never_a_fifty() -> None:
    parts = {n: tops.Part(None, "") for n in tops.WEIGHTS}
    assert tops.risk(parts) is None
    parts["technical"] = tops.Part(80, "")
    found = tops.risk(parts)
    assert (found.score, found.zone, found.parts_used) == (80, "Red", 1)


def test_two_extreme_parts_that_move_together_count_less() -> None:
    parts = {n: tops.Part(0, "") for n in tops.WEIGHTS}
    parts |= {"distribution": tops.Part(100, ""), "rotation": tops.Part(100, "")}
    assert tops.risk(parts).score == pytest.approx(25 + 12)


@pytest.mark.parametrize(
    ("share", "middle", "away", "score"),
    [(35, None, -1, 100), (45, 50, -1, 78), (45, 20, -1, 88), (45, 50, -9, 39), (65, 80, -1, 13),
     (75, 50, 0, 5)],
)  # fmt: skip
def test_breadth_at_a_high_by_hand(
    share: float, middle: float | None, away: float, score: int
) -> None:
    assert tops.divergence(share, middle, away).score == score


def test_no_mood_input_is_no_reading() -> None:
    assert tops.mood(None, None, None, None).score is None
    assert tops.mood(11, 0.5, "steep contango", 40).score == 100
    assert tops.mood(30, None, None, None).score == 0


@original
@pytest.mark.parametrize("seed", range(3))
def test_every_part_is_the_original_ones(seed: int) -> None:
    chance = random.Random(seed)
    names = ["^GSPC", *dict.fromkeys((*DEFENSIVE, *OFFENSIVE, *LEADERS))]
    held = {s: wandering(1000 * seed + n, 260) for n, s in enumerate(names)}
    vix = round(chance.uniform(10, 28), 2)
    share, middle = round(chance.uniform(35, 80), 1), round(chance.uniform(20, 80), 1)
    calls, debt = round(chance.uniform(0.5, 1.1), 2), round(chance.uniform(-5, 40), 1)
    curve = chance.choice(["steep_contango", "contango", "flat", "backwardation"])
    replies = [{"url": f"{FMP}/quote", "params": {"symbol": "^VIX"},
                "body": [{"symbol": "^VIX", "price": vix}]}]  # fmt: skip
    for symbol, rows in held.items():
        opened = rows["close"].shift().fillna(rows["close"])
        body = [{"symbol": symbol, "date": str(d.date()), "open": o, "high": r.high, "low": r.low,
                 "close": r.close, "volume": int(r.volume)}
                for (d, r), o in reversed([*zip(rows.iterrows(), opened, strict=True)])
                ]  # fmt: skip
        quote = {"symbol": symbol, "price": rows.close.iloc[-1], "yearHigh": rows.high.max(),
                 "yearLow": rows.low.min()}  # fmt: skip
        replies += [
            {"url": f"{FMP}/quote", "params": {"symbol": symbol}, "body": [quote]},
            {"url": f"{FMP}/historical-price-eod/full", "params": {"symbol": symbol},
             "by_date": True, "body": body},
        ]  # fmt: skip
    args = ["--breadth-200dma", share, "--breadth-50dma", middle, "--put-call", calls, "--vix-term",
            curve, "--margin-debt-yoy", debt, "--static-basket", "--output-dir", "."]  # fmt: skip
    done = upstream.run("market-top-detector", "market_top_detector.py", [str(a) for a in args],
                        replies=replies)  # fmt: skip
    theirs = report(done, "market_top")

    one, two = (r.assign(open=r["close"].shift().fillna(r["close"])) for r in
                (held["^GSPC"], held["QQQ"]))  # fmt: skip
    away = (one.close.iloc[-1] / one.high.max() - 1) * 100
    parts = {
        "distribution": tops.distribution(tops.selling(one), tops.selling(two)),
        "leaders": tops.leaders({s: held[s] for s in LEADERS}, history=60),
        "rotation": tops.rotation({s: held[s].close for s in DEFENSIVE},
                                  {s: held[s].close for s in OFFENSIVE}),
        "divergence": tops.divergence(share, middle, away),
        "technical": tops.technical([one, two]),
        "mood": tops.mood(vix, calls, curve.replace("_", " "), debt),
    }  # fmt: skip
    keys = {"distribution": "distribution_days", "leaders": "leading_stocks",
            "rotation": "defensive_rotation", "divergence": "breadth_divergence",
            "technical": "index_technical", "mood": "sentiment"}  # fmt: skip
    its = {n: theirs["components"][k]["score"] for n, k in keys.items()}
    assert {n: p.score for n, p in parts.items()} == its
    assert tops.risk(parts).score == pytest.approx(theirs["composite"]["composite_score"], abs=0.11)
    assert half_days(pd.DatetimeIndex(one.index)) is not None


def test_a_short_session_is_not_what_the_next_day_is_compared_with() -> None:
    closes, volumes = [100.0] * 30, [100.0] * 30
    volumes[27] = 5  # the hour of Muhurat trading
    closes[28:], volumes[28:] = [99.0, 99.0], [50, 40]
    rows = plain(closes, volumes)
    assert tops.selling(rows).heavy == 1
    assert tops.selling(rows, {rows.index[27].date()}).heavy == 0
