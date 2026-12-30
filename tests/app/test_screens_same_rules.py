# ruff: noqa: F811
"""What must hold for every screen and chart service, tested the same way for all of them.

Asked twice it answers the same. A bonus anywhere in its window changes nothing but the price. A
share with 30 days of history is named and never graded as if it had more. Nothing that was not
public on the day has any effect.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable
from datetime import date, timedelta

import pytest

from finbuzz import sandbox
from finbuzz.data.contracts import Bar
from finbuzz.upstream import source

from .fake_data import FakeData, weekdays
from .memory_help import home  # noqa: F401
from .research_help import do, world  # noqa: F401
from .test_screens_originals import CLOSED, DAYS, LAST, _walk

pytestmark = [
    pytest.mark.skipif(bool(sandbox.unavailable()), reason="needs the macOS sandbox"),
    pytest.mark.skipif(not source.HOME.is_dir(), reason="the original skills are not here"),
]
NAMES = ["M&M", "BAJAJ-AUTO", *(f"SH{n:02}" for n in range(13))]
FEW = NAMES[1:7]
# What each service is asked. `symbols` and `on` come on top.
RULES = "\n".join(f"{m} at least -99999" for m in (
    "rise in a year", "above the average of 200 days", "atr", "rsi", "beta against the index",
    "turnover", "price on profit", "price on book value", "growth of profit for a share",
    "dividend yield", "growth of profit for a share in a quarter"))  # fmt: skip
LISTS: dict[str, dict] = {
    "screens.relative_strength": {"above_200_days": True},
    "screens.vcp": {},
    "screens.momentum_burst": {"top": 100},
    "screens.exhaustion_hammer": {"top": 100},
    "screens.big_movers": {"years": 1, "move": 15},
    "screens.factors": {},
    "screens.filter": {"rules": RULES, "sort_by": "rise in a year"},
    "screens.safety": {},
    "screens.undervalued_growth": {},
    "screens.canslim": {"symbols": FEW},
    "charts.breakout_plans": {"account": 5_000_000, "open_risk": 0},
    "charts.short_plans": {"account": 5_000_000, "short_now": 0, "least_rise": 10},
}
ONE: dict[str, dict] = {"charts.look": {}, "charts.weekly_turn": {}}
Change = Callable[[list], list]


def build(
    change: Change = lambda rows: rows, *, since: dict[str, date] | None = None, more: int = 0
) -> FakeData:
    """Fifteen shares with accounts, each through `change`. `since`: from which day on there are
    two shares for each old one. Reports and dividends tell of the shares there were then."""
    fake = FakeData(today=date(2026, 6, 1))
    fake.holiday(*CLOSED)
    for n, name in enumerate(NAMES):
        fake.share(name, start=DAYS[0], closes=[1.0], sector="Industrials", industry="Machines")
        _put(fake, name, change([*_walk(n, 20), *_wild(n, more)]))
        two = (since or {}).get(name, date.max)
        _accounts(fake, name, n, two)
        fake.dividend(name, DAYS[-150], 2 if DAYS[-150] >= two else 4)
    for name, seed, scale in (("NIFTY50", 97, 100), ("INDIAVIX", 98, 0.2)):
        fake.share(name, start=DAYS[0], closes=[1.0], kind="index")
        _put(fake, name, [*_walk(seed, scale), *_wild(seed, more)])
    return fake


def _put(fake: FakeData, name: str, rows: list) -> None:
    fake.bars_of(name, [Bar(day=d, open=o, high=h, low=lo, close=c, volume=v)
                        for d, o, h, lo, c, v in rows])  # fmt: skip


def _wild(seed: int, count: int) -> list:
    """Days after the one that is asked for: up and down by a tenth."""
    r, price, made = random.Random(seed), 777.0, []
    for day in weekdays(LAST + timedelta(1), count) if count else []:
        close = price * r.choice((0.9, 1.1, 1.18))
        made.append((day, price, max(price, close), min(price, close), close, 9e7))
        price = close
    return made


def _accounts(fake: FakeData, name: str, seed: int, two: date) -> None:
    r, profit, count = random.Random(500 + seed), 4e8, 10_000_000
    ends = [(date(y, 3, 31), "year") for y in range(2021, 2026)]
    ends += [
        (e, "quarter")
        for e in (
            date(2024, 3, 31),
            date(2024, 6, 30),
            date(2024, 9, 30),
            date(2024, 12, 31),
            date(2025, 3, 31),
            date(2025, 6, 30),
        )
    ]
    for end, period in ends:
        profit, shares = profit * r.uniform(0.95, 1.35), 2 if end >= two else 1
        each = {"net_profit": profit, "revenue": 9 * profit, "equity": 5 * profit,
                "total_debt": profit, "cash": profit / 2, "ebit": 1.4 * profit,
                "ebitda": 1.8 * profit, "operating_cash_flow": 1.2 * profit,
                "free_cash_flow": 0.9 * profit, "total_assets": 9 * profit,
                "current_assets": 3 * profit, "current_liabilities": 2 * profit,
                "interest_expense": profit / 20, "capex": -0.3 * profit}  # fmt: skip
        known = min(end + timedelta(55), LAST - timedelta(1))
        for what, value in each.items():
            fake.figure(name, what, end, value, known_on=known, period=period)
        fake.figure(name, "shares", end, count * shares, known_on=known, period=period,
                    unit="shares")  # fmt: skip
        fake.figure(name, "eps", end, profit / count / shares, known_on=known, period=period)


def payload(do, name: str, data: FakeData, **more) -> dict:
    given = {**LISTS.get(name, ONE.get(name)), "on": LAST.isoformat(), **more}
    if name in LISTS:
        given = {"symbols": NAMES, **given}
    run = do(name, given, data=data)
    assert run["result"] and run["result"]["payload"], (name, run["reason"])
    return run["result"]["payload"]


def text(value: object) -> str:
    """Figures to nine digits: the same sum in another order may differ behind them."""
    return json.dumps(value, indent=1, sort_keys=True, default=str,
                      cls=_Round)  # fmt: skip


class _Round(json.JSONEncoder):
    def iterencode(self, o, _one_shot=False):
        return super().iterencode(_rounded(o), _one_shot)


def _rounded(o: object) -> object:
    if isinstance(o, float):
        return float(f"{o:.9g}")
    if isinstance(o, dict):
        return {k: _rounded(v) for k, v in o.items()}
    return [_rounded(v) for v in o] if isinstance(o, list | tuple) else o


@pytest.mark.parametrize("name", [*LISTS, *ONE])
def test_asked_twice_it_says_the_same(do, name):
    more = {"symbol": "SH02"} if name in ONE else {}
    assert text(payload(do, name, build(), **more)) == text(payload(do, name, build(), **more))


BACK = (1, 2, 4, 8, 15, 25, 45, 70, 100, 130, 160, 190, 220, 240, 251)
"""How many days ago each of the fifteen shares gave its bonus: the last day, and up to a year."""


@pytest.mark.parametrize("turn", [0, 7])
@pytest.mark.parametrize("name", [*LISTS, *ONE])
def test_a_bonus_anywhere_in_the_window_changes_nothing(do, name, turn):
    """Beside a world in which every share always had half the price and twice the number."""
    halved = build(lambda rows: [(d, *(p / 2 for p in ps), v * 2) for d, *ps, v in rows],
                   since=dict.fromkeys(NAMES, date.min))  # fmt: skip
    days = {s: DAYS[-BACK[(n + turn) % len(BACK)]] for n, s in enumerate(NAMES)}
    shared = build(since=days)
    for symbol, day in days.items():
        shared.bonus(symbol, day, 2)
    more = {"symbol": "SH02"} if name in ONE else {}
    held, wanted = payload(do, name, shared, **more), payload(do, name, halved, **more)
    # A sentence may say that there was a bonus. No figure may tell of it.
    assert text(_figures(held)) == text(_figures(wanted))


def _figures(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if k != "notes"}


@pytest.mark.parametrize("name", LISTS)
def test_a_share_with_thirty_days_of_history_is_named_and_not_graded(do, name):
    data = build()
    data.share("NEW30", start=DAYS[0], closes=[1.0], sector="Industrials")
    rows = _walk(0, 20)
    _put(data, "NEW30", rows[-30:])
    _accounts(data, "NEW30", 0, date.max)
    held = payload(do, name, data, symbols=[*LISTS[name].get("symbols", NAMES), "NEW30"])
    new, old = (_places(held, symbol) for symbol in ("NEW30", "M&M"))
    if "days" in text(new):
        assert "listed below" in held["headline"] or "missing" in held["headline"]
    else:
        # M&M has the same prices and a long history. Where that makes no difference to any
        # figure the method needs no more days, and there is nothing to say.
        assert new and new == old, (new, old)


def _places(payload: dict, symbol: str) -> dict[str, list]:
    """Where a share stands, without its name and its place in an order."""
    found = {t["title"]: [[c for c in r if c != symbol] for r in t["rows"] if symbol in map(str, r)]
             for t in payload["tables"]}  # fmt: skip
    return {title: rows for title, rows in found.items() if rows}


@pytest.mark.parametrize("name", [*LISTS, *ONE])
def test_what_came_later_has_no_effect(do, name):
    later = build(more=60)
    for n, symbol in enumerate(NAMES):
        later.bonus(symbol, weekdays(LAST + timedelta(1), 20)[-1], 2)
        later.dividend(symbol, LAST + timedelta(12), 90)
        ends = (date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30))
        for what in ("net_profit", "revenue", "equity", "eps", "shares"):
            unit = "shares" if what == "shares" else "INR"
            for end, period in zip(ends, ("year", "quarter", "quarter"), strict=True):
                later.figure(symbol, what, end, 7e9 + n, known_on=LAST + timedelta(1),
                             period=period, unit=unit)  # fmt: skip
    more = {"symbol": "SH02"} if name in ONE else {}
    assert text(payload(do, name, later, **more)) == text(payload(do, name, build(), **more))
