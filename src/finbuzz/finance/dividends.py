"""Dividends of one share: in today's shares, by year, their rhythm, growth and yield.

The thresholds are those of the original skills in `tradermonty/claude-trading-skills`, named at
each constant. The data does not mark special dividends, so `odd_ones` only says which payments
look like one. A person decides.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from itertools import pairwise
from statistics import median

YEAR = 365.25
SLACK, SLACK_ONE, MOVED = 45, 92, 120
"""Days by which an ex-day moves from year to year, by which the only one of a year may be late,
and by which a meeting ever moved."""
NOISE = Fraction(1, 100_000)
"""Sources round a dividend after a split, so the same money differs in the sixth place."""
ODD, ODD_AGAIN = Fraction(3, 2), Fraction(3, 5)
MOST_SWING = 0.35
"""kanchi-dividend-sop: above this spread of the yearly sums the dividend follows the profit."""
CUT = Fraction(5, 100)
"""kanchi-dividend-sop: a fall of more than this is a cut, a smaller one may be currency."""


@dataclass(frozen=True)
class Paid:
    day: date
    """The ex-day."""
    amount: Fraction


def in_todays_shares(
    paid: Iterable[Paid], shared_out: Iterable[tuple[date, Fraction]]
) -> list[Paid]:
    """Money for one share as shares are counted now. Oldest first."""
    shared_out = list(shared_out)
    made = []
    for p in sorted(paid, key=lambda p: p.day):
        later = math.prod((f for day, f in shared_out if p.day < day), start=Fraction(1))
        made.append(Paid(p.day, p.amount / later))
    return made


def year_of(day: date, first_month: int) -> int:
    """The year, by the calendar year in which it begins."""
    return day.year if day.month >= first_month else day.year - 1


def by_year(paid: Sequence[Paid], first_month: int) -> dict[int, Fraction]:
    """The sums of the years in which there was a payment."""
    sums: dict[int, Fraction] = {}
    for p, year in zip(paid, _years_of(paid, first_month), strict=True):
        sums[year] = sums.get(year, Fraction(0)) + p.amount
    return dict(sorted(sums.items()))


def whole_years(paid: Sequence[Paid], first_month: int, running: int) -> dict[int, Fraction]:
    """The years before the running one. A year without a payment counts as zero. The first is
    left out when it had fewer payments than the next: it began in the middle."""
    count = Counter(_years_of(paid, first_month))
    sums, first = by_year(paid, first_month), min(count, default=running)
    if first + 1 < running and count[first] < count[first + 1]:
        first += 1
    return {y: sums.get(y, Fraction(0)) for y in range(first, running)}


def _years_of(paid: Sequence[Paid], first_month: int) -> list[int]:
    """The year each payment belongs to. One that comes every year at the turn of the year counts
    once in each, although its ex-day falls now before and now after it."""
    after = _followers(paid)[0]
    years = [year_of(p.day, first_month) for p in paid]
    for start in sorted(set(range(len(paid))) - set(after.values())):
        row = [start]
        while row[-1] in after:
            row.append(after[row[-1]])
        begins = Counter(years[i] - n for n, i in enumerate(row))
        usual = min(begins, key=lambda y: (-begins[y], y))
        for n, i in enumerate(row):
            years[i] = usual + n
    return years


def growth(first: Fraction | float, last: Fraction | float, years: int) -> float:
    """The steady yearly growth in percent."""
    if first <= 0 or last <= 0 or years <= 0:
        raise ValueError("growth needs amounts above zero")
    return ((float(last) / float(first)) ** (1 / years) - 1) * 100


def fell(before: Fraction, now: Fraction, more_than: Fraction = Fraction(0)) -> bool:
    return now < before * (1 - more_than - NOISE)


def one_a_day(paid: Iterable[Paid]) -> list[Paid]:
    """An interim and a final dividend of the same ex-day are one payment. Oldest first."""
    sums: dict[date, Fraction] = {}
    for p in paid:
        sums[p.day] = sums.get(p.day, Fraction(0)) + p.amount
    return [Paid(day, amount) for day, amount in sorted(sums.items())]


def rhythm(paid: Sequence[Paid], rounds: int = 2) -> int | None:
    """Payments in a year: so many payments back lies the one of a year before, for each payment
    of the last `rounds` years. None: no steady rhythm, or no full year is known."""
    count, fits = len(paid), {}
    for n in range(1, 13):
        pairs = [(paid[i - n].day, paid[i].day)
                 for i in range(max(n, count - n * (rounds - 1)), count)]  # fmt: skip
        off = max((abs((b - a).days - YEAR) for a, b in pairs), default=YEAR)
        if off <= min(SLACK, YEAR / n / 2):
            fits[n] = off
    return min(fits, key=fits.get) if fits else None  # type: ignore[arg-type]


def _followers(paid: Sequence[Paid]) -> tuple[dict[int, int], float]:
    """For each payment the one that took its place a year later, and the days for which a payment
    may be late. Without a word from the company only the days can tell which is which."""
    usual = median((b.day - a.day).days for a, b in pairwise(paid)) if len(paid) > 1 else YEAR
    near, far = min(SLACK, usual / 2), min(MOVED, usual / 3)
    pairs = []
    for i, p in enumerate(paid):
        for j in range(i + 1, len(paid)):
            if (off := (paid[j].day - p.day).days - YEAR) > MOVED:
                break
            pairs.append((i, j, off))
    after: dict[int, int] = {}
    taken: set[int] = set()

    def join(i: int, j: int) -> None:
        if i not in after and j not in taken:
            after[i] = j
            taken.add(j)

    for i, j, off in sorted(pairs, key=lambda p: abs(p[2])):
        if abs(off) <= near:
            join(i, j)
    for i, j, off in sorted(pairs, key=lambda p: (p[0], abs(p[2]))):
        # A meeting that moved by months. An early payment may as well be a new one beside the old
        # one, so it only counts right after a payment that has come every year.
        if near < abs(off) <= far and (off > 0 or (i in taken and j == i + 1)):
            join(i, j)
    return after, min(SLACK_ONE, max(near, far))


def odd_ones(paid: Sequence[Paid]) -> list[Paid]:
    """Payments that look special: half as much again as usual, and with no payment of a like
    size about a year before or after."""
    if len(paid) < 4:
        return []
    usual = median(p.amount for p in paid)
    return [
        p for p in paid
        if p.amount > usual * ODD and not any(
            q.amount >= p.amount * ODD_AGAIN and 305 <= abs((q.day - p.day).days) <= 425
            for q in paid
        )
    ]  # fmt: skip


@dataclass(frozen=True)
class _Round:
    """The payments that hold on a day: each until the same one comes a year later."""

    here: list[Paid]
    before: list[Paid | None]
    """For each of them the one of the year before."""
    gone: list[Paid]
    """Came the year before and not again, though it is overdue."""


def _round(paid: Sequence[Paid], day: date) -> _Round:
    known = [p for p in paid if p.day <= day]
    after, late = _followers(known)
    earlier = {j: known[i] for i, j in after.items()}
    made = _Round([], [], [])
    for i, p in enumerate(known):
        age = (day - p.day).days
        if i in after or age > 2 * 365 + late:
            continue
        if age > 365 + late:
            made.gone.append(p)
        else:
            made.here.append(p)
            made.before.append(earlier.get(i))
    return made


def last_round(paid: Sequence[Paid], day: date) -> list[Paid]:
    """The payments of the year up to `day`, each kind once: ex-days move by some weeks from year
    to year, so 365 days can hold one of them twice or not at all."""
    found = _round(paid, day)
    # Where one did not come again, the others may have stopped as well.
    return [p for p in found.here if not found.gone or (day - p.day).days <= 365]


SOON = 14
"""Days for which the usual payment may still follow one that came early and was small."""


@dataclass(frozen=True)
class Lately:
    """What became of the dividend since the last whole year."""

    state: str
    """fine; cut (lower than the year before); late (one that came the year before did not come
    again); less (lower, but more may be to come: a new interim, or a change to four a year)."""
    now: Fraction
    before: Fraction


def lately(paid: Sequence[Paid], day: date) -> Lately:
    found = _round(paid, day)
    old = [p for p in found.before if p]
    now, before = _sum(found.here), _sum([*old, *found.gone])
    if not found.here:
        return Lately("late" if any(p.day <= day for p in paid) else "fine", now, before)
    if not fell(before, now, CUT):
        return Lately("fine", now, before)
    if found.gone:
        return Lately("late", now, before)
    early = any(was and p.amount < was.amount and (day - was.day).days < 365 + SOON
                for p, was in zip(found.here, found.before, strict=True))  # fmt: skip
    return Lately("less" if early or None in found.before else "cut", now, before)


def _sum(paid: Iterable[Paid]) -> Fraction:
    return sum((p.amount for p in paid), Fraction(0))


def yearly_rate(paid: Sequence[Paid], day: date) -> Fraction:
    """What one share paid in the year up to `day`."""
    return _sum(last_round(paid, day))


def swing(sums: Sequence[Fraction]) -> float | None:
    """The spread of yearly sums against their mean."""
    if len(sums) < 3 or not (mean := sum(sums) / len(sums)):
        return None
    return math.sqrt(sum(float(s - mean) ** 2 for s in sums) / len(sums)) / float(mean)


def month_ends(last: date, count: int) -> list[date]:
    """The last days of the `count` months before the month of `last`, oldest first."""
    ends, day = [], last.replace(day=1)
    for _ in range(count):
        day -= timedelta(1)
        ends.append(day)
        day = day.replace(day=1)
    return ends[::-1]


def usual_yield(
    paid: Sequence[Paid], closes: Sequence[tuple[date, float]], day: date, months: int = 60,
    needed: float = 0.9,
) -> tuple[float | None, int]:  # fmt: skip
    """Mean of the dividend of a year over the price at each month's end, in percent, and
    the number of months that count. None when fewer than `needed` of them do.

    Both sides must be in today's shares. A month needs a price from its last seven days.
    """
    days = [d for d, _ in closes]
    found = []
    first = min((p.day for p in paid), default=day)
    for end in month_ends(day, months):
        at = bisect_right(days, end) - 1
        # Twelve months of dividends are only known a year after the first one.
        if at < 0 or (end - days[at]).days > 6 or (end - first).days < 365:
            continue
        if yearly := yearly_rate(paid, end):
            found.append(float(yearly) / closes[at][1] * 100)
    enough = len(found) >= months * needed
    return (sum(found) / len(found) if enough else None), len(found)


@dataclass(frozen=True)
class Bought:
    day: date
    price: Fraction
    shares: int
    money: Fraction
    """The dividend after tax that came in on this day."""


@dataclass(frozen=True)
class Reinvested:
    shares: Fraction
    """At the end, with everything bought from dividends."""
    left: Fraction
    """Money too small for one more share, and dividends that had not come by the last day."""
    bought: tuple[Bought, ...]
    kept_shares: Fraction
    """Without reinvesting."""
    kept_cash: Fraction


def reinvest(
    quantity: Fraction, paid: Iterable[Paid], shared_out: Iterable[tuple[date, Fraction]],
    prices: Sequence[tuple[date, Fraction]], tax: Fraction, wait: int,
) -> Reinvested:  # fmt: skip
    """Buys whole shares with each dividend after tax, `wait` days after its ex-day, at the first
    close from then on. Everything is in the shares and prices of each day, not of today.

    A share bought with a dividend gets the next ones, and a bonus or split multiplies all.
    """
    end = prices[-1][0]
    events = [(d, 0, "share_out", f) for d, f in shared_out] + [
        (p.day, 1, "paid", p.amount) for p in paid
    ]
    days = [d for d, _ in prices]
    held = kept = quantity
    left = cash = late = Fraction(0)
    coming: list[tuple[date, Fraction]] = []
    bought: list[Bought] = []

    def spend(until: date) -> None:
        nonlocal held, left
        while coming and coming[0][0] <= until:
            day, money = coming.pop(0)
            price = prices[days.index(day)][1]
            count = (left + money) // price
            held, left = held + count, left + money - count * price
            bought.append(Bought(day, price, int(count), money))

    for day, _, kind, value in sorted(events, key=lambda e: e[:2]):
        if not days[0] <= day <= end:
            continue
        # A share bought on the ex-day itself gets no part of what is paid on that day.
        spend(day - timedelta(1))
        if kind == "share_out":
            held, kept = held * value, kept * value
            continue
        money = held * value * (1 - tax)
        cash += kept * value * (1 - tax)
        on = next((d for d in days if d >= day + timedelta(wait)), None)
        if on is None:
            late += money
        else:
            coming.append((on, money))
    spend(end)
    return Reinvested(held, left + late, tuple(bought), kept, cash)
