"""What the macro capabilities share: series as they were known on a day."""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

import pandas as pd

from finbuzz.data.contracts import DataGap, Figure
from finbuzz.finance import economy as sums
from finbuzz.services.kit import Context

SERVICE = "Macro & Cross-Asset"


class Check(NamedTuple):
    indexes: tuple[str, ...]
    """The levels the rate is worked out from, one series for each base year."""
    step: float
    """Points from one month to the next above which a rate that no index can check is not
    used."""


CHECKED = {
    "in.iip_yoy": Check(("in.iip_index_2022_23", "in.iip_index_2011_12"), 5.0),
    "in.cpi_yoy": Check(("in.cpi_index_2024", "in.cpi_index_2012"), 3.0),
    "in.food_cpi_yoy": Check(("in.food_cpi_index_2024", "in.food_cpi_index_2012"), 6.0),
}


def points(ctx: Context, name: str, day: date) -> list[Figure]:
    """Every value the public knew on that day, oldest period first. Empty when there is none."""
    try:
        found = ctx.data.series(name, known_on=day)
    except DataGap:
        return []
    return sorted((f for f in found if f.known_on <= day), key=lambda f: f.period_end)


def checked(ctx: Context, series: str, name: str, day: date) -> tuple[list[Figure], list[str]]:
    """The values that may be used, and what a person must be told about the others and about a
    large step in the newest one."""
    found = points(ctx, series, day)
    check = CHECKED.get(series)
    if check is None or not found:
        return found, []
    indexes = [{(f.period_end.year, f.period_end.month): f.value for f in points(ctx, n, day)}
               for n in check.indexes]  # fmt: skip
    doubted = sums.doubts([(f.period_end, f.value) for f in found], indexes, check.step)
    out = {d.end for d in doubted}
    kept = [f for f in found if f.period_end not in out]
    said, newest = [], found[-1].period_end
    for one in doubted:
        if one.end != newest:
            continue
        why = (
            f"The index of the same source gives {one.worked:.1f}%."
            if one.worked is not None
            else f"No index of the source can bear out the step from {one.before:g}%."
        )
        said.append(f"Looks wrong, not used: {name.lower()} for {one.end:%b %Y} at "
                    f"{one.value:g}%. {why}")  # fmt: skip
    older = [d for d in doubted if d.end != newest]
    for some, why in (
        (
            [d for d in older if d.worked is not None],
            "the index of the source gives another figure",
        ),
        ([d for d in older if d.worked is None], "no index can bear out so large a step"),
    ):
        if some:
            said.append(f"{len(some)} earlier value{'s' if len(some) > 1 else ''} of "
                        f"{name.lower()} not used: {why}.")  # fmt: skip
    if newest not in out and all(sums.worked(i, newest) is None for i in indexes):
        said.append(f"No index of the source can check the newest {name.lower()}, so it is taken "
                    "as published.")  # fmt: skip
    return kept, said + _large_step(kept, indexes, check.step, name, newest)


def _large_step(
    kept: list[Figure], indexes: list[dict], step: float, name: str, newest: date
) -> list[str]:
    """A newest value far from the one before is used when an index gives it, and said so."""
    if len(kept) < 2 or kept[-1].period_end != newest:
        return []
    now, before = kept[-1], kept[-2]
    if abs(now.value - before.value) <= step:
        return []
    year, month = now.period_end.year, now.period_end.month
    for index in indexes:
        given = sums.worked(index, now.period_end)
        if given is not None and abs(given - now.value) <= sums.SLACK:
            return [
                f"A large step in {name.lower()}, from {before.value:g}% to {now.value:g}%. The "
                f"index of the source gives it too, {index[year, month]:g} against "
                f"{index[year - 1, month]:g} a year before, so it is used. The rate compares two "
                "months a year apart, so an unusual month a year ago moves it."
            ]
    return []


def as_series(found: list[Figure]) -> pd.Series:
    return pd.Series([f.value for f in found], pd.DatetimeIndex([f.period_end for f in found]),
                     dtype=float)  # fmt: skip
