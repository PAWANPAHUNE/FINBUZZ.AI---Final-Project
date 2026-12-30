"""Every price measure of the filter on real saved prices, beside a second calculation in pandas.

    PYTHONPATH=src:. python experiments/e11_originals/filter_by_pandas.py <folder> <day> [day ...]

The original only opens an American website, so there is no figure of its own to compare with. The
second calculation uses none of Finbuzz's formulas. No database, no request to the outside.
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from compare import Desk, saved, world

from finbuzz.services.screens import filter as screen
from finbuzz.services.screens.measures import PRICE
from tests.app import originals_direct as direct


def wilder(values: pd.Series, first: int) -> pd.Series:
    """The mean of the first 14 values, then each new one counts for a fourteenth."""
    rest = values.iloc[first:]
    start = pd.Series([rest.iloc[:14].mean()], index=[rest.index[13]])
    return pd.concat([start, rest.iloc[14:]]).ewm(alpha=1 / 14, adjust=False).mean()


def by_pandas(f: pd.DataFrame, index: pd.Series) -> dict[str, float]:
    c, h, lo, v = f["close"], f["high"], f["low"], f["volume"]
    now, move = c.iloc[-1], c.diff()
    up, down = wilder(move.clip(lower=0), 1), wilder(-move.clip(upper=0), 1)
    before = c.shift()
    reach = h.combine(before, max).fillna(h) - lo.combine(before, min).fillna(lo)
    both = pd.concat([c, index], axis=1, join="inner").pct_change().tail(252)
    made = {
        "price": now, "volume": v.iloc[-1], "average_volume": v.tail(20).mean(),
        "gap": 100 * (f["open"].iloc[-1] / c.iloc[-2] - 1),
        "change_from_open": 100 * (now / f["open"].iloc[-1] - 1),
        "price_change_this_year": 100 * (now / c[c.index.year < c.index[-1].year].iloc[-1] - 1),
        "rsi": 100 - 100 / (1 + up.iloc[-1] / down.iloc[-1]),
        "usual_range": 100 * wilder(reach, 0).iloc[-1] / now,
        "daily_range_1w": (100 * (h / lo - 1)).tail(5).mean(),
        "daily_range_1m": (100 * (h / lo - 1)).tail(21).mean(),
        "beta": both.iloc[:, 0].cov(both.iloc[:, 1]) / both.iloc[:, 1].var(),
        "volume_ratio": v.iloc[-1] / v.iloc[-51:-1].mean(),
        "turnover_crore": (c * v).tail(20).mean() / 1e7,
    }  # fmt: skip
    for name, n in {"1d": 1, "1w": 5, "1m": 21, "3m": 63, "6m": 126, "1y": 252}.items():
        made[f"price_change_{name}"] = 100 * c.pct_change(n).iloc[-1]
    for name, n in {"1y": 252, "50": 50, "20": 20}.items():
        made[f"below_high_{name}"] = 100 * (1 - now / h.rolling(n).max().iloc[-1])
        made[f"above_low_{name}"] = 100 * (now / lo.rolling(n).min().iloc[-1] - 1)
    for n in (20, 50, 200):
        made[f"above_{n}_days"] = 100 * (now / c.rolling(n).mean().iloc[-1] - 1)
    return made


def main() -> None:
    prices, splits, index, members = saved(Path(sys.argv[1]))
    desk = Desk(world(prices, splits, index, members, date(2026, 12, 25)))
    rules = "\n".join(f"{n} at least -999999999" for n in PRICE)
    for day in map(date.fromisoformat, sys.argv[2:]):
        found = screen.filter_shares(desk, screen.FilterInput(index="NIFTY50", on=day, rules=rules))
        compared = differ = 0
        for symbol, ours in found.data["values"].items():
            known = [x for x in splits.get(symbol, []) if x[0] <= day]
            # The first day that the filter loads: Wilder's averages feel where they start.
            first = day - timedelta(253 * 7 // 5 + 25)
            rows = direct.corrected([r for r in prices[symbol] if first <= r[0] <= day], known)
            frame = pd.DataFrame(rows, columns=["day", "open", "high", "low", "close", "volume"])
            frame.index = pd.DatetimeIndex(frame.pop("day"))
            held = {r[0]: r[4] for r in index if first <= r[0] <= day}
            series = pd.Series(held.values(), index=pd.DatetimeIndex(held))
            for name, theirs in by_pandas(frame, series).items():
                compared += 1
                if abs(ours[name] - theirs) > 1e-6 * max(1, abs(theirs)):
                    differ += 1
                    print("   ", symbol, name, round(ours[name], 4), round(theirs, 4))
        shares, unknown, left = (len(found.data[k]) for k in ("values", "unknown", "left_out"))
        print(f"{day}: {shares} shares, {compared} figures, {differ} differ;",
              f"{unknown} could not be judged, {left} left out")  # fmt: skip


if __name__ == "__main__":
    main()
