"""Decides by how much old prices of a share must be corrected, from everything that was said.

Three witnesses: what the exchange named, what Yahoo named, and what Yahoo did without naming it.
Yahoo gives prices that it corrected already, also for rights issues and demergers and now and
then for a bonus it does not list. The exchange's real price divided by Yahoo's shows that. Where
they differ the price of the day decides, and what cannot be decided is named and never guessed.

A factor is the price before divided by the price after. For a split and a bonus that is also the
number of shares after for one before.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from statistics import median
from typing import Literal, NamedTuple

from finbuzz.data.adjust import CLEAR, NEAR_DAYS, SMALL, fell, place
from finbuzz.data.contracts import Bar
from finbuzz.data.purposes import Rights

SAME = 0.0025
"""The two sources differ by less than this on an ordinary day. The smallest rights issue that was
seen, Grasim's of 2024, is 0.004."""
COINS = 0.006
"""Yahoo rounds to a hundredth, and that is much for a price below a few rupees."""
AGREE = 0.02
"""Two factors for one event are the same up to this."""
CLOSE_BY = timedelta(7)
"""Two days that are no further apart than this are neighbours: nothing happened unseen."""
FACES = (1, 2, 5, 10)
UNSURE = 0.01
"""The face value of a share is not in the list, and a rights price is the premium above it. When
the usual ones lead to factors further apart than this, the terms do not decide."""
SEEN = math.log(1.02)
"""A fall as small as this is seen between two prices of the exchange itself, one day apart."""
SLIPS = 2
"""So many odd prices at the very end are Yahoo's mistakes. Its newest price is the real one."""
PLAIN_FALL = 1.15
"""A "scheme of arrangement" can mean anything. From this fall on it took a part of the company."""
WHOLE = ((2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (8, 1), (10, 1), (3, 2), (4, 3), (5, 4), (5, 2))
"""A correction without a name that is one of these was a bonus or a split."""
Kind = Literal["split", "bonus", "rights", "demerger", "scheme", "capital_reduction", "unnamed"]
SHARES = ("split", "bonus")
BOTH = ("yahoo", "nse_files")
"""The exchange's price divided by Yahoo's shows it, so both sources made it."""
SAID = {"rights": "a rights issue", "demerger": "a demerger", "scheme": "a scheme of arrangement",
        "capital_reduction": "a capital reduction"}  # fmt: skip


class Said(NamedTuple):
    """One source named one event."""

    day: date
    kind: str
    factor: float | None
    source: str
    rights: Rights | None = None


class Step(NamedTuple):
    day: date
    factor: float
    kind: Kind
    sources: tuple[str, ...]
    note: str = ""


class Note(NamedTuple):
    day: date
    text: str
    step: Step | None = None
    """What the exchange named, where it is in doubt."""


class Change(NamedTuple):
    """The exchange's price divided by Yahoo's was one number up to `last` and another from `first`
    on. `factor`: the first number divided by the second."""

    last: date
    first: date
    factor: float

    @property
    def sharp(self) -> bool:
        return self.first - self.last <= CLOSE_BY


class Decided(NamedTuple):
    rows: list[Bar]
    """The real prices of each day: the exchange's, and between them Yahoo's on its level."""
    steps: list[Step]
    levels: list[tuple[date, float]]
    """From each day on, what Yahoo's prices must be multiplied by to be real."""
    paid: list[tuple[date, float]]
    """The same for its dividends. It never takes a demerger out of those."""
    notes: list[Note]
    doubts: list[Note]
    """Why prices before that day cannot be corrected."""

    def lifts(self, day: date) -> float:
        """What a dividend of Yahoo must be multiplied by."""
        return next(by for since, by in reversed(self.paid) if since <= day)


def decide(
    exchange: Sequence[Bar], yahoo: Sequence[Bar], said: Iterable[Said], symbol: str
) -> Decided:
    """Both oldest first. `yahoo`: lifted by the splits that Yahoo itself names."""
    return _Judge(exchange, yahoo, list(said), symbol).decided()


# What Yahoo did without naming it


def changes(exchange: Sequence[Bar], yahoo: Sequence[Bar]) -> tuple[list[Change], float]:
    """The days on which the relation of the two changed for good, and the relation at first."""
    theirs = {b.day: b.close for b in yahoo}
    both = [(b.day, b.close / theirs[b.day], b.close) for b in exchange if theirs.get(b.day)]
    if not both:
        return [], 1.0
    newest = yahoo[-1].day
    if newest > both[-1][0]:
        # A website's newest price is always the real one.
        both.append((newest, 1.0, yahoo[-1].close))
    parts: list[list[tuple[date, float, float]]] = [[both[0]]]
    for n, one in enumerate(both[1:], 1):
        if _alike(one, parts[-1][0]):
            parts[-1].append(one)
        elif n + 1 < len(both) and not _alike(both[n + 1], parts[-1][0]) or one[0] == newest:
            parts.append([one])
    parts = _without_own_errors(parts)
    real = (newest, 1.0, yahoo[-1].close)
    odd = 0
    while len(parts) > 1 and not _alike(parts[-1][-1], real):
        odd += len(parts[-1])
        if odd > SLIPS:
            break
        parts.pop()
    by = [median(r for _, r, _ in part) for part in parts]
    found = [Change(a[-1][0], b[0][0], by[n] / by[n + 1])
             for n, (a, b) in enumerate(zip(parts, parts[1:], strict=False))]  # fmt: skip
    return found, by[0]


def _alike(a: tuple[date, float, float], b: tuple[date, float, float]) -> bool:
    return abs(a[1] / b[1] - 1) <= max(SAME, COINS / min(a[2], b[2]))


def _without_own_errors(parts: list[list]) -> list[list]:
    """A stretch on another level that then goes back to the same one is a mistake of Yahoo."""
    made: list[list] = []
    for part in parts:
        if len(made) >= 2 and _alike(part[0], made[-2][0]):
            made.pop()
            made[-1].extend(part)
        else:
            made.append(list(part))
    return made


# Putting the witnesses together


class _Event:
    """All that was said about one moment: ex-days a few days apart are one event."""

    def __init__(self, first: Said) -> None:
        self.said = [first]
        self.hidden = 1.0
        """What Yahoo did there without naming it."""
        self.change: Change | None = None

    def near(self, one: Said) -> bool:
        return any(abs((one.day - s.day).days) <= NEAR_DAYS for s in self.said)

    def of(self, source: str) -> float | None:
        """The product of the splits and bonuses that this source named."""
        named = [s.factor for s in self.said if s.source == source and s.factor]
        return math.prod(named) if named else None

    @property
    def day(self) -> date:
        """The exchange knows its own ex-days best."""
        ours = [s.day for s in self.said if s.source != "yahoo"]
        return min(ours or [s.day for s in self.said])

    @property
    def kind(self) -> str:
        """Of two names for one event the one with the clear effect."""
        order = (*SHARES, "demerger", "rights", "capital_reduction", "scheme")
        ours = [s.kind for s in self.said if s.source != "yahoo"] or [s.kind for s in self.said]
        return min(ours, key=order.index)

    @property
    def theirs(self) -> float:
        """The whole of what Yahoo thinks."""
        return (self.of("yahoo") or 1.0) * self.hidden


class _Judge:
    def __init__(
        self, exchange: Sequence[Bar], yahoo: Sequence[Bar], said: list[Said], symbol: str
    ) -> None:
        self._exchange = {b.day: b for b in exchange}
        self._yahoo, self._symbol = yahoo, symbol
        self._events: list[_Event] = []
        for one in sorted(said, key=lambda s: s.day):
            if self._events and self._events[-1].near(one):
                self._events[-1].said.append(one)
            else:
                self._events.append(_Event(one))
        self._changes, self._begins = changes(exchange, yahoo)
        self._notes: list[Note] = []
        self._doubts: list[Note] = []
        self._steps: list[Step] = []

    def decided(self) -> Decided:
        unnamed = [c for c in self._changes if not self._explained(c)]
        levels = self._levels()
        paid = self._levels(dividends=True)
        self.rows = self._merged(levels)
        self._days = [b.day for b in self.rows]
        for event in self._events:
            if event.change or (self._days and event.day > self._days[0]):
                self._judge(event)
            elif factor := event.of("nse_files") or event.of("yahoo"):
                # No price here is from before it, so none can show it, and none is corrected.
                named = tuple(dict.fromkeys(s.source for s in event.said if s.factor))
                self._steps.append(Step(event.day, factor, event.kind, named))
        for change in unnamed:
            self._keep_unnamed(change)
        return Decided(self.rows, sorted(self._steps), levels, paid, self._notes, self._doubts)

    def _explained(self, change: Change) -> bool:
        """Gives the change to the events it belongs to. False: nobody named one."""
        spare = timedelta(NEAR_DAYS) if change.sharp else timedelta(0)
        near = [e for e in self._events
                if change.last - spare < e.day <= change.first + spare]  # fmt: skip
        open_ones = [e for e in near if (f := e.of("nse_files")) is not None
                     and not _agree(f, e.of("yahoo") or 1.0)]  # fmt: skip
        missing = math.prod(e.of("nse_files") / (e.of("yahoo") or 1.0) for e in open_ones)
        if open_ones and _agree(missing, change.factor):
            for e in open_ones:
                e.hidden, e.change = e.of("nse_files") / (e.of("yahoo") or 1.0), change
            return True
        others = [e for e in near if e.kind not in SHARES] or open_ones or near
        if not others or (len(others) > 1 and not change.sharp):
            return False
        best = min(others, key=lambda e: abs((e.day - change.first).days))
        best.hidden, best.change = change.factor, change
        return True

    def _levels(self, *, dividends: bool = False) -> list[tuple[date, float]]:
        """`dividends`: without what Yahoo never takes out of those."""
        made, by = [(date.min, self._begins)], self._begins
        if dividends:
            passed = math.prod(self._left(c) for c in self._changes)
            made, by = [(date.min, by / passed)], by / passed
        for change in self._changes:
            if dividends and self._left(change) != 1:
                continue
            mine = [e for e in self._events if e.change is change]
            for e in mine:
                by /= e.hidden
                made.append((e.day if not change.sharp else change.first, by))
            if not mine:
                by /= change.factor
                made.append((change.first, by))
        return made

    def _left(self, change: Change) -> float:
        """The whole change when a part of the company left, by its name or by its size."""
        kinds = {e.kind for e in self._events if e.change is change}
        unnamed = not kinds and change.factor >= PLAIN_FALL and not is_whole(change.factor)
        return change.factor if unnamed or kinds & {"demerger", "scheme"} else 1.0

    def _merged(self, levels: list[tuple[date, float]]) -> list[Bar]:
        rows, at = dict(self._exchange), 0
        for bar in self._yahoo:
            while at + 1 < len(levels) and levels[at + 1][0] <= bar.day:
                at += 1
            if bar.day not in rows:
                rows[bar.day] = _times(bar, levels[at][1], self._taken(bar.day))
        return [rows[d] for d in sorted(rows)]

    def _taken(self, day: date) -> float:
        """What Yahoo took from the price of that day for something that changed no number of
        shares: a demerger, a rights issue, or a reason nobody names."""
        return math.prod(
            c.factor for c in self._changes if day < c.first
            and not any(e.change is c and e.kind in SHARES for e in self._events)
            and (any(e.change is c for e in self._events) or not is_whole(c.factor))
        )  # fmt: skip

    # One event

    def _judge(self, event: _Event) -> None:
        ours, theirs, kind = event.of("nse_files"), event.theirs, event.kind
        if kind not in SHARES:
            self._judge_other(event, kind)
            return
        if ours is None:
            named, day = event.of("yahoo") or 1.0, event.change.first if event.change else None
            if day and self._both_ours(day) and self._closer(day, named, theirs):
                # For some days Yahoo names a split and does not correct its older prices yet.
                self._take(event, named, ("yahoo",))
                return
            if not _agree(theirs, 1.0):
                # What it did not name shows only beside the exchange's price.
                self._take(event, theirs, BOTH if event.change else ("yahoo",))
            return
        if _agree(ours, theirs):
            self._take(event, ours, ("nse_files", "yahoo"))
            return
        found = self._closer(event.day, ours, theirs)
        if self._silent(event):
            # Only the price can deny it, and a small one cannot be seen in a price.
            found = found is not False or abs(math.log(ours)) < SMALL
        if found is None:
            step = Step(event.day, ours, kind, ("nse_files", "yahoo"))
            self._doubts.append(Note(event.day, (
                f"The sources disagree about the split or bonus of {self._symbol} on "
                f"{event.day:%d %b %Y}: "
                f"nse_files says {ours:g}, yahoo says {theirs:g}, and the price of that day does "
                "not decide it"), step))  # fmt: skip
            return
        true, source = (ours, "nse_files") if found else (theirs, "yahoo")
        other = f"yahoo says {theirs:g}" if found else f"nse_files says {ours:g}"
        note = (f"The split or bonus of {self._symbol} on {event.day:%d %b %Y} counts as "
                f"{true:g} for one, as the price of that day shows; "
                f"{other}") if not self._silent(event) else ""  # fmt: skip
        if _agree(true, 1.0):
            self._note(event.day, (
                f"NSE's list named a split or bonus of {self._symbol} for {event.day:%d %b %Y}, "
                "and no price shows it, so it does not count."))  # fmt: skip
            return
        self._take(event, true, (source,), note)

    def _silent(self, event: _Event) -> bool:
        """Has Yahoo no word about it: no name, and no prices on both sides?"""
        days = [b.day for b in self._yahoo]
        both = bool(days) and days[0] < event.day <= days[-1]
        return not both and event.of("yahoo") is None and event.change is None

    def _closer(self, day: date, ours: float, theirs: float) -> bool | None:
        """Is the price of that day nearer to what the exchange named? None: it does not tell."""
        if (fall := self._fall(day)) is None:
            return None
        far, near = abs(math.log(fall / theirs)), abs(math.log(fall / ours))
        if near * CLEAR < far:
            return True
        return False if far * CLEAR < near else None

    def _fall(self, day: date) -> float | None:
        """The last close before the day divided by the first opening from it on."""
        at = next((n for n, d in enumerate(self._days) if d >= day), None)
        if not at or self._days[at] - self._days[at - 1] > CLOSE_BY:
            return None
        return self.rows[at - 1].close / self.rows[at].open

    def _judge_other(self, event: _Event, kind: str) -> None:
        """The exchange names these without a number that can be used as it stands."""
        day, theirs, fall = event.day, event.theirs, self._fall(event.day)
        done, what = not _agree(theirs, 1.0, SAME), SAID[kind]
        # Where Yahoo corrected the day before, only the exchange's own two prices show the fall.
        falls = fall is not None and fall > 1 + SAME and (not done or self._both_ours(day))
        part = kind == "demerger" or (kind == "scheme" and (done or (fall or 1) >= PLAIN_FALL))
        if falls and part:
            # In a session of its own the exchange finds the price of what is left.
            self._take(event, fall, ("nse_files",), (
                f"{self._symbol} had {what} on {day:%d %b %Y}: the part that left counts as the "
                "last price before it less the first price after it"))  # fmt: skip
            return
        if done:
            self._take(event, theirs, BOTH)
            return
        if kind == "rights" and (by := self._from_terms(event)):
            self._take(event, by, ("nse_files",), (
                f"The rights issue of {self._symbol} on {day:%d %b %Y} counts by its "
                "terms"))  # fmt: skip
            return
        # After a long halt the price says nothing, and the shares were exchanged all the same.
        traded = bool(self._days) and self._days[-1] >= day
        if kind == "capital_reduction" and traded and (
            fall is None or abs(math.log(fall)) > SMALL
        ):  # fmt: skip
            self._doubts.append(Note(day, (
                f"{self._symbol} had {what} on {day:%d %b %Y}, and no source says how old and new "
                "shares compare")))  # fmt: skip
            return
        moved = f" The price changed by {100 / fall - 100:+.1f}% that morning." if fall else ""
        self._note(day, (
            f"{self._symbol} had {what} on {day:%d %b %Y}. What it was worth is not known, so "
            f"older prices are not corrected for it.{moved}"))  # fmt: skip

    def _note(self, day: date, text: str) -> None:
        self._notes.append(Note(day, text))

    def _both_ours(self, day: date) -> bool:
        at = next((n for n, d in enumerate(self._days) if d >= day), 0)
        return at > 0 and {self._days[at - 1], self._days[at]} <= self._exchange.keys()

    def _from_terms(self, event: _Event) -> float | None:
        """What the share is worth with the new cheap ones beside it."""
        terms = next((s.rights for s in event.said if s.rights), None)
        before = [b.close for b in self.rows if b.day < event.day]
        if terms is None or not before:
            return None
        all_ = terms.new + terms.held
        found = [before[-1] * all_ / (terms.held * before[-1] + terms.new * (terms.premium + face))
                 for face in FACES]  # fmt: skip
        close = max(found) / min(found) - 1 <= UNSURE
        return median(found) if close and min(found) > 1 + SAME else None

    def _take(self, event: _Event, factor: float, sources: tuple[str, ...], note: str = "") -> None:
        """On the day on which these prices show it."""
        kinds = {s.kind for s in event.said if s.source != "yahoo"}
        kind = "split" if kinds >= set(SHARES) else event.kind
        step = Step(event.day, factor, kind, sources, note)
        if event.change and event.change.sharp:
            step = step._replace(day=event.change.first)
        elif kind in SHARES:
            day = place(self.rows, event.day, factor)
            if day is None and "nse_files" in sources:
                # The exchange knows its ex-day. Only a price that denies the fall is a doubt.
                day = event.day if fell(self.rows, event.day, factor) is None else None
            if day is None:
                self._doubts.append(Note(event.day, (
                    f"A split or bonus of {self._symbol} is named for {event.day:%d %b %Y}, but "
                    "these prices do not show it"), step))  # fmt: skip
                return
            step = step._replace(day=day)
        self._steps.append(step)

    def _keep_unnamed(self, change: Change) -> None:
        by = f"{change.factor:.4g}"
        when = f"on {change.first:%d %b %Y}" if change.sharp else (
            f"some day between {change.last:%d %b %Y} and {change.first:%d %b %Y}")  # fmt: skip
        note = (f"{self._symbol}: Yahoo's older prices are lower by {by} than the exchange's, "
                f"since {when}")  # fmt: skip
        fall = self._fall(change.first) if change.sharp else None
        size = abs(math.log(change.factor))
        seen = size >= SMALL or (size >= SEEN and self._both_ours(change.first))
        if seen and fall and abs(math.log(fall)) * CLEAR < abs(math.log(fall / change.factor)):
            self._note(change.first, f"{note}, and the real price did not change so. The "
                                     "exchange's prices count.")  # fmt: skip
            return
        note += ". No source names a reason. Older prices are corrected by it."
        self._steps.append(Step(change.first, change.factor, "unnamed", BOTH, note))
        self._note(change.first, note)


def _agree(a: float, b: float, within: float = AGREE) -> bool:
    return abs(a / b - 1) <= within


def is_whole(factor: float) -> bool:
    return any(abs(factor * b / a - 1) < 0.005 for a, b in WHOLE)


def _times(bar: Bar, by: float, taken: float) -> Bar:
    if by == 1:
        return bar
    return Bar(day=bar.day, open=bar.open * by, high=bar.high * by, low=bar.low * by,
               close=bar.close * by, volume=bar.volume * taken / by)  # fmt: skip


def real_dividends(
    named: Mapping[date, float], yahoo: Mapping[date, float], decided: Decided
) -> dict[date, tuple[float, tuple[str, ...], str]]:
    """Each dividend once, in the money that was paid for a share of that day: the amount, who
    says so, and what is wrong. The exchange's amount counts where it gives one."""
    lifts = {day: decided.lifts(day) for day in yahoo}
    lifted = {day: value * lifts[day] for day, value in yahoo.items()}
    made: dict[date, tuple[float, tuple[str, ...], str]] = {}
    left = dict(lifted)
    for day, value in sorted(named.items()):
        near = [d for d in left if abs((d - day).days) <= NEAR_DAYS]
        theirs = sum(left.pop(d) for d in near)
        note = ""
        if near and not _agree(value, theirs):
            note = (f"The sources disagree about the dividend of {day:%d %b %Y}: nse_files says "
                    f"{value:g}, yahoo says {round(theirs, 4):g}")  # fmt: skip
        made[day] = value, ("nse_files", "yahoo") if note else ("nse_files",), note
    for day, value in left.items():
        made[day] = value, ("yahoo",) if _agree(lifts[day], 1.0, SAME) else BOTH, ""
    return dict(sorted(made.items()))
