"""Rally attempts, follow-through days and distribution days: by hand and against the originals."""

from __future__ import annotations

import csv
import io
import random
from datetime import date

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import market

from .market_help import original, report, sessions

FMP = "https://financialmodelingprep.com/stable"


def frame(rows: list[tuple], start: str = "2024-01-01") -> pd.DataFrame:
    """Rows of (close, low, high, volume)."""
    on = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, on, columns=["close", "low", "high", "volume"], dtype=float)


def plain(closes: list[float], volumes: list[float] | None = None) -> pd.DataFrame:
    """Closes in the lower half of the day, so that only a rise starts a rally."""
    volumes = volumes or [100.0] * len(closes)
    return frame([(c, c - 0.1, c + 0.9, v) for c, v in zip(closes, volumes, strict=True)])


FALL = [100, 99, 98, 97, 96]


def test_a_fall_of_three_per_cent_with_three_lower_closes_is_a_correction() -> None:
    assert market.rally(plain([100, 99, 98.0])).state == "no signal"
    assert market.rally(plain([100, 96.5, 96.8])).state == "no signal"  # only one lower close
    assert market.rally(plain(FALL)).state == "correction"


def test_the_first_rise_is_day_one_and_day_four_opens_the_window() -> None:
    two = market.rally(plain([*FALL, 96.5, 96.6]))
    assert (two.state, two.day) == ("rally attempt", 2)
    assert two.day_one == date(2024, 1, 8)
    assert two.floor == pytest.approx(95.9)
    four = market.rally(plain([*FALL, 96.5, 96.6, 96.7, 96.8]))
    assert (four.state, four.day) == ("window open", 4)


def test_a_strong_day_four_on_more_volume_is_a_follow_through() -> None:
    closes = [*FALL, 96.5, 96.6, 96.7, 98.3]
    with_volume = market.rally(plain(closes, [100] * 8 + [120]))
    assert with_volume.state == "follow-through"
    assert with_volume.follow.day == 4
    assert with_volume.follow.gain == pytest.approx(98.3 / 96.7 - 1)
    assert with_volume.follow.size == "recommended"
    assert market.rally(plain(closes, [100] * 9)).state == "window open"
    early = market.rally(plain([*FALL, 96.5, 96.6, 98.3], [100] * 7 + [120]))
    assert early.state == "rally attempt"


def test_a_low_below_the_rally_low_ends_the_attempt_and_later_the_follow_through() -> None:
    rows = plain([*FALL, 96.5, 96.6, 96.0])
    rows.iloc[-1, rows.columns.get_loc("low")] = 95.8
    assert market.rally(rows).state == "rally failed"
    rows = plain([*FALL, 96.5, 96.6, 96.7, 98.3, 97.0], [100] * 8 + [120, 90])
    rows.iloc[-1, rows.columns.get_loc("low")] = 95.8
    broken = market.rally(rows)
    assert broken.state == "follow-through failed"
    failed = market.quality(broken, rows)
    assert failed.score == 0 == sum(points for _, points, _ in failed.parts)


def test_a_day_without_volume_is_a_gap_and_not_a_quiet_day() -> None:
    closes = [*FALL, 96.5, 96.6, 96.7, 98.3]
    assert market.rally(plain(closes, [100] * 7 + [0, 120])) is None


def test_a_short_session_is_not_the_day_that_volume_is_compared_with() -> None:
    """After a one-hour Muhurat session every normal day would look heavy."""
    closes, volumes = [*FALL, 96.5, 96.6, 96.7, 98.3], [100] * 7 + [5, 99]
    rows = plain(closes, volumes)
    assert market.rally(rows).state == "follow-through"
    assert market.rally(rows, short={rows.index[-2].date()}).state == "window open"


def test_distribution_days_are_counted_expire_and_are_cancelled_by_hand() -> None:
    closes, volumes = [100.0] * 60, [100.0] * 60
    closes[59], volumes[59] = 98.5, 110  # -0.3% on more volume: age 0
    closes[50:59] = [98.8] * 9
    volumes[50] = 101  # just over -0.2%: counts, age 9
    closes[30:50] = [99.0] * 20
    volumes[30] = 150  # -1%, age 29: expired
    found = market.distribution(plain(closes, volumes))
    seen = [(d.age, d.status) for d in found.days]
    assert seen == [(0, "active"), (9, "active"), (29, "expired")]
    assert (found.in_5, found.in_15, found.in_25) == (1, 2, 2)
    assert found.level == "normal"
    high = plain(closes, volumes)
    high.iloc[57, high.columns.get_loc("high")] = 105  # +5% after the day of age 9
    assert [d.status for d in market.distribution(high).days] == ["active", "cancelled", "expired"]


@pytest.mark.parametrize(
    ("counts", "below", "level"),
    [((0, 0, 2), False, "normal"), ((0, 0, 3), False, "caution"), ((2, 2, 2), False, "high"),
     ((0, 3, 3), None, "high"), ((0, 0, 5), False, "high"), ((0, 0, 5), True, "severe"),
     ((0, 4, 4), False, "severe"), ((0, 0, 6), None, "severe")],
)  # fmt: skip
def test_levels(counts: tuple, below: bool | None, level: str) -> None:
    assert market.level(*counts, below) == level


def wandering(seed: int, count: int = 400) -> pd.DataFrame:
    """SYNTHETIC: an index with quiet and falling spells, its last day yesterday or before."""
    chance = random.Random(seed)
    price, drift, wild, rows = 1000.0, 0.0008, 0.008, []
    for n in range(count):
        if n % 35 == 0:
            drift, wild = chance.choice([(0.002, 0.007), (-0.003, 0.014), (0.0005, 0.011)])
        before, price = price, price * (1 + chance.gauss(drift, wild))
        high = max(before, price) * (1 + abs(chance.gauss(0, wild / 3)))
        low = min(before, price) * (1 - abs(chance.gauss(0, wild / 3)))
        rows.append((round(price, 2), round(low, 2), round(high, 2),
                     round(1e6 * chance.uniform(0.7, 1.4))))  # fmt: skip
    return pd.DataFrame(rows, pd.DatetimeIndex(sessions(count)),
                        columns=["close", "low", "high", "volume"], dtype=float)  # fmt: skip


def half_days(on: pd.DatetimeIndex) -> set[date]:
    import pandas_market_calendars as calendars

    held = calendars.get_calendar("NYSE")
    return {d.date() for d in held.early_closes(held.schedule(on[0], on[-1])).index}


def snapshot(rows: pd.DataFrame) -> bytes:
    text = io.StringIO()
    out = csv.writer(text)
    out.writerow(["date", "open", "high", "low", "close", "volume"])
    for day, r in rows.iterrows():
        out.writerow([day.date(), r.close, r.high, r.low, r.close, int(r.volume)])
    return text.getvalue().encode()


STATES = {
    "NO_SIGNAL": "no signal", "CORRECTION": "correction", "RALLY_ATTEMPT": "rally attempt",
    "FTD_WINDOW": "window open", "FTD_CONFIRMED": "follow-through",
    "UPTREND_RESUMED": "uptrend resumed", "RALLY_FAILED": "rally failed",
    "FTD_INVALIDATED": "follow-through failed",
}  # fmt: skip
STATUS = {
    None: "", "confirmed_uptrend": "confirmed uptrend",
    "uptrend_under_pressure": "uptrend under pressure", "market_in_correction": "correction",
}  # fmt: skip


@original
@pytest.mark.parametrize("seed", range(3))
def test_two_indices_are_read_as_the_original_reads_them(seed: int) -> None:
    pair = [wandering(seed * 2, 330 + seed * 7), wandering(seed * 2 + 1, 330 + seed * 7)]
    done = upstream.run(
        "ftd-detector", "ftd_detector.py", ["--input-dir", upstream.IN, "--output-dir", "."],
        files={"history/^GSPC.csv": snapshot(pair[0]), "history/^IXIC.csv": snapshot(pair[1])},
    )  # fmt: skip
    theirs = report(done, "ftd_detector")

    short = half_days(pair[0].index)
    ours = [market.rally(rows, short) for rows in pair]
    both = market.together(*ours)

    for name, mine in zip(("sp500", "nasdaq"), ours, strict=True):
        its = theirs[name]
        assert mine.state == STATES[its["state"]], name
        assert mine.status == STATUS[its["market_status"]]
        follow = its.get("ftd") or {}
        if follow.get("ftd_detected"):
            assert str(mine.follow.on) == follow["ftd_date"]
            assert mine.follow.day == follow["ftd_day_number"]
            assert mine.follow.gain * 100 == pytest.approx(follow["gain_pct"], abs=0.006)
            assert mine.follow.above_average == follow["volume_above_avg"]
    assert both.state == STATES[theirs["market_state"]["combined_state"]]
    assert both.dual == theirs["market_state"]["dual_confirmation"]
    if both.source is not None:
        found = market.quality(ours[both.source], pair[both.source], dual=both.dual, short=short)
        assert found.score == theirs["quality_score"]["total_score"]
    else:
        assert theirs["quality_score"]["signal"] == "No FTD"


@original
@pytest.mark.parametrize("seed", range(20, 23))
def test_distribution_days_are_the_original_ones(seed: int) -> None:
    pair = {"QQQ": wandering(seed), "SPY": wandering(seed + 50)}
    replies = [
        {"url": f"{FMP}/historical-price-eod/full", "params": {"symbol": s}, "by_date": True,
         "body": [{"symbol": s, "date": str(d.date()), "open": r.close, "high": r.high,
                   "low": r.low, "close": r.close, "volume": int(r.volume)}
                  for d, r in reversed(list(rows.iterrows()))]}
        for s, rows in pair.items()
    ]  # fmt: skip
    done = upstream.run(
        "ibd-distribution-day-monitor", "ibd_monitor.py", ["--output-dir", "."], replies=replies
    )
    theirs = report(done)["market_distribution_state"]

    for its in theirs["index_results"]:
        rows = pair[its["symbol"]].tail(80)
        mine = market.distribution(rows, half_days(rows.index))
        assert (mine.in_5, mine.in_15, mine.in_25) == (
            its["d5_count"], its["d15_count"], its["d25_count"])  # fmt: skip
        assert mine.level == its["risk_level"].lower()
        assert mine.below_both == its["trend_filters"]["market_below_21ema_or_50ma"]
