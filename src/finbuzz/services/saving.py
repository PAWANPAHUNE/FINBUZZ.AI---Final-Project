"""Saving the user's own records from a capability, once, on the right market day."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg

from finbuzz.core.contracts import SourceRef
from finbuzz.harness import approvals
from finbuzz.models.contracts import Paused
from finbuzz.services import rights
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.run import reason_for

ZONES = {"IN": ZoneInfo("Asia/Kolkata"), "US": ZoneInfo("America/New_York")}


OPENS = {"IN": time(9, 15), "US": time(9, 30)}


_EVENING: ContextVar[datetime | None] = ContextVar("evening", default=None)


def clock(market: str) -> datetime:
    """The real time."""
    return datetime.now(ZONES[market])


def now(market: str) -> datetime:
    """The time for every service: the real one, or in a replay the evening it stands at."""
    at = _EVENING.get()
    return at.astimezone(ZONES[market]) if at else clock(market)


@contextmanager
def at_evening(at: datetime) -> Iterator[None]:
    """Everything inside happens at that moment of the past: for a replay, and for a check that
    asks an old question again."""
    before = _EVENING.set(at)
    try:
        yield
    finally:
        _EVENING.reset(before)


def local_day(market: str, at: datetime | None = None) -> date:
    """The day on the market's own calendar: 1 am in India is still yesterday in New York."""
    return at.astimezone(ZONES[market]).date() if at else now(market).date()


def last_opened(sessions: Sequence[date], market: str) -> date | None:
    """The last trading day whose market has opened: from it on, an older close is not the price
    now. Before the opening, the close of the day before still is."""
    at = now(market)
    begun = [d for d in sessions if datetime.combine(d, OPENS[market], ZONES[market]) <= at]
    return max(begun, default=None)


TYPED = ()
"""For `made_from`: only what the person entered is written down, whatever was read to check it."""


def save(
    ctx: Context, name: str, do: Callable[[psycopg.Connection, str], dict],
    made_from: Iterable[SourceRef] | None = None,
) -> dict:  # fmt: skip
    """Runs `do(conn, key)` in one transaction. A run that starts again reads the saved answer.
    `made_from`: see `Context.space`.

    The change may be saved and the step not, when the computer stops in between. So `do` writes
    `key` with its row, and does nothing when that key is already there.
    """
    key = f"{ctx.run.id}:{ctx.prefix}{ctx._calls}:{name}"

    def once() -> dict:
        with ctx.space(made_from) as conn:
            return readable(do(conn, key))

    return ctx.step(name, once)


def ask_first(
    ctx: Context, name: str, look: Callable[[Context], tuple[dict[str, str], str]], *,
    ask: str = "Save it all the same?", waits: str = "Not saved yet",
    undone: str = "nothing was saved",
) -> str:  # fmt: skip
    """Asks the person when something looks like a slip, and goes on only after a yes. `waits` is
    what holds until the answer, and `undone` what holds after a no.

    `look` gets a context of its own and gives its doubts, a fixed sentence to the same sentence
    with figures, and why something could not be compared. That reason comes back. What it read
    stays out of the sources of the result, unless a doubt speaks of it.
    """

    def once() -> dict:
        other = Context(ctx.run, ctx.data._data, ctx.prefix)
        doubts, gap = look(other)
        said = [
            full if reason_for(other, ctx.user_class, full) == full else fixed
            for fixed, full in doubts.items()
        ]
        # Without their figures nothing of these sources is shown.
        if set(said) & set(doubts.values()):
            for source in other.sources.values():
                ctx.source(source)
        return {"said": said, "gap": gap}

    found = ctx.step(f"look:{name}", once)
    if found["said"]:
        _wait_for_yes(ctx, name, f"{'. '.join(found['said'])}. {ask}", waits, undone)
    return found["gap"]


def _wait_for_yes(ctx: Context, name: str, says: str, waits: str, undone: str) -> None:
    action = f"save {name} in {ctx.run.id}:{ctx.prefix}"

    def request() -> dict:
        with ctx.space() as conn:
            # After a stop right here the question is already asked. Not twice.
            old = conn.execute(
                "SELECT id FROM approvals WHERE run_id = %s AND action = %s", (ctx.run.id, action)
            ).fetchone()
            made = old["id"] if old else approvals.request(
                conn, ctx.tenant_id, action, says, {}, ctx.run.id
            )  # fmt: skip
        return {"id": str(made)}

    saved = ctx.run.note(f"{ctx.prefix}sure:{name}", "check", "asked you", {}, request)
    asked = UUID(saved["response"]["id"])
    with ctx.space() as conn:
        now = approvals.state(conn, asked)
        if now == "approved":
            approvals.use(conn, asked, action, {})
    if now == "waiting":
        raise Paused("approval", f"{waits}. Finbuzz waits for your yes or no", None)
    if now not in ("approved", "used"):
        why = "you said no" if now == "refused" else "the question got too old"
        raise CannotDo(f"{undone}: {why}", "not_approved")


def readable(row: dict) -> dict:
    """A database row as plain values, without the space it belongs to and without its sources,
    which the run knows already."""
    return {k: _plain(v) for k, v in row.items()
            if k != "tenant_id" and not k.startswith(rights.COLUMN)}  # fmt: skip


def _plain(value: object) -> object:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (date, UUID)):
        return str(value) if isinstance(value, UUID) else value.isoformat()
    if isinstance(value, dict):
        return readable(value)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value
