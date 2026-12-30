"""Prices of shares and indices that can be used. A bad one counts as missing."""

from __future__ import annotations

import math
from collections.abc import Callable

from finbuzz.data.contracts import Bars, DataGap


def priced(bars: Bars) -> Bars:
    """A share cannot be worth nothing or less, so such a price means that none is known."""
    for bar in bars.rows:
        if not all(math.isfinite(p) and p > 0 for p in (bar.open, bar.high, bar.low, bar.close)):
            raise DataGap(
                "no_price", f"the data has no real price of {bars.symbol} for {bar.day:%d %b %Y}"
            )
    return bars


def priced_only(
    found: dict[str, Bars], gaps: dict[str, DataGap]
) -> tuple[dict[str, Bars], dict[str, DataGap]]:
    """The same answer of the data, with shares that have an impossible price among the gaps."""
    return _usable(found, gaps, priced)


def _usable(
    found: dict[str, Bars], gaps: dict[str, DataGap], check: Callable[[Bars], Bars]
) -> tuple[dict[str, Bars], dict[str, DataGap]]:
    good, bad = {}, dict(gaps)
    for symbol, bars in found.items():
        try:
            good[symbol] = check(bars)
        except DataGap as gap:
            bad[symbol] = gap
    return good, bad


def corrected(bars: Bars) -> Bars:
    """For everything worked out from more than one day: without the correction for a split, a
    share seems to fall by half in a night, or hides that it did."""
    if not bars.adjusted:
        raise DataGap("not_corrected", _why(bars))
    return priced(bars)


def corrected_only(
    found: dict[str, Bars], gaps: dict[str, DataGap]
) -> tuple[dict[str, Bars], dict[str, DataGap]]:
    return _usable(found, gaps, corrected)


def _why(bars: Bars) -> str:
    """The reason in the words of the data, when it gave one."""
    said = next((n for n in bars.notes if "these prices are not corrected" in n), "")
    held = said.split(". So these prices")[0]
    return f"{uncorrected(bars.symbol).split(':')[0]}: {held}" if held else uncorrected(bars.symbol)


def uncorrected(symbol: str) -> str:
    return (
        f"the prices of {symbol} may miss a split or bonus, so its changes cannot be worked out: "
        "the source of splits did not answer for all those days, or another one contradicts it"
    )
