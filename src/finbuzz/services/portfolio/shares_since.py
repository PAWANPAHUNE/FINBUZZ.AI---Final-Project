"""Splits and bonuses after the day on which saved holdings were counted.

Prices are the real ones of each day. With the old number of shares a holding would look halved on
the morning after a 1:1 bonus. So the number is brought up to the day of the price, and the answer
says so: whether the new shares are in the account, only the next statement can prove.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import accumulate, islice, pairwise
from math import prod
from typing import TYPE_CHECKING, Any

from finbuzz.data.contracts import BESIDE, Bars, DataGap
from finbuzz.files import accounts
from finbuzz.finance.performance import ratio
from finbuzz.services.kit import Context

if TYPE_CHECKING:  # An import at run time would go in a circle.
    from finbuzz.services.portfolio.content import Draft, Row

BEFORE = timedelta(10)
"""The count may be of a holiday, so prices are read from a little earlier."""
SAME = 1e-6
SPLIT, UNSURE = "split_since", "actions_unsure"
CLOSE = 0.001
"""How far prices, which are rounded, may be from what the list of splits makes."""
NOT_READ = (
    "the prices show a split or bonus that could not be read, so the number of shares is not known"
)


@dataclass(frozen=True)
class Since:
    """The drafts with the number of shares of today, and what is to be said about it."""

    drafts: list[Draft]
    notes: list[str] = field(default_factory=list)
    code: str = ""
    unsure: frozenset[str] = frozenset()
    """Shares of which nobody knows whether they had a split or bonus since."""
    unknown: frozenset[str] = frozenset()
    """Shares that had one, and nobody knows which. Their number today is not worked out."""
    cut: bool = False
    """A part of a share was cut, so the rest of the account in other portfolios matters."""


def correct(
    ctx: Context, drafts: Sequence[Draft], counted: Sequence[date],
    found: Mapping[str, Mapping[str, Any]], market: str, on: date | None,
    shown: Callable[[int, Row], bool] = lambda n, row: True,
) -> Since:  # fmt: skip
    """`shown`: which rows of which draft are asked for. The others are of the same accounts."""
    asked: dict[str, list[str]] = {}
    for draft, day in zip(drafts, counted, strict=True):
        for row in draft.rows:
            seen = found.get(row.symbol, {}) if not row.why else {}
            if seen.get("price") and seen.get("kind") != "fund" and seen["day"] > day.isoformat():
                asked.setdefault(row.symbol, []).append(day.isoformat())
    if not asked:
        return Since(list(drafts))
    known = ctx.step("splits", lambda: _splits(ctx, asked, market, on))
    brought = brought_up(drafts, [
        [None if r.why else known["by"].get(f"{r.symbol} {day}") for r in draft.rows]
        for draft, day in zip(drafts, counted, strict=True)
    ], shown)  # fmt: skip
    notes, unknown = brought.notes, frozenset(known["unknown"])
    if brought.unclear:
        notes.append(unclear_note(brought.unclear))
    made = in_drafts(drafts, brought.rows, unknown | brought.unclear)
    if unknown:
        notes.append(
            "The prices show a split or bonus of these since the holdings were counted, but which "
            f"one could not be read: {', '.join(sorted(unknown))}. Their number today and their "
            "value are not worked out; the number shown is the one you saved. Save the holdings "
            "again from your account."
        )
    if unsure := known["unsure"]:
        notes.append(
            "Whether these had a split or bonus since the holdings were counted is not known: "
            f"{', '.join(unsure)}. Their numbers are as you saved them."
        )
    unknown |= brought.unclear
    code = SPLIT if known["by"] else UNSURE if unsure or unknown else ""
    return Since(made, notes, code, frozenset(unsure), unknown, bool(brought.cut))


def unclear_note(symbols: Collection[str]) -> str:
    return (
        f"A split or bonus left a part of a share of {', '.join(sorted(symbols))}. It is not "
        "known which of the holdings lay together in one account then. Their number today and "
        "their value are not worked out; the number shown is the one you saved. Name the account "
        "of each holding, and count all of them on one day."
    )


def in_drafts(drafts: Sequence[Draft], rows: Sequence[Row], unread: Collection[str]) -> list[Draft]:
    """The rows back in their portfolios. A price of the day of the count is no price of the
    shares that are held now, where nobody knows how many those are."""
    left = iter([r.model_copy(update={"price": None}) if r.symbol in unread else r for r in rows])
    return [d.model_copy(update={"rows": list(islice(left, len(d.rows)))}) for d in drafts]


def _splits(ctx: Context, asked: dict[str, list[str]], market: str, on: date | None) -> dict:
    """Read once in a run. A split is only asked for by name where the prices show that one is."""
    start = date.fromisoformat(min(d for days in asked.values() for d in days)) - BEFORE
    names = sorted(asked)
    right, _ = ctx.data.many_bars(names, start, on, market=market, known_on=on)
    real, _ = ctx.data.many_bars(names, start, on, market=market, adjusted=False)
    by: dict[str, dict] = {}
    unsure, unknown = [], []
    for name in names:
        lines = right.get(name), real.get(name)
        if None in lines or not lines[0].adjusted:
            unsure.append(name)
            continue
        for day in sorted(set(asked[name])):
            then = date.fromisoformat(day)
            times = _times(*lines, then)
            if times is not None and abs(times - 1) > SAME:
                times /= _beside(ctx, name, then, lines[1].last.day, market, on)
            if times is None:
                unsure.append(name)
            elif abs(times - 1) > SAME:
                if change := _named(ctx, name, then, lines[1].last.day, times, market, on):
                    by[f"{name} {day}"] = change
                else:
                    unknown.append(name)
    return {"by": by, "unsure": sorted(set(unsure)), "unknown": sorted(set(unknown))}


def _times(right: Bars, real: Bars, day: date) -> float | None:
    """How many shares one share of that day is on the last day, as the prices say it."""
    corrected = {b.day: b.close for b in right.rows}
    both = [b for b in real.rows if b.day in corrected and b.day <= day]
    if not both:
        return None
    then = both[-1]
    return then.close / corrected[then.day] if corrected[then.day] else None


def unread(
    ctx: Context, spans: Mapping[str, tuple[date, date]], market: str, on: date | None = None
) -> frozenset[str]:
    """Shares whose prices show a split or bonus after the first day and up to the last one that
    their list does not explain. Without prices of both kinds nothing is said of a share."""
    spans = {s: (first, last) for s, (first, last) in spans.items() if first < last}
    if not spans:
        return frozenset()
    names, start = sorted(spans), min(first for first, _ in spans.values()) - BEFORE
    end = max(last for _, last in spans.values())
    right, _ = ctx.data.many_bars(names, start, end, market=market, known_on=on)
    real, _ = ctx.data.many_bars(names, start, end, market=market, adjusted=False)
    found = set()
    for name, (first, last) in spans.items():
        lines = right.get(name), real.get(name)
        if None in lines or not lines[0].adjusted:
            continue
        then, now = _times(*lines, first), _times(*lines, last)
        if not then or not now:
            continue
        told = _beside(ctx, name, first, last, market, on) * _beside(
            ctx, name, first, last, market, on, ("split", "bonus"))  # fmt: skip
        if abs(then / now / told - 1) > CLOSE:
            found.add(name)
    return frozenset(found)


def _beside(
    ctx: Context, symbol: str, day: date, until: date, market: str, on: date | None,
    kinds: Collection[str] = BESIDE,
) -> float:  # fmt: skip
    """What a demerger or a rights issue took from the price. It gave no more of these shares."""
    try:
        listed = ctx.data.actions(symbol, market=market, known_on=on)
    except DataGap:
        return 1.0
    return prod(a.value for a in listed if a.kind in kinds and day < a.ex_day <= until)


def _named(
    ctx: Context, symbol: str, day: date, until: date, times: float, market: str, on: date | None
) -> dict | None:  # fmt: skip
    """The exact ratios and the days, from the list of splits. None when the list cannot be read
    or does not make what the prices show: how many shares there are now then hangs on the order
    of events that nobody knows."""
    try:
        listed = [a for a in ctx.data.actions(symbol, market=market, known_on=on)
                  if a.kind in ("split", "bonus") and day < a.ex_day <= until]  # fmt: skip
    except DataGap:
        return None
    listed.sort(key=lambda a: a.ex_day)
    each = [ratio(a.value) for a in listed]
    if not listed or abs(float(prod(each)) / times - 1) > CLOSE:
        return None
    return {"each": [str(f) for f in each],
            "said": [f"{a.kind} on {a.ex_day:%d %b %Y}" for a in listed]}  # fmt: skip


@dataclass(frozen=True)
class Brought:
    """Rows with the shares of today."""

    rows: list[Row]
    notes: list[str]
    cut: frozenset[str]
    """Shares of which a part was cut from an account."""
    unclear: frozenset[str]
    """Shares of which it is not known from what a part was cut. They keep the saved number."""


def brought_up(
    drafts: Sequence[Draft], changes: Sequence[Sequence[Mapping | None]],
    shown: Callable[[int, Row], bool] = lambda n, row: True,
) -> Brought:  # fmt: skip
    """All rows of these portfolios, one after the other. Rows of one account are one holding at
    the depository, whichever portfolio they are saved in, so a part of a share is cut from their
    sum and not from each. `shown` says what is asked for: the rest only counts along."""
    places = [(n, row) for n, draft in enumerate(drafts) for row in draft.rows]
    rows = [row for _, row in places]
    all_changes = [change for each in changes for change in each]
    held: dict[tuple, list[int]] = {}
    for at, ((n, row), change) in enumerate(zip(places, all_changes, strict=True)):
        if not row.why and row.symbol:
            each = tuple(change["each"]) if change else ()
            one = _account(row)
            # A short form is only sure to be one account inside one portfolio.
            alone = n if one is None or one.short else ""
            held.setdefault((row.symbol, one, alone, each), []).append(at)
    ends = {key: _ends([rows[at] for at in group], key[-1]) for key, group in held.items()}
    parts = {key for key, counts in ends.items() if counts[-1][1]}
    made, notes, unclear = list(rows), [], set()
    for key, group in held.items():
        symbol, account, _, each = key
        mine = [at for at in group if shown(*places[at])]
        if not each or not mine:
            continue
        # Another group of rows may lie in the same account. Then the two are only sure to add up
        # where no part was cut, or none from the other one and it had the same splits.
        if key in parts and any(
            other != key and other[0] == symbol and _may_share(key, other)
            and (other in parts or other[-1] != each) for other in held
        ):  # fmt: skip
            unclear.add(symbol)
            continue
        after = [b[0] - a[0] for a, b in pairwise(ends[key])]
        costs = _costs([rows[at] for at in group], after, prod(map(Fraction, each)))
        for at, count, cost in zip(group, after, costs, strict=True):
            made[at] = rows[at].model_copy(
                update={"quantity": _decimal(count), "average_cost": cost}
            )
        before, now = (sum((some[at].quantity for at in mine), Decimal(0))
                       for some in (rows, made))  # fmt: skip
        more = " A part of a share is paid in money, which is not counted here."
        notes.append(
            f"{symbol}: {before.normalize():f} shares count as {now.normalize():f} "
            f"because of the {' and '.join(all_changes[group[0]]['said'])}, after these holdings "
            "were counted. Save the holdings again once the shares are in your account."
            + (more if key in parts else "")
        )
    made = [old if old.symbol in unclear else new for old, new in zip(rows, made, strict=True)]
    return Brought(made, notes, frozenset(k[0] for k in parts), frozenset(unclear))


def _may_share(key: tuple, other: tuple) -> bool:
    """Whether two groups of rows may lie in one account."""
    mine, theirs = key[1], other[1]
    if mine is None or theirs is None or mine == theirs:
        return True
    # "...1234 (1)" and "...1234 (2)" of one portfolio are two accounts.
    if mine.short and theirs.short and key[2] == other[2] and mine.words and theirs.words:
        return mine.words == theirs.words
    return accounts.may_be(mine, theirs)


def _account(row: Row) -> accounts.Who | None:
    """However it is written: AB-1234 is AB1234."""
    return accounts.who(row.account, row.account_id) if row.account else None


def _ends(rows: list[Row], each: Sequence[str]) -> list[tuple[Fraction, bool]]:
    """The shares of today up to each of these rows, and whether a part of one was cut."""
    sums = accumulate((Fraction(r.quantity) for r in rows), initial=Fraction(0))
    return [_count(count, [Fraction(f) for f in each]) for count in sums]


def _count(count: Fraction, ratios: list[Fraction]) -> tuple[Fraction, bool]:
    """The shares after each split or bonus in turn, and whether a part of one was cut."""
    whole = False
    for one in ratios:
        after = count * one
        # A part of a share is paid in money and not given, so the next split has none of it.
        cut = count.denominator == 1 and after.denominator != 1
        count, whole = Fraction(after // 1) if cut else after, whole or cut
    return count, whole


def _costs(group: list[Row], after: list[Fraction], times: Fraction) -> list[Decimal | None]:
    """What one share cost. Where rows share the parts of a share among them, what was paid for the
    shares that are left is divided as it was paid."""
    paid = [r.average_cost for r in group]
    total = sum((Fraction(r.quantity) for r in group), Fraction(0))
    whole = sum((Fraction(r.quantity) * Fraction(r.average_cost or 0) for r in group), Fraction(0))
    own = all(Fraction(r.quantity) * times == n for r, n in zip(group, after, strict=True))
    if own or len(group) == 1 or None in paid or not whole:
        return [None if c is None else _decimal(Fraction(c) / times) for c in paid]
    left = whole / total / times * sum(after)
    if not all(after):
        return [_decimal(left / sum(after)) if sum(after) else c for c in paid]
    return [_decimal(left * Fraction(r.quantity * r.average_cost) / whole / count)
            for r, count in zip(group, after, strict=True)]  # fmt: skip


def _decimal(count: Fraction) -> Decimal:
    return Decimal(count.numerator) / Decimal(count.denominator)
