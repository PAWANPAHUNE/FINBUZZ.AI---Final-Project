"""Are these really all my shares? Holdings against trades and against the journal."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from finbuzz.data.contracts import DataGap
from finbuzz.finance.performance import Deal, ratio
from finbuzz.services.kit import Answer, Context, Fact, Table, capability, plain
from finbuzz.services.portfolio import renamed, shares_since
from finbuzz.services.portfolio.book import ZERO, Book, load
from finbuzz.services.portfolio.health import (
    WhichDay,
    holdings_table,
    look_table,
    notes,
    value_facts,
)
from finbuzz.services.portfolio.limits import two
from finbuzz.services.portfolio.returns import ReturnsInput, actions_of, deals_of
from finbuzz.services.portfolio.saving import MANAGER
from finbuzz.services.risk.common import MONEY
from finbuzz.services.saving import local_day


@dataclass(frozen=True)
class Compared:
    symbol: str
    here: Decimal | None
    there: Decimal | None
    unread: bool = False

    @property
    def state(self) -> str:
        """The same five states as upstream's reconcile_positions.py."""
        if self.unread:
            return "number of shares not known"
        if self.here is None:
            return "only in the other list"
        if self.there is None:
            return "only in the portfolio"
        if (self.here > 0) != (self.there > 0):
            return "bought here, sold there"
        return "same" if self.here == self.there else "other quantity"


def compare(
    here: Mapping[str, Decimal], there: Mapping[str, Decimal], unread: Collection[str] = ()
) -> list[Compared]:
    """`unread`: a split of these could not be read. Two old numbers may be equal and both wrong."""
    return [Compared(s, here.get(s), there.get(s), s in unread)
            for s in sorted(here.keys() | there.keys())]  # fmt: skip


def _table(title: str, other: str, found: list[Compared]) -> Table:
    return Table(title=title, columns=["Symbol", "In the portfolio", other, "State"],
                 rows=[[c.symbol, c.here, c.there, c.state] for c in found])  # fmt: skip


def _left(deals: list[Deal], splits: dict) -> tuple[Decimal, Decimal, Decimal]:
    """Shares left, and what one of them cost without and with charges, first in first out."""
    lots: list[list[Fraction]] = []
    turns = sorted(splits.items())
    for deal in sorted(deals, key=lambda d: (d.day, d.side == "sell")):
        while turns and turns[0][0] <= deal.day:
            lots = _split(lots, turns.pop(0)[1])
        if deal.side == "buy":
            quantity = Fraction(deal.quantity)
            lots.append([quantity, Fraction(deal.price), Fraction(deal.charges) / quantity])
            continue
        wanted = Fraction(deal.quantity)
        while wanted > 0 and lots:
            taken = min(wanted, lots[0][0])
            wanted, lots[0][0] = wanted - taken, lots[0][0] - taken
            if not lots[0][0]:
                lots.pop(0)
        if wanted:
            lots.append([-wanted, Fraction(deal.price), Fraction(0)])
    for _, times in turns:
        lots = _split(lots, times)
    count = sum((q for q, _, _ in lots), Fraction(0))
    if count <= 0:
        return _decimal(count), ZERO, ZERO
    bare = sum(q * p for q, p, _ in lots) / count
    full = bare + sum(q * c for q, _, c in lots) / count
    return _decimal(count), _decimal(bare), _decimal(full)


def _decimal(value: Fraction) -> Decimal:
    return Decimal(value.numerator) / Decimal(value.denominator)


def _part_left(left: Decimal, stated: Decimal, deals: list[Deal]) -> bool:
    """Only a part of a share is too much, and no trade has parts: a bonus or split left it."""
    whole = all(d.quantity == d.quantity.to_integral_value() for d in deals)
    return whole and 0 < left - stated < 1


def _split(lots: list[list[Fraction]], times: float) -> list[list[Fraction]]:
    by = ratio(times)
    return [[q * by, p / by, c / by] for q, p, c in lots]


@capability(
    id="portfolio.reconcile", service=MANAGER, title="Reconcile holdings",
    does="Compares saved holdings with your trades and your journal, and the stated cost with the "
    "cost that the trades give, charges included",
    items=("X-AF-4", "skill:portfolio-manager"), private=True, example={"portfolio": "Main"},
)  # fmt: skip
def reconcile(ctx: Context, given: ReturnsInput) -> Answer:
    book = load(ctx, given.portfolio, on=given.on)
    held = {s: p.quantity for s, p in book.by_symbol().items()}
    trades = [t for d in book.drafts for t in d.trades
              if t.symbol and not t.why and t.day <= (given.on or t.day)]  # fmt: skip
    tables, said, states = [], [], []
    if trades:
        deals, more, _ = deals_of(ctx, trades, book.market, given)
        said += more
        traded, costs, stopped = {}, [], []
        for symbol, mine in deals.items():
            try:
                splits, _, told = actions_of(ctx, symbol, mine, [], book.market, given.on)
                said += told.unsure
            except DataGap as gap:
                stopped.append(f"{symbol}: {gap.reason}")
                splits = {}
            left, bare, full = _left(mine, splits)
            if splits and _part_left(left, held.get(symbol, ZERO), mine):
                left = held.get(symbol, ZERO)
                said.append(f"{symbol}: a bonus or split left a part of a share, which is paid in "
                            "money and not given.")  # fmt: skip
            if left:
                traded[symbol] = left
            stated = book.by_symbol().get(symbol)
            costs.append([symbol, two(stated.average_cost) if stated and stated.average_cost
                          is not None else None, two(bare), two(full)])  # fmt: skip
        spans = {s: (d[0].day, given.on or local_day(book.market)) for s, d in deals.items()}
        unread = book.unknown_count | shares_since.unread(ctx, spans, book.market, given.on)
        said += [f"{s}: {shares_since.NOT_READ}." for s in sorted(unread)]
        costs = [[s, stated, None, None] if s in unread else [s, stated, *more]
                 for s, stated, *more in costs]  # fmt: skip
        found = compare(held, traded, unread)
        states += [c.state for c in found]
        said += stopped
        tables += [_table("Holdings against trades", "By the trades", found),
                   Table(title="Cost", rows=costs, units=["", *[MONEY[book.market]] * 3],
                         columns=["Symbol", "Stated for one", "By the trades",
                                  "With charges"])]  # fmt: skip
    else:
        said.append("No trades are saved, so the holdings cannot be compared with them.")
    # The journal may hold only some of the shares, so it decides nothing here.
    noted = compare(held, _journal(ctx, book.market), book.unknown_count)
    tables.append(_table("Holdings against the journal", "In the journal", noted))
    off = sum(s != "same" for s in states)
    fine = bool(states) and not off and not book.unsure
    partial = book.unsure or ("" if fine else "not_reconciled")
    return Answer(
        headline="Holdings and trades agree." if fine else
        f"{off} of {len(states)} shares do not agree with the trades." if off else
        f"All {len(states)} shares agree with the trades, but the statement leaves a doubt: see "
        "the notes." if states else
        "There are no trades to compare the holdings with.",
        facts=[Fact(label="Shares that agree", value=states.count("same")),
               Fact(label="Shares that do not agree", value=off),
               Fact(label="Rows that were not matched", value=len(book.lost)),
               Fact(label="The review may go on", value=fine,
                    how="only when every row was matched, every share agrees and nothing about the "
                    "statement is in doubt, such as its day"),
               *book.used],
        tables=[*tables, *look_table(book)],
        notes=["Whether the statement and the trades are complete, nobody can prove here. Shares "
               "that were bought but are not yet in the account look like a difference.", *said,
               *book.notes],
        status="partial" if partial else "ok", reason_code=partial, market=book.market,
        as_of=book.as_of, data={"can_go_on": fine, "differences": off},
    )  # fmt: skip


def _journal(ctx: Context, market: str) -> dict[str, Decimal]:
    found: dict[str, Decimal] = {}
    for row in renamed.ideas(ctx, "open", market):
        sign = -1 if row["short"] else 1
        found[row["symbol"]] = found.get(row["symbol"], ZERO) + sign * Decimal(row["quantity"])
    return found


@capability(
    id="portfolio.collect", service=MANAGER, title="Dated snapshot",
    does="Keeps quantities and prices of one day together with a fingerprint, for later reviews",
    items=("maintainer:weekly-core-collect",), private=True, example={"portfolio": "Main"},
)  # fmt: skip
def collect(ctx: Context, given: WhichDay) -> Answer:
    book = load(ctx, given.portfolio, account=given.account, on=given.on)
    shot = snapshot(book)
    partial = book.unsure
    return Answer(
        headline=f"{len(book.positions)} holdings of {book.title} are kept as of "
        f"{book.as_of or 'an unknown day'}.",
        facts=[*value_facts(book), Fact(label="Fingerprint", value=shot["hash"][:16])],
        tables=[holdings_table(book), *look_table(book)], notes=notes(book), market=book.market,
        status="partial" if partial else "ok", reason_code=partial, as_of=book.as_of, data=shot,
    )  # fmt: skip


def snapshot(book: Book) -> dict:
    rows = plain([
        {"symbol": p.symbol, "name": p.name, "quantity": p.quantity, "price": p.price,
         "price_day": p.price_day, "matched": not p.why}
        for p in book.positions
    ])  # fmt: skip
    body = {"positions": rows, "cash": str(book.cash), "market": book.market,
            "versions": dict(book.versions)}  # fmt: skip
    kept = {k: v for k, v in body.items() if k != "versions"}
    text = json.dumps(kept, sort_keys=True, ensure_ascii=False)
    return {**body, "hash": hashlib.sha256(text.encode()).hexdigest()}
