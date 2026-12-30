"""Your saved risk limits, for services that look at what you hold.

A service says "inside your limits" only of the ones it really compared, by name, and names the
others with the place where they are checked.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Literal

from finbuzz.services.kit import Context, Fact
from finbuzz.services.risk import limits
from finbuzz.services.risk.common import MONEY
from finbuzz.services.words import show

if TYPE_CHECKING:
    from finbuzz.services.portfolio.book import Book

ELSEWHERE = {
    "Loss stop": {
        "daily_loss": "loss in a day", "weekly_loss": "loss in a week",
        "monthly_loss": "loss in a month", "losing_streak": "losses in a row",
        "pause_sessions": "pause after them",
    },
    "Check before a trade": {
        "risk_per_trade": "loss in one trade", "calm_hours": "calm hours after a loss",
        "event_days": "days before results",
    },
}  # fmt: skip
"""Limits that what you hold says nothing about, by the service that checks them. A new limit is
compared here or named here; a test looks after that."""
ACCOUNT = "your account"
MOST_NAMED = 5
BREAKS = "It breaks the limit for one share that you saved under Risk limits"
ONLY_HERE = (
    "Only the holdings of this answer were compared with it. The same share counts too where you "
    "hold it elsewhere."
)
EARLIER = (
    "Your limits under Risk limits count against your account of today, so they are not compared "
    "when you choose a day."
)
State = Literal["", "kept", "broken", "not verified"]
"""Empty: there is no such limit, or it was not compared."""


@dataclass(frozen=True)
class Saved:
    """The limit for one share that is saved under Risk limits. It is in percent of the account
    that was saved with it, as in the check before a trade, and not of what is held today."""

    percent: Decimal
    account: Decimal
    market: str

    @property
    def says(self) -> str:
        money = show(float(self.account), MONEY[self.market])
        return f"{self.percent:g}% for one share counts against the account of {money}"

    @property
    def notes(self) -> tuple[str, ...]:
        return f"Your saved {self.says} that you saved with it.", ONLY_HERE, not_compared()


def not_compared() -> str:
    told = "; ".join(f"{', '.join(g.values())}: see {where}" for where, g in ELSEWHERE.items())
    return f"Not compared here, because holdings alone do not show it: {told}."


def saved(ctx: Context, market: str) -> Saved | None:
    with ctx.space() as conn:
        held = limits.newest(conn, market)
    if held is None:
        return None
    ctx.own("your risk limits")
    return Saved(held.most_position, held.account, market)


@dataclass(frozen=True)
class Compared:
    """What this limit says of holdings, beside the limits that are saved with a portfolio."""

    state: State = ""
    says: str = ""
    above: tuple[str, ...] = ()
    """The shares above it."""

    @property
    def is_broken(self) -> bool:
        return self.state == "broken"

    @property
    def notes(self) -> tuple[str, ...]:
        if not self.state:
            return (self.says,) if self.says else ()
        return self.says, ONLY_HERE, not_compared()

    @property
    def facts(self) -> list[Fact]:
        how = "in percent of the account that you saved with the limit"
        return [Fact(label="Shares above the limit under Risk limits", value=len(self.above),
                     how=how)] if self.state else []  # fmt: skip


def of_books(ctx: Context, *books: Book) -> Compared:
    """One portfolio, or several as one: they all belong to the same account."""
    held = saved(ctx, books[0].market)
    if held is not None and books[0].on:
        return Compared(says=EARLIER)
    return compare(held, *books)


def compare(held: Saved | None, *books: Book) -> Compared:
    if held is None:
        return Compared()
    worth: dict[tuple[int, str], Decimal] = {}
    names: dict[tuple[int, str], str] = {}
    unknown = any(b.holes or b.moved for b in books)
    for number, book in enumerate(books):
        for p in book.positions:
            if p.quantity <= 0:
                continue
            unknown = unknown or p.value is None or bool(p.why)
            if p.value is not None:
                # A row that was not matched may be one more lot of any share.
                key = (number, p.key) if p.why else (-1, p.key)
                worth[key] = worth.get(key, Decimal(0)) + p.value
                names[key] = p.symbol or p.name
    part = {k: 100 * float(v) / float(held.account) for k, v in worth.items()}
    over = sorted((k for k in part if above(part[k], held.percent)), key=lambda k: -part[k])
    said = f"Under Risk limits you saved another limit: {held.says}."
    if over:
        named = ", ".join(f"{names[k]} ({part[k]:.1f}%)" for k in over[:MOST_NAMED])
        more = f" and {len(over) - MOST_NAMED} more" if len(over) > MOST_NAMED else ""
        return Compared("broken", f"{said} Above it: {named}{more}.", tuple(names[k] for k in over))
    if unknown:
        return Compared("not verified", f"{said} No holding with a known value is above it, but "
                        "not everything is known about what you hold.")  # fmt: skip
    return Compared("kept", f"{said} No holding is above it.")


def above(now: float, limit: Decimal) -> bool:
    # A computer's 20.000000000000004 is not above 20.
    return round(now, 9) > float(limit)


def names() -> list[str]:
    """Saved limits that holdings cannot be compared with."""
    return [name for group in ELSEWHERE.values() for name in group.values()]
