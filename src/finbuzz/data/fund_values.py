"""The daily value of a fund: from mfapi.in, which answers at once, checked with AMFI.

mfapi.in passes on what AMFI publishes. AMFI is the origin and often slow. So the history comes
from the first and the newest days are compared with the second; where they differ, AMFI counts.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from finbuzz.core.db import Database
from finbuzz.data import reading
from finbuzz.data.asking import Desk, Reply, Want, as_gap
from finbuzz.data.contracts import Bar, Bars, SourceRef
from finbuzz.data.price_book import OVERLAP, Got, Seen, together

COPY, ORIGIN = "mfapi", "amfi"
EVERY = timedelta(hours=6)
CHECKED_DAYS = timedelta(15)
CHECK_WAIT = 6.0
"""Seconds the check may hold up an answer. A slower one is there for the next question."""
SAME = 0.00015
"""Values have four decimals."""
FEW = 2
"""So many corrected days may be put right one by one. More, and the copy is not trusted."""


class Values(NamedTuple):
    rows: list[Bar]
    at: datetime
    reply: Reply


class FundValues:
    def __init__(
        self, db: Database, desk: Desk, ref: Callable[..., SourceRef],
        lacks: Callable[..., list[str]], wait: float = CHECK_WAIT,
    ) -> None:  # fmt: skip
        self._db, self._desk, self._ref, self._lacks = db, desk, ref, lacks
        self._short = Desk(db, desk.chosen, wait)

    def bars(self, scheme: str, start: date, last: date, known_on: date | None) -> Bars:
        seen = Seen(start, last, known_on, date.today())
        copy = self._from(COPY, scheme, seen, self._desk)
        if copy.rows:
            return self._checked(scheme, seen, copy)
        origin = self._from(ORIGIN, scheme, seen, self._desk)
        if not origin.rows:
            failed = {COPY: _said(copy.reply), ORIGIN: _said(origin.reply)}
            raise as_gap(f"there are no values of fund {scheme} for those days", failed)
        return self._made(scheme, seen, ORIGIN, origin, [])

    def _checked(self, scheme: str, seen: Seen, copy: Values) -> Bars:
        near = seen._replace(start=max(seen.start, copy.rows[-1].day - CHECKED_DAYS))
        origin = self._from(ORIGIN, scheme, near, self._short)
        theirs = {b.day: b for b in origin.rows}
        common = [b for b in copy.rows if b.day in theirs]
        wrong = [b for b in common if abs(b.close - theirs[b.day].close) > SAME]
        if not common:
            return self._made(
                scheme,
                seen,
                COPY,
                copy,
                ["The newest value could not be compared with AMFI, the origin of these values."],
            )
        # AMFI may be a day ahead of the copy.
        later = [b for b in origin.rows if b.day > copy.rows[-1].day]
        if not wrong:
            whole = copy._replace(rows=[*copy.rows, *later])
            return self._made(scheme, seen, COPY, whole, [], ORIGIN if later else "")
        said = "; ".join(f"{b.close:g} for {b.day:%d %b %Y} where AMFI has "
                         f"{theirs[b.day].close:g}" for b in wrong[-FEW:])  # fmt: skip
        if len(wrong) > FEW:
            whole = self._from(ORIGIN, scheme, seen, self._desk)
            if not whole.rows or whole.rows[0].day > copy.rows[0].day:
                raise as_gap(
                    f"the values of fund {scheme} differ in two sources: mfapi.in gives {said}",
                    {ORIGIN: _said(whole.reply)}, "differs",
                )  # fmt: skip
            return self._made(scheme, seen, ORIGIN, whole, [f"mfapi.in gives {said}, so all "
                                                            "values are AMFI's."])  # fmt: skip
        ours = [*(theirs.get(b.day, b) for b in copy.rows), *later]
        note = f"mfapi.in gives {said}. The value of AMFI is used."
        return self._made(scheme, seen, COPY, copy._replace(rows=ours), [note], ORIGIN)

    def _from(self, source: str, scheme: str, seen: Seen, desk: Desk) -> Values:
        """What is new is asked for, and all that is held is read."""
        with self._db.shared() as conn:
            asked = reading.covered(conn, source, "values", "FUND", [scheme])
            held = reading.last_days(conn, source, "FUND", [scheme])
        first = date(seen.start.year, 1, 1) if desk is self._desk else seen.start
        if scheme in held and scheme in asked and asked[scheme].first <= first:
            first = min(held[scheme][0], asked[scheme].up_to) - OVERLAP
        reply = desk.one(Want(source, "values", "FUND", scheme, first), datetime.now(UTC) - EVERY)
        with self._db.shared() as conn:
            rows = reading.prices(conn, source, "FUND", [scheme], seen.start, seen.end,
                                  seen.known_on).get(scheme, [])  # fmt: skip
        if not (reply.ok or scheme in asked):
            rows = []
        return Values(rows, reply.at if reply.ok or not rows else held[scheme][1], reply)

    def _made(
        self, scheme: str, seen: Seen, source: str, got: Values, notes: list[str], also: str = ""
    ) -> Bars:
        said = self._lacks(scheme, Got(got.rows, source, got.at), seen, "IN") + notes
        if not got.reply.ok:
            said.append(f"{'AMFI' if source == ORIGIN else 'mfapi.in'} does not answer now "
                        f"({got.reply.reason}).")  # fmt: skip
        refs = [self._ref(s, f"nav:{scheme}", got.at, got.reply.digest)
                for s in (source, also) if s]  # fmt: skip
        return Bars(
            symbol=scheme, market="IN", currency="INR", adjusted=False, rows=tuple(got.rows),
            source=together(refs), notes=tuple(said),
        )  # fmt: skip


def _said(reply: Reply) -> Reply | str:
    return "no value for those days" if reply.ok else reply
