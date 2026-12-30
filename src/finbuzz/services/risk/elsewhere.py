"""What a saved portfolio adds to the check before a trade: shares held outside the journal.

It can only make the check stricter. What the portfolio leaves open is an unknown of the sum, and
an unknown is never a pass.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from finbuzz.services.kit import CannotDo, Context, Fact

# As a module: this package and the one of the portfolios need each other.
from finbuzz.services.portfolio import book as saved
from finbuzz.services.risk import quotes
from finbuzz.services.risk.totals import HeldElsewhere, Unknown, contract

FRESH = 7
"""Days after which something bought since may well be missing in the saved holdings."""


@dataclass(frozen=True)
class Elsewhere:
    held: list[HeldElsewhere] = field(default_factory=list)
    unknown: tuple[Unknown, ...] = ()
    facts: list[Fact] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def of_portfolio(
    ctx: Context, name: str, market: str, ordered: Iterable[str], in_journal: set[str], today: date
) -> Elsewhere:  # fmt: skip
    """`ordered`: the shares you want to order. `in_journal`: those with an open trade there."""
    book = saved.load(ctx, name)
    if any(d.plan for d in book.drafts):
        raise CannotDo(f"{book.title} is a plan and not what you own", "a_plan")
    if book.market != market:
        raise CannotDo(f"{book.title} is of another market than this order", "other_market")
    wanted, held, unknown = set(ordered), [], list(_of_all(book, today))
    for p in book.positions:
        # An option or a future on the share belongs to it, so each of them is looked at.
        if p.why or p.quantity <= 0 or not (p.symbol in wanted or contract(p.symbol)):
            continue
        if p.symbol in book.unsure_count:
            unknown.append(Unknown(f"nobody knows whether {p.symbol} had a split or bonus after "
                                   f"{book.title} was counted, so the number of shares may be "
                                   "wrong", fix="portfolio"))  # fmt: skip
        cost = p.average_cost or p.price
        if not p.average_cost:
            unknown.append(Unknown(f"{p.symbol} in {book.title} has no average cost, so the loss "
                                   "at a stop is not known", fix="portfolio"))  # fmt: skip
        if not cost:
            continue
        held.append(HeldElsewhere(symbol=p.symbol, quantity=p.quantity, average_cost=cost))
    # The journal keeps the name of the day of the trade.
    journal = {quotes.name(ctx, s, market) or s for s in in_journal}
    both = sorted(journal & {h.symbol for h in held})
    notes = [
        f"{', '.join(both)}: in your journal and in {book.title}, and both count. If they are the "
        "same shares, the sum is too high."
    ] if both else []  # fmt: skip
    return Elsewhere(held, tuple(unknown), book.used, [*notes, *book.notes])


def _of_all(book: saved.Book, today: date) -> Iterable[Unknown]:
    if book.lost:
        yield Unknown(f"{len(book.lost)} holdings in {book.title} were not matched, and one of "
                      "them may be this share", fix="portfolio")  # fmt: skip
    if any(d.holes for d in book.drafts):
        yield Unknown(f"rows of the statement behind {book.title} were not used, so a holding may "
                      "be missing", fix="portfolio")  # fmt: skip
    oldest = min(book.counted.values(), default=today)
    if (today - oldest).days > FRESH:
        yield Unknown(f"{book.title} was counted on {oldest:%d %b %Y}, so what you bought since is "
                      "missing", fix="portfolio")  # fmt: skip
