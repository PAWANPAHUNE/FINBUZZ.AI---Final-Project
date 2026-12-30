"""Made-up prices with a known answer, for the tests of part 11. Nothing here is real.

    held = prices({"ONE": [(100, 101, 99, 100), ...]}, splits={"ONE": {3: 2}})   # arrays, no loader
    ctx = context(FakeData(...))                                 # for universe.load, no database

`prices` takes the real prices of each day, so a split must already show in them, and corrects the
old ones by itself. None is a day on which the share did not trade.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import numpy as np

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.data.contracts import Action
from finbuzz.data.panel import Panel
from finbuzz.finance.charges import Bill
from finbuzz.quant import costs, spec
from finbuzz.quant.engine import Rules
from finbuzz.quant.prices import Prices
from finbuzz.quant.spec import Strategy
from finbuzz.services.kit import Context
from finbuzz.services.risk.rates import DEPOSITORY, NAMES

from .fake_data import FakeData, weekdays

MONDAY = date(2025, 6, 2)
BANDS = (2, 5, 10, 20)
# As in tests/app/test_quant_costs.py: given by the test, so that no law can change them.
RATES = {"stt_buy": 0.1, "stt_sell": 0.1, "exchange": 0.00297, "sebi": 0.0001, "stamp_buy": 0.015,
         "gst": 18}  # fmt: skip
MADE_UP = SourceRef(
    provider="synthetic", dataset="made up", retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
    licence_id="synthetic", rights=Rights(store=True, display_owner=True, derive=True),
)  # fmt: skip
Row = tuple[float, ...] | None
VOLUME = 1_000_000


def rules_of(**changed: object) -> Strategy:
    """Buys what rose today, sells what fell today, half of the account for one share."""
    return spec.build({
        "id": "up-and-down", "title": "Up and down", "market": "IN",
        "universe": {"symbols": ["ONE"]}, "enter": "close > lag(close, 1)",
        "exit": {"when": "close < lag(close, 1)"}, "size": {"weight_percent": 50},
        "limits": {"positions": 1, "most_in_one_percent": 100}, "costs": {"broker": {"flat": 20}},
    } | changed)  # fmt: skip


def free_rules(**changed: object) -> Strategy:
    """The same without slippage, for tests of something else than costs."""
    return rules_of(**{"costs": {"broker": {"flat": 0}, "slippage_bps": 0}} | changed)


def no_charges(side: str, price: Decimal, quantity: int, day: date) -> Bill:
    return Bill()


def charges(strategy: Strategy):
    """The charges by RATES, on every day."""
    fake = FakeData(today=date(2026, 6, 30))
    set_rates(fake)
    ctx = SimpleNamespace(data=fake)

    def bill(side: str, price: Decimal, quantity: int, day: date) -> Bill:
        made, _ = costs.bill(ctx, strategy.costs, "IN", "delivery", side, price, quantity, day)
        return made

    return bill


def set_rates(fake: FakeData) -> None:
    for field, name in NAMES["delivery"].items():
        fake.set_rule(name, RATES[field])
    fake.set_rule(DEPOSITORY, 3.5)


def market_rules(days: Sequence[date], settle: int = 1, step: str = "0.05") -> Rules:
    paid = {d: days[n + settle] if n + settle < len(days) else date.max
            for n, d in enumerate(days)}  # fmt: skip
    return Rules(bands=BANDS, step=lambda price, day: Decimal(step), paid_on=paid.__getitem__)


def prices(
    real: Mapping[str, Sequence[Row]], *, first: int = 0, start: date = MONDAY,
    splits: Mapping[str, Mapping[int, float]] = {},
    dividends: Mapping[str, Mapping[int, float]] = {},
    members: Mapping[str, tuple[int, int]] = {}, index: Sequence[float] | None = None,
    step: str = "0.05",
) -> Prices:  # fmt: skip
    """`first` is the day on which the test begins; the days before it are only looked back at.
    `splits` and `dividends`: the number of the day and the factor or the money. `members`: from
    which day up to and including which day; a share that is not named always belongs."""
    symbols = sorted(real)
    days = weekdays(start, len(next(iter(real.values()))))
    size = (len(days), len(symbols))
    held = {n: np.full(size, np.nan) for n in ("open", "high", "low", "close", "volume", "price")}
    belongs = np.zeros(size, dtype=bool)
    for at, symbol in enumerate(symbols):
        first_in, last_in = members.get(symbol, (0, len(days)))
        belongs[first_in : last_in + 1, at] = True
        for n, row in enumerate(real[symbol]):
            if row is None:
                continue
            factor = 1.0
            for ex, more in splits.get(symbol, {}).items():
                factor *= more if n < ex else 1.0
            for name, value in zip(("open", "high", "low", "close"), row, strict=False):
                held[name][n, at] = value / factor
            held["volume"][n, at] = (row[4] if len(row) > 4 else VOLUME) * factor
            held["price"][n, at] = row[3]
    actions = {s: _actions(days, splits.get(s, {}), dividends.get(s, {})) for s in symbols}
    return Prices(
        days=tuple(days), symbols=tuple(symbols), **held, members=belongs, actions=actions,
        panel=Panel("PASS", [], []), left_out={}, rules=market_rules(days, step=step), first=first,
        index_close=np.array(index if index is not None else [np.nan] * len(days), dtype=float),
        roster=_roster(days, symbols, belongs),
    )  # fmt: skip


def _roster(days, symbols, belongs) -> dict[date, frozenset[str]]:
    found: dict[date, frozenset[str]] = {}
    for n, day in enumerate(days):
        now = frozenset(s for s, held in zip(symbols, belongs[n], strict=True) if held)
        if not found or now != found[max(found)]:
            found[day] = now
    return found


def _actions(days, splits, dividends) -> list[Action]:
    made = [Action(kind="split", ex_day=days[n], value=f, source=MADE_UP)
            for n, f in splits.items()]  # fmt: skip
    made += [Action(kind="dividend", ex_day=days[n], value=v, source=MADE_UP)
             for n, v in dividends.items()]  # fmt: skip
    return sorted(made, key=lambda a: a.ex_day)


def flat(price: float, days: int) -> list[Row]:
    """The straight line: one price for ever, with a small range, so that no day looks locked."""
    return [(price, price + 0.5, price - 0.5, price)] * days


def walk(seed: int, days: int, price: float = 100.0, drift: float = 0.0, move: float = 1.5,
         gap: float = 0.5) -> list[Row]:  # fmt: skip
    """A path by chance on prices to the paisa. `drift`, `move` and `gap` are percent of a day."""
    chance, made, close = random.Random(seed), [], price
    for _ in range(days):
        open_ = round(close * (1 + chance.gauss(0, gap) / 100), 2)
        close = round(max(open_ * (1 + chance.gauss(drift, move) / 100), 1), 2)
        high = round(max(open_, close) * (1 + abs(chance.gauss(0, move / 3)) / 100), 2)
        low = round(min(open_, close) * (1 - abs(chance.gauss(0, move / 3)) / 100), 2)
        made.append((open_, high, low, close, float(chance.randint(2_000, 400_000))))
    return made


def with_split(rows: Sequence[Row], day: int, factor: float) -> list[Row]:
    """The same share, traded in smaller pieces from that day on."""
    return [
        r if r is None or n < day else
        (*(round(p / factor, 2) for p in r[:4]), (r[4] if len(r) > 4 else VOLUME) * factor)
        for n, r in enumerate(rows)
    ]  # fmt: skip


def context(data: object) -> Context:
    """A real one on a run without a database. Its steps are done once each and kept in `saved`."""
    saved: dict[str, dict] = {}

    def note(key: str, kind: str, name: str, asked: dict, do) -> dict:
        if key not in saved:
            saved[key] = do()
        return {"response": saved[key]}

    run = SimpleNamespace(db=None, tenant_id=None, id="made-up", note=note, saved=saved,
                          progress=lambda text: None)  # fmt: skip
    return Context(run, data)
