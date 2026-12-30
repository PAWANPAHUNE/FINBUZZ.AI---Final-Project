"""Macro, crypto and bubble measures: by hand and against the originals."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pandas as pd
import pytest

from finbuzz import upstream
from finbuzz.finance import regimes
from finbuzz.upstream import runner

from .market_help import original, report, sessions
from .test_market_rally_sums import FMP

ETFS = ("RSP", "SPY", "IWM", "TLT", "SHY", "HYG", "LQD", "XLY", "XLP")


def months(values: list[float]) -> pd.Series:
    return pd.Series(values, pd.date_range("2022-01-31", periods=len(values), freq="ME"))


def test_a_ratio_that_turns_up_points_up_by_hand() -> None:
    """Twelve months down, then up: the short average crosses the long one two months ago."""
    over = months([120 - 2 * n for n in range(13)] + [99, 104, 109, 114, 119])
    flat = months([100.0] * 18)
    found = regimes.ratio("size", over, flat)
    assert found.direction == "small companies lead"
    assert found.crossed is not None and found.crossed <= 2
    assert found.score >= 60
    assert regimes.ratio("size", over.head(11), flat) is None


def test_missing_parts_are_not_counted_as_stable() -> None:
    turn = regimes.Turn(80, "tightening", 1, -5, 1)
    off = regimes.Turn(80, "risk off", 1, -5, 1)
    found = regimes.macro({"credit": turn, "sectors": off, "size": None})
    assert found.score == 80
    assert (found.regime, found.sureness) == ("contraction", "very low")
    assert "size" in found.missing
    assert regimes.macro({"credit": turn}) is None


def test_a_tie_is_in_between_although_parts_are_missing() -> None:
    """The original breaks a tie with its score that counts a missing part as 0. With the three
    parts that India has, inflation leads contraction and concentration by one point."""
    parts = {
        "concentration": regimes.Turn(70, "concentrating", 1, -8, 8),
        "equity_bond": regimes.Turn(60, "risk on", 1, 10, 8, 0.6),
        "sectors": regimes.Turn(13, "risk off", 1, -1, None),
        "curve": None, "credit": None, "size": None,
    }  # fmt: skip
    found = regimes.macro(parts)
    assert (found.points["inflation"], found.points["contraction"]) == (3, 2)
    assert (found.regime, found.sureness) == ("in between", "very low")
    # The shown strength is still the average of the known parts.
    assert found.score == pytest.approx(55.6)


def test_bubble_points_by_hand() -> None:
    part = regimes.bubble_part
    assert [part("options", v) for v in (0.6, 0.7, 0.86, None)] == [2, 1, 0, None]
    assert [part("calm", 11, True), part("calm", 11, False), part("calm", 11)] == [2, 0, None]
    assert [part("new_issues", 2.5, more=25), part("new_issues", 2.5), part("new_issues", 1)] == [
        2, 1, 0]  # fmt: skip
    found = regimes.bubble({"options": 2, "calm": 1}, {"talk": True})
    assert (found.points, found.possible, found.phase, found.worst) == (4, 7, "Normal", "Euphoria")
    assert regimes.bubble({"options": None}, {}) is None


def daily(seed: int, count: int = 620, wild: float = 0.009) -> pd.Series:
    """SYNTHETIC"""
    chance = random.Random(seed)
    price, drift, held = 100.0, 0.0, []
    for n in range(count):
        if n % 90 == 0:
            drift = chance.uniform(-0.0015, 0.0018)
        price *= 1 + chance.gauss(drift, wild)
        held.append(round(price, 4))
    return pd.Series(held, pd.DatetimeIndex(sessions(count)))


@pytest.fixture
def without_yfinance(monkeypatch, tmp_path: Path) -> None:
    """The original refuses to start without yfinance, which Finbuzz does not allow. It gets an
    empty module of that name; its prices come from the prepared replies either way."""
    start = tmp_path / "start.py"
    empty = "import sys, types\nsys.modules['yfinance'] = types.ModuleType('yfinance')\n"
    start.write_text(empty + runner._START.read_text())
    monkeypatch.setattr(runner, "_START", start)


NAMES = {"concentration": "concentration", "yield_curve": "curve", "credit_conditions": "credit",
         "size_factor": "size", "equity_bond": "equity_bond",
         "sector_rotation": "sectors"}  # fmt: skip
WAYS = {"small_cap_leading": "small companies lead", "large_cap_leading": "large companies lead",
        "risk_on": "risk on", "risk_off": "risk off"}  # fmt: skip
KINDS = {"inflationary": "inflation", "transitional": "in between"}


@original
@pytest.mark.parametrize("seed", range(3))
def test_the_macro_regime_is_the_original_one(seed: int, without_yfinance) -> None:
    held = {s: daily(seed * 100 + n) for n, s in enumerate(ETFS)}
    ten = 4 + (held["RSP"] / 100 - 1)
    two = 4 + (held["XLP"] / 100 - 1) * 0.8
    replies = [
        {"url": f"{FMP}/historical-price-eod/full", "params": {"symbol": s},
         "body": [{"symbol": s, "date": str(d.date()), "close": c, "volume": 1}
                  for d, c in reversed(list(rows.items()))]}
        for s, rows in held.items()
    ] + [{"url": f"{FMP}/treasury-rates", "body": [
        {"date": str(d.date()), "year10": a, "year2": b}
        for d, a, b in reversed(list(zip(ten.index, ten, two, strict=True)))]}]  # fmt: skip
    done = upstream.run("macro-regime-detector", "macro_regime_detector.py",
                        ["--output-dir", ".", "--days", "2000"], replies=replies)  # fmt: skip
    theirs = report(done, "macro_regime")

    parts = {
        "concentration": regimes.ratio("concentration", held["RSP"], held["SPY"]),
        "curve": regimes.curve(ten, two),
        "credit": regimes.ratio("credit", held["HYG"], held["LQD"]),
        "size": regimes.ratio("size", held["IWM"], held["SPY"]),
        "equity_bond": regimes.ratio("equity_bond", held["SPY"], held["TLT"]),
        "sectors": regimes.ratio("sectors", held["XLY"], held["XLP"]),
    }
    for name, mine in NAMES.items():
        its = theirs["components"][name]
        assert parts[mine].score == its["score"], name
        assert parts[mine].direction == WAYS.get(its["direction"], its["direction"]), name
    found = regimes.macro(parts)
    assert found.score == pytest.approx(theirs["composite"]["composite_score"], abs=0.11)
    kind = theirs["regime"]["current_regime"]
    assert found.regime == KINDS.get(kind, kind)
    assert found.sureness.replace(" ", "_") == theirs["regime"]["confidence"]


@original
@pytest.mark.parametrize("seed", range(3))
def test_the_crypto_regime_is_the_original_one(seed: int) -> None:
    chance = random.Random(seed)
    coins = {n: daily(seed * 40 + i, 400, 0.03) for i, n in enumerate(["BTC", *"ABCDEFGH"])}
    share = [round(50 + chance.uniform(-12, 12) + n * chance.uniform(-0.1, 0.1), 2)
             for n in range(40)]  # fmt: skip
    rates = [round(chance.uniform(-0.0004, 0.0008), 6) for _ in range(3)]
    snapshot = {
        "as_of": "2026-01-01", "series": {n: c.tolist() for n, c in coins.items()},
        "dominance_series": share,
        "funding": {f"{n}USDT": r for n, r in zip("ABC", rates, strict=True)},
    }  # fmt: skip
    done = upstream.run(
        "crypto-regime-analyzer", "crypto_regime_analyzer.py",
        ["--input-json", f"{upstream.IN}/snapshot.json", "--output-dir", "."],
        files={"snapshot.json": json.dumps(snapshot).encode()},
    )  # fmt: skip
    theirs = report(done, "crypto_regime")

    trend = regimes.bitcoin_trend(coins["BTC"])
    others = {n: c for n, c in coins.items() if n != "BTC"}
    parts = {
        "trend": trend, "others": regimes.other_coins(others),
        "dominance": regimes.dominance(pd.Series(share), trend.score >= 60),
        "funding": regimes.funding(rates), "depth": regimes.depth(coins["BTC"]),
        "momentum": regimes.momentum(coins),
    }  # fmt: skip
    keys = {"btc_trend": "trend", "alt_breadth": "others", "dominance": "dominance",
            "funding": "funding", "drawdown_vol": "depth",
            "momentum_thrust": "momentum"}  # fmt: skip
    its = {mine: theirs["components"][k]["score"] for k, mine in keys.items()}
    assert {n: p.score for n, p in parts.items()} == its
    score, zone = regimes.crypto(parts)
    assert score == pytest.approx(theirs["composite"]["score"], abs=0.11)
    assert zone.upper().replace(" ", "_") == theirs["composite"]["zone"]


@original
def test_the_bubble_phases_are_the_original_ones() -> None:
    keys = ["put_call_ratio", "volatility_suppression", "leverage", "ipo_heat", "breadth_anomaly",
            "price_acceleration"]  # fmt: skip
    for scores in ([0, 1, 1, 1, 1, 1], [2, 1, 1, 2, 2, 1], [2] * 6):
        given = dict(zip(keys, scores, strict=True)) | {
            "social_penetration": 1, "media_search_trends": 0,
            "valuation_disconnect": 1,
        }  # fmt: skip
        done = upstream.run("us-market-bubble-detector", "bubble_scorer.py",
                            ["--scores", json.dumps(given), "--output", "json"])  # fmt: skip
        theirs = json.loads(done.stdout)
        mine = regimes.bubble(dict(zip(regimes.BUBBLE, scores, strict=True)),
                              {"talk": True, "prices_ignored": True})  # fmt: skip
        assert mine.points == theirs["total_score"]
        assert mine.phase.lower() == theirs["phase"].lower()
