# ruff: noqa: F811
"""Each screen beside the original script, which gets the same made-up prices by another way.

`originals_direct` prepares the input as the original's own instructions say and uses nothing of
Finbuzz's screens. In America, where Finbuzz changes no floor, every figure must be the same. In
India the same must hold once the original gets Finbuzz's floors.
"""

from __future__ import annotations

import random
from datetime import date

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.services.charts import short
from finbuzz.services.screens import stockbee, study
from finbuzz.upstream import source

from . import originals_direct as direct
from . import originals_side as side
from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, typed, world  # noqa: F401

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
# Holidays in New York, so that both read the same days. The last one is 20 August 2025.
CLOSED = [date(2024, 7, 4), date(2024, 9, 2), date(2024, 11, 28), date(2024, 12, 25),
          date(2025, 1, 1), date(2025, 1, 9), date(2025, 1, 20), date(2025, 2, 17),
          date(2025, 4, 18), date(2025, 5, 26), date(2025, 6, 19), date(2025, 7, 4),
          date(2024, 6, 19)]  # fmt: skip
DAYS = [d for d in weekdays(date(2024, 6, 3), 318) if d not in CLOSED]
LAST = DAYS[-1]
NAMES = ["M&M", "BAJAJ-AUTO", *(f"SH{n:02}" for n in range(28))]
SHARES = 10_000_000
RUPEES = 20
"""How many times higher the made-up Indian prices are."""


def _walk(seed: int, scale: float) -> list[direct.Day]:
    """A share with its own drift and swings. What happens on its last days depends on the seed:
    a jump out of a quiet time, a fall with a long lower wick, or a wild rise."""
    r = random.Random(seed)
    price, drift, swing = r.uniform(15, 90), r.uniform(-0.1, 0.35) / 100, r.uniform(0.6, 2.2) / 100
    shares, made = r.uniform(4e5, 4e6), []
    end = seed % 5
    for n, day in enumerate(DAYS):
        left = len(DAYS) - n
        move, times = r.gauss(drift, swing), r.uniform(0.6, 1.5)
        if end in (0, 1) and left <= 12:
            move, times = r.gauss(0, 0.004), r.uniform(0.4, 0.8)
        if end == 0 and left == 1:
            move, times = r.uniform(0.045, 0.09), r.uniform(2.5, 6)
        if end == 2 and left <= 5:
            move, times = -r.uniform(0.02, 0.035), r.uniform(1.2, 2.5)
        if end == 3 and left <= 5:
            move, times = r.uniform(0.07, 0.12), r.uniform(3, 6)
        opened = price * (1 + r.gauss(0, 0.002))
        close = price * (1 + move)
        up, down = r.uniform(0, 0.006), r.uniform(0, 0.006)
        if end == 2 and left == 1:
            down = r.uniform(0.04, 0.06)
        high, low = max(opened, close) * (1 + up), min(opened, close) * (1 - down)
        made.append((day, *(round(p * scale, 2) for p in (opened, high, low, close)),
                     float(round(shares * times))))  # fmt: skip
        price = close
    return made


def made_up(market: str) -> tuple[FakeData, dict[str, list[direct.Day]], list[direct.Day]]:
    """The same prices for Finbuzz and for the original run directly. Some had a split, which
    only Finbuzz must correct: the direct run gets corrected prices worked out in this file."""
    scale = RUPEES if market == "IN" else 1
    fake, held = FakeData(today=date(2025, 12, 1)), {}
    for n, name in enumerate(NAMES):
        rows = held[name] = _walk(n, scale)
        split, factor = (DAYS[-40 - n], 5) if n % 6 == 0 else (DAYS[0], 1)
        fake.bars_of(name, [
            Bar(day=d, **dict(zip(("open", "high", "low", "close"),
                                  (p * factor if d < split else p for p in prices), strict=True)),
                volume=v / factor if d < split else v) for d, *prices, v in rows
        ], market)  # fmt: skip
        if factor > 1:
            fake._act("split", name, split, factor, market)
    index = _walk(97, 100)
    name = {"IN": "NIFTY50", "US": "SPY"}[market]
    fake.share(name, start=DAYS[0], closes=[1.0], kind="index", market=market)
    fake.bars_of(name, [Bar(day=d, open=o, high=h, low=lo, close=c, volume=v)
                        for d, o, h, lo, c, v in index], market)  # fmt: skip
    fake.holiday(*CLOSED)
    return fake, held, index


@pytest.fixture(params=["IN", "US"])
def made(request):
    return request.param, *made_up(request.param)


def asked(market: str, **more) -> dict:
    return {"symbols": NAMES, "on": LAST.isoformat(), "market": market, **more}


def answer(run: dict) -> dict:
    assert run["result"] and run["result"]["payload"], run["reason"]
    return run["result"]["payload"]


def agree(theirs: dict, rows: list[dict], columns: dict, least: int, room: float = 0) -> None:
    assert len(theirs) >= least, "too few shares fit to compare anything"
    assert side.differences(theirs, rows, columns, room) == []


FITS = "Shares that fit, best grade first"


def test_momentum_burst(do, made):
    market, fake, prices, _ = made
    held = answer(do("screens.momentum_burst", asked(market, top=100), data=fake))
    theirs = direct.burst(prices, LAST, stockbee.OUR_FLOORS["burst"][market])
    agree(side.fitting(theirs), side.table(held, FITS), side.BURST, 5, 0.01)
    assert side.told(held) == side.reasons(theirs)
    if market == "US":
        # The floors of the original are those it takes when nothing is said.
        assert direct.burst(prices, LAST) == theirs


def test_exhaustion_hammer(do, made):
    market, fake, prices, _ = made
    held = answer(do("screens.exhaustion_hammer", asked(market, top=100), data=fake))
    theirs = direct.hammer(prices, stockbee.OUR_FLOORS["hammer"][market])
    agree(side.fitting(theirs), side.table(held, FITS), side.HAMMER, 1, 0.01)
    assert side.told(held) == side.reasons(theirs)
    if market == "US":
        assert direct.hammer(prices) == theirs


@pytest.mark.parametrize("method", ["weighted", "6m"])
def test_relative_strength(do, made, method):
    market, fake, prices, index = made
    held = answer(do("screens.relative_strength", asked(market, top=100, method=method),
                     data=fake))  # fmt: skip
    # The original refuses the & of M&M, so it gets plain names, in the same order.
    plain = {f"P{n:03}": s for n, s in enumerate(sorted(prices))}
    theirs = direct.strength({a: prices[s] for a, s in plain.items()}, index, LAST, method)
    agree({plain[a]: r for a, r in theirs.items()}, side.table(held, "Strongest first"),
          side.STRENGTH, len(NAMES), 0.01)  # fmt: skip


def test_volatility_contraction(do, made):
    market, fake, prices, index = made
    held = answer(do("screens.vcp", asked(market, top=100), data=fake))
    plain = {f"P{n:03}": s for n, s in enumerate(sorted(prices))}
    theirs = direct.contraction({a: prices[s] for a, s in plain.items()}, index)
    agree({plain[a]: r for a, r in theirs.items()}, side.table(held, "Graded shares, best first"),
          side.CONTRACTION, 3, 0.01)  # fmt: skip


def test_parabolic_short(do, made):
    market, fake, prices, _ = made
    given = asked(market, account=1_000_000, short_now=0)
    held = answer(do("charts.short_plans", given, data=fake))
    parts = short.IN_RUPEES if market == "IN" else 1
    theirs = direct.parabolic(prices, LAST, parts=parts)
    agree(theirs, side.table(held, "Shares that rose far, best grade first"), side.PARABOLIC, 3,
          0.01)  # fmt: skip


def test_episodic_pivot(do, made):
    market, fake, prices, _ = made
    jumped = [s for n, s in enumerate(NAMES) if n % 5 in (0, 3)]
    events = [{"symbol": s, "event_date": LAST.isoformat(), "catalyst_type": "earnings",
               "headline": "record quarter"} for s in jumped]  # fmt: skip
    if market == "IN":
        # Five rupees count as one dollar on the original's scale of money traded.
        for e in events:
            e["dollar_volume"] = prices[e["symbol"]][-1][4] * prices[e["symbol"]][-1][5] / 5
    box = "\n".join(f"{s} | {LAST} | results | record quarter" for s in jumped)
    given = {"events": typed("screens.episodic_pivot", "events", box), "on": LAST.isoformat(),
             "market": market}  # fmt: skip
    held = answer(do("screens.episodic_pivot", given, data=fake))
    theirs = {s: r for (s, _), r in direct.pivot(prices, events).items()}
    agree(theirs, side.table(held, "Events, best first"), side.PIVOT, len(jumped), 0.01)


def test_study_of_big_moves(do, made):
    market, fake, prices, _ = made
    few = NAMES[:15]
    held = answer(do("screens.big_movers", asked(market, symbols=few, years=1), data=fake))
    theirs = direct.study({s: prices[s] for s in few}, DAYS[-study.YEAR], LAST,
                          study.FLOORS[market])  # fmt: skip
    first = {k: r for k, r in theirs.items() if r["event_day_index"] == 1}
    way = {"rise": "UP", "fall": "DOWN"}
    assert len(first) >= 3
    assert side.differences(first, side.table(held, "Newest moves"), side.STUDY, 0.01,
                            lambda r: (r["Share"], r["Day"], way[r["Move"]])) == []  # fmt: skip


def _results(seed: int) -> dict[str, list[dict]]:
    """Results as the American service gives them, newest first, with the days they came out."""
    r = random.Random(1000 + seed)
    made: dict[str, list[dict]] = {"quarter": [], "annual": []}
    ends = [date(2024, 3, 31), date(2024, 6, 30), date(2024, 9, 30), date(2024, 12, 31),
            date(2025, 3, 31), date(2025, 6, 30)]  # fmt: skip
    eps, sales = r.uniform(5, 20), r.uniform(1e9, 1e10)
    for end in ends:
        eps, sales = eps * r.uniform(0.9, 1.25), sales * r.uniform(0.95, 1.2)
        made["quarter"].insert(0, _line(end, eps, sales))
    eps = r.uniform(20, 60)
    for year in (2021, 2022, 2023, 2024, 2025):
        eps, sales = eps * r.uniform(0.85, 1.5), sales * r.uniform(0.95, 1.3)
        made["annual"].insert(0, _line(date(year, 3, 31), eps, sales))
    return made


def _line(end: date, eps: float, sales: float) -> dict:
    return {"date": end.isoformat(), "eps": round(eps, 2), "revenue": round(sales),
            "netIncome": round(eps, 2) * SHARES}  # fmt: skip


def test_canslim(do):
    fake, prices, index = made_up("IN")
    few = [s for s in NAMES[:12] if s != "M&M"]
    results = {s: _results(n) for n, s in enumerate(few)}
    owners = {s: (40 + 30 * n, 20.0 + 5 * n) for n, s in enumerate(few)}
    for s in few:
        for period, name in (("quarter", "quarter"), ("annual", "year")):
            for r in results[s][period]:
                end = date.fromisoformat(r["date"])
                for ours, theirs in (("eps", "eps"), ("revenue", "revenue"),
                                     ("net_profit", "netIncome")):  # fmt: skip
                    fake.figure(s, ours, end, r[theirs], known_on=min(LAST, date(
                        end.year, end.month, 28)), period=name)  # fmt: skip
    fake.share("INDIAVIX", start=LAST, closes=[14.0], kind="index")
    box = "\n".join(f"{s}, {n}, {p}" for s, (n, p) in owners.items())
    given = {"symbols": few, "on": LAST.isoformat(),
             "institutions": typed("screens.canslim", "institutions", box)}  # fmt: skip
    held = answer(do("screens.canslim", given, data=fake))
    theirs = direct.canslim({s: prices[s] for s in few}, index, 14.0, results, owners)
    agree(theirs, side.table(held, "Scores, best first"), side.CANSLIM, len(few), 0.05)


def test_the_floors_in_dollars_let_almost_everything_pass_in_rupees():
    """Why Finbuzz changes them: a move of ₹0.90 is nothing for a share of ₹1,000."""
    _, prices, _ = made_up("IN")
    theirs = side.fitting(direct.burst(prices, LAST))
    ours = side.fitting(direct.burst(prices, LAST, stockbee.OUR_FLOORS["burst"]["IN"]))
    assert {*ours} < {*theirs}
