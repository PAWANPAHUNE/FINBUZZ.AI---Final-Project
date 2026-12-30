"""How a portfolio stands today, and what a change or a fall would do to it."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import risk
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.portfolio import groups, limits
from finbuzz.services.portfolio.asked import ACCOUNT, ON, WHICH
from finbuzz.services.portfolio.book import AS_TRADED, HUNDRED, ZERO, Book, load
from finbuzz.services.portfolio.content import Limits
from finbuzz.services.portfolio.saving import MANAGER
from finbuzz.services.portfolio.told import Sentence, tell
from finbuzz.services.risk.common import INDEX, MONEY, Percent
from finbuzz.services.risk.own import BREAKS, of_books
from finbuzz.services.theses.store import Symbol

MOST_LISTED = 300

IN_WORDS: tuple[Sentence, ...] = (
    ("This portfolio is worth {}.", ["Value today"]),
    ("What has a price in it is worth {}.", ["Value of what has a price"]),
    ("Its largest holding is {} of it.", ["Largest holding"]),
    ("Where it is known what was paid, the value less that money is {}.", ["Gain on paper"]),
)
ALL_IN_WORDS: tuple[Sentence, ...] = (
    ("All portfolios together are worth {}.", ["Value today"]),
    ("What has a price in them is worth {}.", ["Value of what has a price"]),
    ("The largest holding is {} of everything.", ["Largest holding"]),
    IN_WORDS[3],
)
THEN_IN_WORDS: tuple[Sentence, ...] = (
    ("What was held on that day was worth {}.", ["Value then"]),
    ("What had a price in it was worth {}.", ["Value of what has a price"]),
    ("The largest holding was {} of it.", ["Largest holding"]),
)


class Which(Given):
    portfolio: str = WHICH
    account: str = ACCOUNT


# A check of before this showed the usual mark for one share beside the person's own saved limit.
THEIR_OWN_LIMIT = datetime(2026, 12, 30, 5, 5, tzinfo=UTC)


class WhichDay(Which):
    on: date | None = ON


class HealthInput(WhichDay):
    limits: Limits = Field(
        [], description="Limits to test, in percent of everything. Left empty, the saved ones"
    )


@capability(
    id="portfolio.health", service=MANAGER, title="Health of a portfolio",
    does="Value, sectors, your limits and the risk of a saved portfolio, with what is not known",
    items=("X-CV-2", "skill:portfolio-manager"), private=True, example={"portfolio": "Main"},
    remade=THEIR_OWN_LIMIT,
)  # fmt: skip
def health(ctx: Context, given: HealthInput) -> Answer:
    book = load(ctx, given.portfolio, limits=given.limits, account=given.account, on=given.on)
    saved = [] if given.limits else limits.own(book)
    own = given.limits or [c.limit for c in saved]
    account = of_books(ctx, book)
    # A saved limit for one share is the person's own: the general mark does not stand beside it.
    usual = [x for x in limits.USUAL if not (account.state and x.what == "one_holding")]
    found = saved or limits.check(book, given.limits or usual)
    moved, more = moves(ctx, book)
    kept, broken, open_ = limits.counts(found)
    partial = book.unsure or ("not_verified" if open_ else "") or ("no_risk" if not moved else "")
    whose = "Your limits" if own else "Usual marks"
    shown = [*value_facts(book), *spread(book)]
    return Answer(
        headline=f"{_worth(book)}. {whose}: {kept} kept, {broken} broken, {open_} not verified."
        + (f" {BREAKS}." if account.is_broken else ""),
        facts=[
            *value_facts(book),
            Fact(label="Limits kept", value=kept), Fact(label="Limits broken", value=broken),
            Fact(label="Limits not verified", value=open_,
                 how="something unknown counts toward them"),
            *account.facts, *spread(book), *moved,
        ],
        tables=[
            *tell(book.as_of, shown, THEN_IN_WORDS if book.on else ALL_IN_WORDS if book.each
                  else IN_WORDS),
            *limits.tables(found, whose), holdings_table(book), sector_table(book),
            *limits.meanings(book, own), *look_table(book), *more,
        ],
        notes=[*account.notes, *([limits.EACH_NOTE] if book.each and saved else []),
               *notes(book, whose=not saved),
               *([] if own else [limits.usual_note(account.notes)]),
               *([] if moved else ["The risk could not be measured; the reason is in the table."])],
        status="partial" if partial else "ok", reason_code=partial, market=book.market,
        as_of=book.as_of,
        data={"limits": [_plain(c) for c in found], "total": book.total,
              "versions": book.versions, "own_limits": bool(own),
              "account_limit": {"state": account.state, "above": list(account.above)}},
    )  # fmt: skip


def _worth(book: Book) -> str:
    title, several = book.title, len(book.names) != 1
    if several:
        title = f"{title[0].upper()}{title[1:]}"
    said = ("were" if several else "was") if book.on else ("are" if several else "is")
    then = f" on {book.on:%d %b %Y}" if book.on else ""
    return f"{title} {said} worth {limits.money(book.total, MONEY[book.market])}{then}"


def _plain(c: limits.Checked) -> dict:
    return {"limit": c.limit.model_dump(mode="json"), "label": c.label, "status": c.status,
            "known": c.known, "worst": c.worst, "why": c.why}  # fmt: skip


# Pieces that other answers show as well


def value_facts(book: Book) -> list[Fact]:
    money = MONEY[book.market]
    paid = [p for p in book.positions if p.average_cost is not None and p.value is not None]
    gain = sum((p.value - p.quantity * p.average_cost for p in paid), ZERO)
    known = None if book.total is not None else round(book.known, 2)
    return [
        Fact(label="Value then" if book.on else "Value today", value=limits.two(book.total),
             unit=money, how="quantity x last price, plus cash"),
        *([Fact(label="Value of what has a price", value=known, unit=money)] if known else []),
        Fact(label="Cash", value=limits.two(book.cash), unit=money),
        Fact(label="Holdings", value=len(book.positions)),
        Fact(label="Not matched", value=len(book.lost)),
        Fact(label="Gain on paper", value=round(gain, 2) if paid else None, unit=money,
             how=f"value less money paid, for the {len(paid)} holdings with a known cost"),
        Fact(label="Oldest price", value=book.as_of or "none"),
        Fact(label="Prices", value=AS_TRADED),
        *book.used,
    ]  # fmt: skip


def spread(book: Book) -> list[Fact]:
    values = sorted((float(p.value) for p in book.positions if p.value), reverse=True)
    if not book.total or not values:
        return []
    held = sum(values)
    return [
        Fact(label="Largest holding", value=round(100 * values[0] / float(book.total), 2),
             unit="%"),
        Fact(label="Largest five", unit="%",
             value=round(100 * sum(values[:5]) / float(book.total), 2)),
        Fact(label="Evenly spread it would be", unit="holdings", how="1 / sum of squared shares",
             value=round(1 / risk.concentration([v / held for v in values]), 1)),
    ]  # fmt: skip


def holdings_table(book: Book) -> Table:
    money = MONEY[book.market]
    ordered = sorted(book.positions, key=lambda p: -(p.value or ZERO))
    return Table(
        title="Holdings",
        columns=["Symbol", "Name", "Kind", "Quantity", "Price", "Price of", "Value", "Share",
                 "Gain on paper", "Price from"],
        units=["", "", "", "", money, "", money, "%", money, ""],
        rows=[[p.symbol, p.name, p.kind, p.quantity, p.price, p.price_day, limits.two(p.value),
               limits.two(book.percent(p.value)),
               None if p.average_cost is None or p.value is None
               else round(p.value - p.quantity * p.average_cost, 2),
               "market data" if p.live else "you or the statement" if p.price else "nobody"]
              for p in ordered],
    )  # fmt: skip


def sector_table(book: Book) -> Table:
    rows = [["cash", 0, limits.two(book.cash), limits.two(book.percent(book.cash))]]
    for name, held in limits.by_sector(book).items():
        whole = all(p.value is not None for p in held)
        value = sum((p.value for p in held), ZERO) if whole else None
        rows.append([name, len(held), limits.two(value), limits.two(book.percent(value))])
    return Table(
        title="Sectors", columns=["Sector", "Holdings", "Value", "Share"],
        units=["", "", MONEY[book.market], "%"], rows=sorted(rows, key=lambda r: -(r[2] or 0)),
    )  # fmt: skip


def look_table(book: Book) -> list[Table]:
    """Rows that nobody could match, value or read. They count toward every "not verified"."""
    rows = [[p.name, p.quantity, p.why] for p in book.lost]
    rows += [[p.symbol, p.quantity, "it has no price"] for p in book.unvalued if not p.why]
    rows += [[u.text, None, f"{u.why} ({u.where})"] for u in book.unused]
    title, columns = "Rows that need a look", ["What", "Quantity", "Why"]
    return [Table(title=title, columns=columns, rows=rows)] if rows else []


def notes(book: Book, *, whose: bool = True) -> list[str]:
    """`whose`: say that the limits of each portfolio are not used for all together."""
    said = []
    if whose and any(one.limits or one.targets for one in book.each):
        said.append(limits.NOT_ALL_NOTE)
    if book.holes:
        said.append("Rows of your statement were not used, so holdings may be missing. No limit "
                    "is called kept while that is so.")  # fmt: skip
    if book.lost or book.unvalued:
        said.append("Some rows were not matched or have no price. No percent limit is called kept "
                    "while that is so.")  # fmt: skip
    if any(p.value and not p.live for p in book.positions):
        said.append("Some prices come from you or from the statement, not from the market.")
    if any(p.kind in groups.CLOSED and not p.why for p in book.positions):
        said.append("Nothing in our data says what the funds hold, so they count as a possible "
                    "part of every group.")  # fmt: skip
    return [*said, *book.notes]


def priced_holdings(book: Book) -> list[dict]:
    """For the risk service: only what trades and has a market price."""
    return [{"symbol": p.symbol, "quantity": p.quantity, "price": p.price,
             "sector": p.sector or p.said}
            for p in book.positions if p.live and p.quantity > 0]  # fmt: skip


def moves(ctx: Context, book: Book) -> tuple[list[Fact], list[Table]]:
    """Volatility, a bad day and pairs that move together, or why they cannot be had."""
    held = priced_holdings(book)
    try:
        if not held:
            raise DataGap("no_price", "no holding has a market price")
        found = ctx.call(
            "risk.moves", holdings=held[:MOST_LISTED], index=INDEX[book.market],
            market=book.market, on=book.on,
        )  # fmt: skip
    except (DataGap, CannotDo) as gap:
        return [], [Table(title="Not measured", columns=["What", "Why"],
                          rows=[["Volatility and bad days", gap.reason]])]  # fmt: skip
    return found.facts, found.tables


# What if


class Change(Given):
    symbol: Symbol = Field(description="Exchange symbol, such as INFY")
    quantity: int = Field(
        ge=-(10**9), le=10**9, description="Shares to add; below zero to take away"
    )


class Fall(Given):
    what: Literal["all", "group", "symbol"] = Field(
        description="all holdings, a group such as banks, or one share"
    )
    name: str = Field("", max_length=60, description="Name of the group or the symbol")
    percent: Percent = Field(description="How far it falls, in percent")


class WhatIfInput(Given):
    portfolio: str = WHICH
    changes: Annotated[list[Change], Field(max_length=100)] = Field(
        [], description="Shares to buy or to sell. For a sale the quantity is below zero"
    )
    falls: Annotated[list[Fall], Field(max_length=20)] = Field(
        [], description="A fall to try, such as a group called banks by 30 percent"
    )
    limits: Limits = Field([], description="Limits to test; empty for the saved ones")


@capability(
    id="portfolio.what_if", service=MANAGER, title="What if",
    does="What a purchase, a sale or a fall would do to your value and limits. Changes nothing",
    items=("X-CV-2",), private=True,
    example={"portfolio": "Main", "changes": [{"symbol": "INFY", "quantity": -5}],
             "falls": [{"what": "group", "name": "banks", "percent": 30}]},
)  # fmt: skip
def what_if(ctx: Context, given: WhatIfInput) -> Answer:
    if not given.changes and not given.falls:
        raise CannotDo("enter a change or a fall to try")
    book = load(ctx, given.portfolio, [c.symbol for c in given.changes], given.limits,
                typed=[f.name for f in given.falls if f.what == "symbol"])  # fmt: skip
    after = changed(book, given.changes)
    now = replace(book, positions=tuple(p for p in book.positions if p.quantity > 0))
    own = given.limits or list(book.limits)
    before_, after_ = limits.check(now, own or limits.USUAL), limits.check(after, own or
                                                                          limits.USUAL)  # fmt: skip
    account, was = of_books(ctx, after), of_books(ctx, now)
    newly = sorted({*account.above} - {*was.above}) if given.changes else []
    sure, possible, rows = _falls(after, given.falls)
    money, worse = MONEY[book.market], sum(
        a.status != "ok" and b.status == "ok" for b, a in zip(before_, after_, strict=True)
    )  # fmt: skip
    partial = after.unsure or ("not_verified" if any(c.status == "not verified" for c in after_)
                               else "")  # fmt: skip
    said = [f"{worse} of {len(after_)} limits would no longer be kept"] if given.changes else []
    said += [f"this fall would take {limits.money(sure, money)}"] if given.falls else []
    text = " and ".join(said)
    facts = [
        Fact(label="Value today", value=limits.two(now.total), unit=money),
        Fact(label="Cash after it", value=limits.two(after.cash), unit=money),
        Fact(label="Limits no longer kept", value=worse),
        *account.facts, *book.used,
    ]  # fmt: skip
    if given.falls:
        facts += [Fact(label="Loss in this fall", value=limits.two(sure), unit=money,
                       how="value after your changes x fall, for what surely belongs"),
                  Fact(label="Largest possible loss in it", value=limits.two(possible), unit=money,
                       how="if everything unknown fell as well")]  # fmt: skip
    return Answer(
        headline=f"{text[0].upper()}{text[1:]}." + (f" {BREAKS}." if newly else ""), facts=facts,
        tables=[
            *_both(before_, after_, "Your limits" if own else "Usual marks"),
            holdings_table(after), sector_table(after),
            *([Table(title="The fall", columns=["Holding", "Belongs", "Fall", "Loss"],
                     units=["", "", "%", money], rows=rows)] if rows else []),
            *look_table(after),
        ],
        notes=["Nothing was changed. Charges and taxes of the trades are not in it.",
               *account.notes,
               *([] if own or any(b.limits for b in book.each)
                 else [limits.usual_note(account.notes)]),
               *notes(after)],
        status="partial" if partial else "ok", reason_code=partial, market=book.market,
        as_of=book.as_of, data={"loss": sure, "largest_loss": possible,
                                "limits": [_plain(c) for c in after_]},
    )  # fmt: skip


def _both(before: list[limits.Checked], after: list[limits.Checked], title: str) -> list[Table]:
    rows: dict[bool, list[list]] = {False: [], True: []}
    for b, a in zip(before, after, strict=True):
        rows[limits.counts_holdings(a.limit)].append(
            [b.label, b.status, a.status, limits.two(b.known), limits.two(a.known),
             limits.two(a.worst), a.why]
        )  # fmt: skip
    made = [
        Table(title=title, units=["", "", "", "%", "%", "%", ""], rows=rows[False],
              columns=["Limit", "Now", "After", "Known part now", "Known part after",
                       "Largest possible part after", "Why"]),
        Table(title="Limits on the number of holdings", rows=rows[True],
              units=["", "", "", "holdings", "holdings", "holdings", ""],
              columns=["Limit", "Now", "After", "Known number now", "Known number after",
                       "Largest possible number after", "Why"]),
    ]  # fmt: skip
    return [t for t in made if t.rows]


def changed(book: Book, changes: list[Change]) -> Book:
    """The book after these trades at the last price."""
    held, cash, wanted = book.by_symbol(), book.cash, {}
    for change in changes:
        one = held[change.symbol]
        left = wanted.get(change.symbol, one.quantity) + change.quantity
        if left < 0:
            raise CannotDo(f"that takes away more than you hold of {change.symbol}")
        wanted[change.symbol] = left
        cash -= change.quantity * one.price
    if cash < 0:
        raise CannotDo("these purchases need more money than there is in cash and sales", "cash")
    return book.holding(wanted, cash)


def _falls(book: Book, falls: list[Fall]) -> tuple[Decimal, Decimal, list[list]]:
    """The surest and the largest loss. For one holding the deepest fall counts, not the sum."""
    sure = possible = ZERO
    rows = []
    for held in book.positions:
        hits = [(f.percent, _hit(f, held)) for f in falls]
        known = max((p for p, state in hits if state == "yes"), default=ZERO)
        worst = max((p for p, state in hits if state != "no"), default=ZERO)
        if not worst or held.value is None:
            continue
        sure += held.value * known / HUNDRED
        possible += held.value * worst / HUNDRED
        rows.append([held.symbol or held.name, "yes" if known == worst else "not known", worst,
                     limits.two(held.value * worst / HUNDRED)])  # fmt: skip
    return sure, possible, rows


def _hit(fall: Fall, held) -> str:
    if fall.what == "all":
        return "yes"
    if fall.what == "group":
        return groups.belongs(groups.find(fall.name), held)[0]
    if held.symbol == fall.name.upper() and not held.why:
        return "yes"
    return "maybe" if held.why or held.kind in limits.HOLDS_SHARES else "no"
