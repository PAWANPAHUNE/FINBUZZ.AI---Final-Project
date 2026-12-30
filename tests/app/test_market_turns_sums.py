"""Breakouts that worked, and how long falls last: by hand and against the originals."""

from __future__ import annotations

import csv
import io
import random

import numpy as np
import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import turns

from .market_help import original, report, sessions

FMP = "https://financialmodelingprep.com/stable"


def walk(seed: int, days: int, trend: float = 0.05, wild: float = 1.6) -> pd.DataFrame:
    chance, price, rows = random.Random(seed), 100.0, []
    for _ in range(days):
        before = price
        price = round(price * (1 + chance.gauss(trend, wild) / 100), 4)
        opened = round(before * (1 + chance.gauss(0, 0.4) / 100), 4)
        rows.append((opened, round(max(opened, price) * 1.004, 4), price))
    return pd.DataFrame(rows, columns=["open", "high", "close"])


def test_a_breakout_is_bought_on_the_next_day_and_judged_five_days_after_the_signal() -> None:
    close = [100.0] * 63 + [101, 101, 102, 102, 102, 103, 103]
    high = [100.5] * 63 + [101.5] * 7
    opened = [100.0] * 63 + [100.6, 101, 101, 101, 101, 101, 101]
    day = pd.date_range("2024-01-01", periods=70, freq="B")
    one = {n: pd.DataFrame({"A": v}, index=day, dtype=float)
           for n, v in (("open", opened), ("high", high), ("close", close))}  # fmt: skip
    member = pd.DataFrame(True, index=day, columns=["A"])

    found = turns.breakouts(one["open"], one["high"], one["close"], member)

    assert len(found) == 1  # The next closes are above 101.5 as well, but within 20 days.
    first = found.iloc[0]
    assert (first["signal"], first["finish"], first["worked"]) == (63, 68, True)
    before = turns.breakouts(one["open"], one["high"], one["close"].iloc[:66], member)
    assert before.iloc[0]["finish"] == 68 and before.iloc[0]["worked"] is None


def test_no_breakout_when_one_of_the_63_highs_is_missing() -> None:
    day = pd.date_range("2024-01-01", periods=70, freq="B")
    flat = pd.DataFrame({"A": [100.0] * 63 + [110.0] * 7}, index=day)
    holed = flat.copy()
    holed.iloc[10] = np.nan
    member = pd.DataFrame(True, index=day, columns=["A"])
    assert len(turns.breakouts(flat, flat, flat, member)) == 1
    assert len(turns.breakouts(flat, holed, flat, member).query("signal < 74")) == 0


def test_the_rate_pools_twenty_days_and_needs_thirty_breakouts() -> None:
    events = pd.DataFrame({"signal": range(100, 140), "finish": range(105, 145),
                           "worked": [True, False] * 20})  # fmt: skip
    found = turns.rate(events, 145)
    assert (found.wins, found.count, found.share) == (10, 20, 0.5)
    assert not found.enough
    assert turns.rate(pd.concat([events] * 2), 145).enough
    assert turns.rate(events.iloc[:0], 145).share is None


def test_falls_by_hand() -> None:
    closes = pd.Series([90 + n for n in range(21)] + [110 - n for n in range(1, 26)]
                       + [85 + n * 0.5 for n in range(1, 25)], dtype=float)  # fmt: skip
    found = turns.falls(closes)
    assert found == [turns.Fall(20, 45, pytest.approx(-22.727, abs=0.001))]
    assert found[0].days == 25
    assert turns.falls(closes.iloc[:50]) == []  # The low is not confirmed until 20 days later.


def test_a_fall_under_five_per_cent_does_not_count() -> None:
    closes = pd.Series([100 + n * 0.1 for n in range(21)] + [102 - n * 0.1 for n in range(1, 26)]
                       + [99.5 + n * 0.1 for n in range(1, 25)], dtype=float)  # fmt: skip
    assert turns.falls(closes) == []


def test_lengths_in_quarters() -> None:
    found = turns.lengths([10, 20, 30, 40, 100])
    assert (found.count, found.middle, found.average) == (5, 30, 40.0)
    assert (found.quarter, found.three_quarters, found.nine_tenths) == (20, 40, 76)


def table(rows: list[tuple], *columns: str) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows([columns, *rows])
    return out.getvalue().encode()


@original
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_breakout_rate_equals_the_original(seed: int) -> None:
    days, names = sessions(260), [f"S{n:02}" for n in range(40)]
    held = {n: walk(seed * 100 + k, 260, trend=(k % 5 - 2) * 0.1 + 0.05)
            for k, n in enumerate(names)}  # fmt: skip
    bars = [(d, n, n, *row) for n, t in held.items()
            for d, row in zip(days, t.itertuples(index=False), strict=True)]  # fmt: skip
    # Ten shares leave and others join half-way, as in a real index.
    lists = [(days[0], n, n) for n in names[:30]] + [(days[130], n, n) for n in names[10:]]
    done = upstream.run(
        "breakout-breadth-analyzer", "analyze_breakout_breadth.py",
        ["--daily-bars", f"{upstream.IN}/B.csv", "--universe", f"{upstream.IN}/U.csv",
         "--calendar", f"{upstream.IN}/C.csv", "--output-dir", "."],
        files={"B.csv": table(bars, "date", "security_id", "symbol", "open", "high", "close"),
               "U.csv": table(lists, "snapshot_date", "security_id", "symbol"),
               "C.csv": table([(d,) for d in days], "date")},
    )  # fmt: skip
    theirs = report(done)

    index = pd.DatetimeIndex(days)
    wide = {c: pd.DataFrame({n: t[c].to_numpy() for n, t in held.items()}, index=index)
            for c in ("open", "high", "close")}  # fmt: skip
    member = pd.DataFrame(False, index=index, columns=names)
    member.iloc[1:131, :30] = True
    member.iloc[131:, 10:] = True
    events = turns.breakouts(wide["open"], wide["high"], wide["close"], member)
    ours, earlier = turns.rate(events, 260), turns.rate(events, 240)

    assert (ours.wins, ours.count) == (theirs["wins"], theirs["n"])
    assert ours.share == pytest.approx(theirs["rate"])
    assert earlier.count == theirs["previous_n"]
    assert earlier.share == pytest.approx(theirs["previous_rate"])
    assert ours.enough == (theirs["status"] != "INSUFFICIENT_DATA")


@original
def test_falls_equal_the_original() -> None:
    days, names = sessions(500), ["AAA", "BBB", "CCC", "DDD"]
    held = {n: walk(k + 7, 500, trend=0.02) for k, n in enumerate(names)}
    replies = [{"url": f"{FMP}/company-screener", "body": [
        {"symbol": n, "marketCap": 5e10, "sector": "Energy"} for n in names]}]  # fmt: skip
    for name, rows in held.items():
        replies.append({
            "url": f"{FMP}/historical-price-eod/full", "params": {"symbol": name},
            "body": [
                {"symbol": name, "date": str(d), "open": r.open, "high": r.high, "low": r.close,
                 "close": r.close, "volume": 1000}
                for d, r in zip(days, rows.itertuples(), strict=True)
            ][::-1],
        })  # fmt: skip
    done = upstream.run(
        "downtrend-duration-analyzer", "analyze_downtrends.py",
        ["--output-dir", ".", "--max-stocks", "4", "--lookback-years", "3"], replies=replies,
    )  # fmt: skip
    theirs = report(done)
    ours = [f for rows in held.values() for f in turns.falls(rows["close"])]
    got = turns.lengths([f.days for f in ours])
    said = theirs["summary"]
    assert got.count == said["total_downtrends"] > 5
    assert got.average == pytest.approx(said["mean_duration_days"], abs=0.051)
    assert (int(got.middle), int(got.quarter), int(got.three_quarters), int(got.nine_tenths)) == (
        said["median_duration_days"], said["p25_duration_days"], said["p75_duration_days"],
        said["p90_duration_days"])  # fmt: skip
