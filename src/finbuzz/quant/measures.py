"""What a test says in figures. All come from `finance.risk` and `finance.returns`.

Rates and falls are fractions, money is in the currency of the market, days are ISO text. None
means that a figure cannot be worked out: a yearly return of three months, or the average loss
of a test without one.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pandas as pd

from finbuzz.finance import returns, risk
from finbuzz.quant.engine import Tested
from finbuzz.quant.prices import Prices
from finbuzz.quant.store import SHARPE
from finbuzz.services.risk.common import SESSIONS


def summary(tested: Tested, index_returns: pd.Series | None = None) -> dict:
    """`index_returns`: the daily changes of the index from the second day of the test on."""
    changes, days = tested.returns, tested.days
    opening, final = float(tested.opening), float(tested.value[-1])
    nets = [float(n) for n in _finished(tested)]
    wins, losses = [n for n in nets if n > 0], [n for n in nets if n < 0]
    return {
        "start": f"{days[0]}", "end": f"{days[-1]}", "days": len(days),
        "opening": opening, "final": final, "change": final / opening - 1,
        "yearly": _yearly(opening, final, days),
        "volatility": _known(lambda: risk.volatility(changes, SESSIONS)),
        "sharpe": _known(lambda: risk.sharpe(changes, SESSIONS)),
        "sortino": _known(lambda: risk.sortino(changes, SESSIONS)),
        SHARPE: _known(lambda: risk.sharpe(changes, 1)),
        **_worst(tested),
        "trades": len(nets), "still_held": len(tested.held),
        "winning": len(wins) / len(nets) if nets else None,
        "average_win": _mean(wins), "average_loss": _mean(losses),
        "turnover": _turnover(tested), "costs": float(tested.costs),
        "dividends": float(tested.received), "orders": len(tested.orders),
        "refused": len(tested.refused), "passed_over": len(tested.passed),
        **_index(index_returns, days),
    }  # fmt: skip


def index_line(prices: Prices, days: list[date]) -> pd.Series | None:
    """The closes of the index over the days of a test. A day without one keeps the close before.
    None when there is none on the first day."""
    row = prices.days.index(days[0])
    closes = prices.index_close[row : row + len(days)]
    line = pd.Series(closes, index=pd.DatetimeIndex(days)).ffill()
    return None if line.isna().any() else line


def index_returns(prices: Prices, days: list[date]) -> pd.Series | None:
    line = index_line(prices, days)
    return None if line is None else returns.simple(line)


def _known(work: Callable[[], float]) -> float | None:
    try:
        return work()
    except risk.TooShort:
        return None


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _yearly(first: float, last: float, days: list[date]) -> float | None:
    """Less than a year is not stretched to one."""
    years = returns.years_between(days[0], days[-1])
    return returns.cagr(first, last, years) if years >= 1 else None


def _worst(tested: Tested) -> dict:
    """The worst fall of the account, and how many trading days it took from the high until the
    account was back there. When it never was, until the last day."""
    line = pd.Series([float(v) for v in tested.value], index=pd.DatetimeIndex(tested.days))
    fall = risk.max_drawdown(line)
    until = fall.back or tested.days[-1]
    length = tested.days.index(until) - tested.days.index(fall.peak) if fall.depth else 0
    return {
        "worst_fall": fall.depth, "worst_fall_days": length, "worst_fall_from": f"{fall.peak}",
        "worst_fall_low": f"{fall.trough}", "worst_fall_over": fall.back and f"{fall.back}",
    }  # fmt: skip


def _finished(tested: Tested) -> list[Decimal]:
    """What each purchase brought after all charges, once all of it is sold. A purchase that was
    sold in parts, because too few shares were traded, is one."""
    held = {(p.symbol, p.opened) for p in tested.held}
    nets: dict[tuple[str, date], Decimal] = {}
    for trade in tested.trades:
        key = trade.symbol, trade.opened.day
        nets[key] = nets.get(key, Decimal(0)) + trade.net
    return [net for key, net in nets.items() if key not in held]


def _turnover(tested: Tested) -> float | None:
    """How often the whole account was bought and sold in a year: half of all that was traded,
    for each unit of the usual account."""
    if len(tested.days) < 2:
        return None
    traded = float(sum((f.quantity * f.price for f in tested.fills), Decimal(0)))
    usual = float(sum(tested.value, Decimal(0))) / len(tested.value)
    return traded / 2 / usual / ((len(tested.days) - 1) / SESSIONS)


def _index(changes: pd.Series | None, days: list[date]) -> dict:
    """The index over the same days, as a price only: its dividends are not in it."""
    nothing = {"index_change": None, "index_yearly": None, "index_worst_fall": None}
    if changes is None or changes.isna().any() or len(changes) != len(days) - 1:
        return nothing
    grown = float((1 + changes).prod())
    return {
        "index_change": grown - 1, "index_yearly": _yearly(1.0, grown, days),
        "index_worst_fall": risk.worst_fall(changes),
    }  # fmt: skip
