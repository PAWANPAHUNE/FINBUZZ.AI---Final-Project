"""What your own trades say about your habits. It counts, and never tells you what to trade."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from finbuzz.finance.trades import Fill, Trade, match
from finbuzz.services.kit import Answer, Context, Fact, Given, Table, capability
from finbuzz.services.portfolio.asked import ONE
from finbuzz.services.risk import trades_from
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market, Percent, Positive, fits
from finbuzz.services.words import show

FEW = 30
TOLERANCE = Decimal(1)
"""Money: brokers round each line, so totals differ by a little."""
HELD = ((0, "same day"), (5, "up to 5 days"), (30, "up to 30 days"), (10**6, "longer"))


class BookInput(Given):
    file: UUID | None = Field(
        None,
        description="Your broker's file with your trades",
        json_schema_extra={"widget": "file"},
    )
    portfolio: str = Field(
        "", max_length=60, description="Or the trades that you saved with a portfolio",
        json_schema_extra=ONE,
    )  # fmt: skip
    trades: str = Field(
        "", max_length=1_900_000,
        description="Or the text of that file (CSV), with symbol, date, buy or sell, quantity and "
        "price in the first row",
        json_schema_extra={"widget": "long"},
    )  # fmt: skip
    kind: Literal["shares", "futures"] = Field(
        "shares", description="Shares sold before they were bought must be bought back that day"
    )
    charges: Decimal | None = Field(
        None, ge=0, description="All charges of this time, if the file does not hold them"
    )
    stated_result: Decimal | None = Field(
        None, description="Result before charges in your broker's report, to compare with"
    )
    account: Positive | None = Field(
        None, description="Value of your trading account",
        json_schema_extra={"yours": "limits.account"},
    )  # fmt: skip
    most_loss: Percent = Field(
        Decimal(1), gt=0, description="Your limit for the loss of one trade, in percent"
    )
    most_trades: int = Field(5, ge=1, le=500, description="Your limit of purchases in one day")
    market: Market = MARKET

    @model_validator(mode="after")
    def _from_one_place(self) -> Self:
        if sum([self.file is not None, bool(self.portfolio), bool(self.trades)]) != 1:
            raise ValueError(
                "choose a file, choose a portfolio or paste the text: one of the three"
            )
        return self


# Nine made-up trades: enough to show what a habit looks like, too few to prove one.
EXAMPLE = """symbol,trade_date,trade_type,quantity,price
INFY,2026-01-05,buy,10,1500
INFY,2026-01-09,sell,10,1550
TCS,2026-01-12,buy,5,3200
TCS,2026-01-14,sell,5,3110
SBIN,2026-01-14,buy,40,780
SBIN,2026-01-15,sell,40,762
HDFCBANK,2026-01-19,buy,20,950
HDFCBANK,2026-02-06,sell,20,1004
ITC,2026-02-09,buy,60,410
ITC,2026-02-12,buy,60,398
ITC,2026-02-20,sell,120,391
RELIANCE,2026-02-23,buy,12,1290
RELIANCE,2026-03-13,sell,12,1352
AXISBANK,2026-03-16,buy,15,1180
AXISBANK,2026-03-18,sell,15,1201
MARUTI,2026-03-23,buy,2,12400
MARUTI,2026-04-10,sell,2,12910"""


@capability(
    id="risk.trade_coach", service=SERVICE, title="Trading habits check",
    does="Reads your trades from a file, a saved portfolio or pasted text, and shows costs, broken "
    "limits and habits that lost money",
    items=("X-CV-4",), private=True,
    example={"trades": EXAMPLE, "charges": "620", "account": "200000"},
)  # fmt: skip
def trade_coach(ctx: Context, given: BookInput) -> Answer:
    book = trades_from.collect(ctx, given)
    # The entered sum is for every trade, so it is shared out before any of them is left out.
    entered, lost = given.charges, False
    if entered is not None:
        entered -= sum((c for c in book.outside if c is not None), Decimal(0))
        lost = None in book.outside and not all(f.stated for f in book.fills)
    every = book.fills
    if entered is not None and not lost:
        every = _shared_out(every, entered)
    shares = {f.row: (f.charges, f.stated) for f in every}
    book = trades_from.without_unread(ctx, book)
    if entered is not None:
        kept = {f.row for f in book.fills}
        entered -= sum((c for row, (c, _) in shares.items() if row not in kept), Decimal(0))
    own, split, unsure = trades_from.corrected(ctx, book)
    fills = [replace(f, charges=shares[f.row][0], stated=shares[f.row][1]) for f in own]
    done, left = match(fills, overnight_short=given.kind == "futures")
    # Sold without a purchase in the file: bought before it starts, so there is no result.
    odd = [] if given.kind == "futures" else sorted(
        {p.fill.symbol for p in left if p.fill.side == "sell"}
    )  # fmt: skip
    if not done:
        raise fits(ValueError("no share was both bought and sold in these trades"))
    gross = sum((t.gross for t in done), Decimal(0))
    costs = sum((t.charges for t in done), Decimal(0))
    unknown = lost or given.charges is None and costs == 0 and not all(f.stated for f in fills)
    differs = given.stated_result is not None and abs(given.stated_result - gross) > TOLERANCE
    shared = sum((f.charges for f in fills), Decimal(0))
    notes = [
        *_notes(given, entered, lost, done, odd, costs, gross, differs, own, shared),
        *split,
        *book.notes,
    ]
    if unsure:
        notes.append(f"Whether these had a split or bonus in this time is not known, and one would "
                     f"give a wrong result: {', '.join(unsure)}.")  # fmt: skip
    # A sum that was entered gives their charges to the trades that state none, if it reaches them.
    covered = given.charges is not None and all(f.stated for f in fills)
    bare = 0 if covered or unknown else book.bare
    if bare:
        notes.append(f"The charges of {bare} of {len(fills)} purchases and sales are not known and "
                     "count as zero, so the result after charges is too good.")  # fmt: skip
    partial = (
        "does_not_add_up" if differs else "rows_not_used" if book.unused
        else "unmatched_sales" if odd else book.doubt or ("charges_missing" if bare else "")
    )  # fmt: skip
    money = MONEY[book.market]
    wins, losses = [t.net for t in done if t.net > 0], [t.net for t in done if t.net < 0]
    groups = {
        "Time held": _groups(done, _held), "First trade of the day or later": _by_place(done),
        "Soon after a loss": _groups(done, _after_loss(done)),
        "Made larger while falling": _groups(done, _averaged(fills)),
        "Direction": _groups(done, lambda t: "sold first" if t.short else "bought first"),
    }  # fmt: skip
    broken = _broken(given, fills, done)
    return Answer(
        headline=f"{len(wins)} of {len(done)} matched trades made money; the result is "
        + (f"{show(float(gross), money)} before charges, which are not known." if unknown
           else f"{show(float(gross - costs), money)} after charges."),
        facts=[f for f in [
            Fact(label="Result before charges", value=float(gross), unit=money),
            Fact(label="Charges", value="not known") if unknown else
            Fact(label="Charges", value=float(costs), unit=money),
            Fact(label="Trades whose charges are not known and count as zero", value=bare or None),
            Fact(label="Result after charges", value=None if unknown else float(gross - costs),
                 unit=money),
            Fact(label="Win rate", value=round(100 * len(wins) / len(done), 1), unit="%"),
            Fact(label="Average win", value=_mean(wins), unit=money),
            Fact(label="Average loss", value=_mean(losses), unit=money),
            Fact(label="Days a win was held", value=_mean([_days(t) for t in done if t.net > 0])),
            Fact(label="Days a loss was held", value=_mean([_days(t) for t in done if t.net < 0])),
            Fact(label="Limits broken", value=len(broken)),
            Fact(label="Differs from your broker's report", value=differs,
                 how="more than one rupee or dollar") if given.stated_result is not None else
            Fact(label="Compared with your broker's report", value=False),
            *book.facts,
        ] if f.value is not None],
        tables=[
            Table(title="Limits broken", columns=["Day", "Symbol", "What", "Value"], rows=broken),
            *(Table(title=name, columns=["Group", "Trades", "Win rate", "Result", "Average"],
                    units=["", "", "%", money, money], rows=rows) for name, rows in groups.items()),
            *([Table(title="Rows not used", columns=["Row", "Why", "Where"], rows=book.unused)]
              if book.unused else []),
        ],
        notes=notes, as_of=fills[-1].day, market=book.market,
        status="partial" if partial else "ok", reason_code=partial,
        data={"gross": gross, "charges": None if unknown else costs,
              "net": None if unknown else gross - costs, "trades": len(done),
              "wins": len(wins), "unmatched": odd, "broken": broken, "groups": groups,
              "differs": differs, "open": [[p.fill.symbol, p.left] for p in left]},
    )  # fmt: skip


def _shared_out(fills: list[Fill], charges: Decimal) -> list[Fill]:
    """One sum for all trades. What a trade states for itself stays its own; what is left of the sum
    is given to those that state none, each by its size: most charges are a part of the value."""
    bare = [f for f in fills if not f.stated]
    rest = charges - sum((f.charges for f in fills), Decimal(0))
    if not bare or rest < 0:
        return fills
    whole = sum((f.quantity * f.price for f in bare), Decimal(0))
    return [f if f.stated else replace(f, charges=rest * f.quantity * f.price / whole, stated=True)
            for f in fills]  # fmt: skip


def _notes(given, sum_left, lost, done, odd, costs, gross, differs, own, shared) -> list[str]:
    notes = ["First bought is taken as first sold."]
    if len(done) < FEW:
        notes.append(f"Only {len(done)} trades: a pattern here may be chance.")
    if odd:
        notes.append(f"Left out, because there is no purchase of them: {', '.join(odd)}.")
    if differs:
        notes.append(
            f"Your broker says {given.stated_result}, this file gives {gross}. Find out why "
            "before you trust the rest."
        )
    if given.charges is None:
        if costs == 0 and not all(f.stated for f in own):
            notes.append("These trades have no charges. Enter their sum to see what was left.")
        return notes
    money = MONEY[given.market]
    if lost:
        notes.append("Some trades or rows are not in this, and what they cost is not stated. So "
                     "your sum cannot be shared out, and the result after charges is not "
                     "known.")  # fmt: skip
        return notes
    if outside := given.charges - sum_left:
        notes.append(f"{show(float(outside), money)} of the sum that you entered belongs to trades "
                     "that are not in this.")  # fmt: skip
    stated = show(float(sum((f.charges for f in own), Decimal(0))), money)
    entered = show(float(sum_left), money)
    if all(f.stated for f in own):
        if sum_left != sum((f.charges for f in own), Decimal(0)):
            notes.append(f"Your trades state their own charges, {stated} in all, so the {entered} "
                         "that you entered is not used.")  # fmt: skip
    elif sum_left < sum((f.charges for f in own), Decimal(0)):
        notes.append(f"The charges that your trades state, {stated}, are already more than the "
                     f"{entered} that you entered, so nothing is left for the trades that state "
                     "none.")  # fmt: skip
    elif any(f.stated for f in own):
        notes.append(f"Your trades state {stated} of the charges. The rest of your sum was shared "
                     "out over those that state none, by their size, so what such a trade cost is "
                     "an estimate.")  # fmt: skip
    else:
        notes.append("Only the sum of your charges is known. It was shared out over the purchases "
                     "and sales by their size, so what one trade cost is an estimate.")  # fmt: skip
    if rest := round(shared - costs, 2):
        notes.append(f"{show(float(rest), money)} of the charges belongs to shares that are still "
                     "held or have no purchase here, and is not in the result.")  # fmt: skip
    return notes


def _mean(values: Sequence) -> float | None:
    return round(float(sum(values)) / len(values), 2) if values else None


def _days(trade: Trade) -> int:
    return (trade.closed.day - trade.opened.day).days


def _held(trade: Trade) -> str:
    return next(name for most, name in HELD if _days(trade) <= most)


def _groups(done: list[Trade], name_of: Callable[[Trade], str]) -> list[list]:
    found: dict[str, list[Decimal]] = {}
    for trade in done:
        found.setdefault(name_of(trade), []).append(trade.net)
    return [
        [name, len(nets), round(100 * sum(n > 0 for n in nets) / len(nets), 1),
         float(round(sum(nets), 2)), _mean(nets)]
        for name, nets in sorted(found.items())
    ]  # fmt: skip


def _by_place(done: list[Trade]) -> list[list]:
    """Whether it was the first purchase of its day or a later one."""
    first = {}
    for trade in done:
        first.setdefault(trade.opened.day, trade.opened.row)
        first[trade.opened.day] = min(first[trade.opened.day], trade.opened.row)
    return _groups(done, lambda t: "first" if t.opened.row == first[t.opened.day] else "later")


def _after_loss(done: list[Trade]) -> Callable[[Trade], str]:
    """Opened on the day of an earlier loss, or on the next calendar day."""
    lost = [t.closed for t in done if t.net < 0]

    def name(trade: Trade) -> str:
        soon = any(
            0 <= (trade.opened.day - c.day).days <= 1 and _before(c, trade.opened) for c in lost
        )
        return "within a day of a loss" if soon else "not after a loss"

    return name


def _before(a: Fill, b: Fill) -> bool:
    if a.at and b.at:
        return a.at.replace(tzinfo=None) < b.at.replace(tzinfo=None)
    return (a.day, a.row) < (b.day, b.row)


def _averaged(fills: list[Fill]) -> Callable[[Trade], str]:
    """Bought while the same share was held at a higher price."""
    lower, held = set(), {}
    for fill in fills:
        if fill.side == "buy":
            paid, quantity = held.get(fill.symbol, (Decimal(0), Decimal(0)))
            if quantity > 0 and fill.price < paid / quantity:
                lower.add(fill.row)
            held[fill.symbol] = (paid + fill.price * fill.quantity, quantity + fill.quantity)
        elif fill.symbol in held:
            paid, quantity = held[fill.symbol]
            rest = max(quantity - fill.quantity, Decimal(0))
            held[fill.symbol] = (paid * rest / quantity if quantity else Decimal(0), rest)
    return lambda t: "bought below your average" if t.opened.row in lower else "other purchases"


def _broken(given: BookInput, fills: list[Fill], done: list[Trade]) -> list[list]:
    count = Counter(f.day for f in fills if f.side == "buy")
    rows = [
        [day, "", "purchases in one day", n]
        for day, n in sorted(count.items()) if n > given.most_trades
    ]  # fmt: skip
    if given.account is not None:
        most = given.account * given.most_loss / 100
        # One sale may close several purchases; it is one decision and one loss.
        sales: dict[int, list[Trade]] = {}
        for trade in done:
            sales.setdefault(trade.closed.row, []).append(trade)
        rows += [
            [ts[0].closed.day, ts[0].symbol, "loss above your limit",
             float(round(sum(t.net for t in ts), 2))]
            for ts in sales.values() if -sum(t.net for t in ts) > most
        ]  # fmt: skip
    return rows
