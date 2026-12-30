"""A minimal daily backtest engine, to test the properties Phase 6 must prove.

A signal computed from bar t's close is filled at bar t+1's open. Nothing else is modelled:
the fee rate is a parameter, not an Indian cost schedule, and there are no lots, price bands
or corporate actions. Inputs are never modified.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Bar:
    open: float
    close: float


@dataclass(frozen=True)
class Fill:
    bar: int
    shares: int  # signed: positive buys
    price: float
    fee: float


@dataclass(frozen=True)
class Result:
    equity: tuple[float, ...]  # marked at each bar's close
    fills: tuple[Fill, ...]


def run(bars: list[Bar], target: list[int], cash: float, fee_rate: float) -> Result:
    """`target[t]` is the position wanted after bar t, decided with data up to bar t only."""
    if len(bars) != len(target):
        raise ValueError("one target per bar")
    held, equity, fills = 0, [], []
    for t, bar in enumerate(bars):
        if t > 0 and target[t - 1] != held:
            change = target[t - 1] - held
            fee = abs(change) * bar.open * fee_rate
            cash -= change * bar.open + fee
            held = target[t - 1]
            fills.append(Fill(t, change, bar.open, fee))
        equity.append(cash + held * bar.close)
    return Result(tuple(equity), tuple(fills))
