"""May a test over many shares and years use this data? A gate for index members and their prices.

The method and limits of upstream's research panel check: the members of each day are compared with
the prices that are there, so a list of today's members or a missing bankrupt company is seen.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Literal, NamedTuple

from finbuzz.data import quality
from finbuzz.data.contracts import Bar

MIN_YEARLY_CHANGE = 0.01
"""Upstream: part of the members that must leave each year. Less looks like today's list."""
CHANGE_FROM_DAYS = 365
TAIL_DAYS = 2
MOST_EXAMPLES = 20


class Finding(NamedTuple):
    code: str
    blocks: bool
    text: str
    examples: tuple[str, ...] = ()


class Panel(NamedTuple):
    status: Literal["PASS", "WARN", "INSUFFICIENT_DATA"]
    findings: list[Finding]
    coverage: list[tuple[date, int, int]]
    """Day, members, members with a price."""


def check(
    days: Sequence[date], roster: Mapping[date, frozenset[str]],
    prices: Mapping[str, Sequence[Bar]], uncorrected: Sequence[str] = (),
) -> Panel:  # fmt: skip
    """`roster` holds the members from its day until the next one that is named. `prices` are the
    corrected prices of every share that was a member at any time; `uncorrected` names those that
    could not be corrected for splits."""
    expected = _expected(days, roster)
    held = {s: {r.day for r in rows} for s, rows in prices.items()}
    coverage = [(d, len(m), sum(d in held.get(s, ()) for s in m)) for d, m in expected.items()]
    found = [
        *_days_without(expected, coverage), *_shares(expected, held), *_prices(expected, prices),
        *_turnover(days, roster),
    ]  # fmt: skip
    if uncorrected:
        text = "members whose splits are not known, so their old prices may be wrong"
        found.append(_finding("splits_unknown", True, text, sorted(uncorrected)))
    status = "PASS" if not found else "WARN"
    return Panel("INSUFFICIENT_DATA" if any(f.blocks for f in found) else status, found, coverage)


def _expected(days: Sequence[date], roster: Mapping[date, frozenset[str]]) -> dict:
    listed = sorted(roster)
    return {
        d: roster[max((r for r in listed if r <= d), default=listed[0])] if listed else frozenset()
        for d in days
    }


def _days_without(expected: Mapping, coverage: Sequence[tuple[date, int, int]]) -> list[Finding]:
    found = []
    if empty := [f"{d}" for d, members, _ in coverage if not members]:
        found.append(_finding("no_members", True, "days without any known member", empty))
    low = [f"{d}: {seen} of {members}" for d, members, seen in coverage
           if members and seen / members < quality.MIN_COVERAGE]  # fmt: skip
    if low:
        text = f"days on which fewer than {quality.MIN_COVERAGE:.0%} of the members have a price"
        found.append(_finding("coverage_low", True, text, low))
    missing = sum(members - seen for _, members, seen in coverage)
    if missing and not low:
        found.append(Finding("prices_missing", False, f"{missing} single prices are missing"))
    return found


def _shares(expected: Mapping[date, frozenset[str]], held: Mapping[str, set]) -> list[Finding]:
    member_days: dict[str, list[date]] = {}
    for day, members in expected.items():
        for symbol in members:
            member_days.setdefault(symbol, []).append(day)
    never, thin, stopped = [], [], []
    for symbol, days in sorted(member_days.items()):
        seen = [d for d in days if d in held.get(symbol, ())]
        lost = len(days) - len(seen)
        if not seen:
            never.append(symbol)
        elif (tail := sum(d > seen[-1] for d in days)) > TAIL_DAYS:
            stopped.append(f"{symbol}: {tail} days after {seen[-1]}")
        elif len(seen) / len(days) < quality.MIN_OWN_COVERAGE and lost > quality.MAX_MISSING_DAYS:
            thin.append(f"{symbol}: {len(seen)} of {len(days)} days")
    kinds = (
        ("never_seen", "members without any price; leaving them out makes a test look too good",
         never),
        ("stopped", "members whose prices stop while they are still in the index", stopped),
        ("share_thin", f"members with prices on fewer than {quality.MIN_OWN_COVERAGE:.0%} of "
         "their days", thin),
    )  # fmt: skip
    return [_finding(code, True, text, names) for code, text, names in kinds if names]


def _prices(expected: Mapping[date, frozenset[str]], prices: Mapping) -> list[Finding]:
    bad: dict[str, list[str]] = {}
    for symbol, rows in sorted(prices.items()):
        for fault in [*quality.impossible(rows), *quality.doubled(rows), *quality.jumps(rows)]:
            if symbol in expected.get(fault.day, ()):
                bad.setdefault(fault.kind, []).append(f"{symbol} {fault.day}: {fault.text}")
    kinds = (
        ("impossible", True, "prices that no trading day can have"),
        ("double", True, "one day twice"), ("order", True, "days that are out of order"),
        ("split", True, "jumps like a split that nobody corrected"),
        ("move", False, "very large moves in one day; look at the news of that day"),
    )  # fmt: skip
    return [_finding(k, blocks, text, bad[k]) for k, blocks, text in kinds if k in bad]


def _turnover(days: Sequence[date], roster: Mapping[date, frozenset[str]]) -> list[Finding]:
    span = (days[-1] - days[0]).days if days else 0
    lists = [roster[d] for d in sorted(roster)]
    if span < CHANGE_FROM_DAYS or not lists:
        return []
    everyone = frozenset().union(*lists)
    left = len(everyone - lists[-1])
    needed = max(1, math.ceil(len(everyone) * span / 365.25 * MIN_YEARLY_CHANGE))
    if left >= needed:
        return []
    text = (
        f"only {left} members left in {span} days, at least {needed} were expected: it looks like "
        "today's list used for the past"
    )
    return [Finding("list_never_changes", True, text)]


def _finding(code: str, blocks: bool, text: str, all_of: list[str]) -> Finding:
    return Finding(code, blocks, f"{len(all_of)} {text}", tuple(all_of[:MOST_EXAMPLES]))
