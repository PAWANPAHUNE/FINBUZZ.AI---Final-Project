"""What a portfolio has earned, from its dated trades, and where that came from."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import accumulate, combinations

from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.finance import performance, returns
from finbuzz.finance.performance import Deal, Followed, NotExplained
from finbuzz.services.kit import (
    Answer,
    CannotDo,
    Chart,
    Context,
    Fact,
    Given,
    Table,
    capability,
)
from finbuzz.services.outgoing import MAIN
from finbuzz.services.portfolio import groups, shares_since
from finbuzz.services.portfolio.asked import ON, WHICH
from finbuzz.services.portfolio.book import ZERO, Book, load
from finbuzz.services.portfolio.content import Income, Trade
from finbuzz.services.portfolio.limits import money as shown
from finbuzz.services.portfolio.limits import two
from finbuzz.services.portfolio.saving import MANAGER
from finbuzz.services.portfolio.told import Sentence, tell
from finbuzz.services.priced import corrected_only, priced_only
from finbuzz.services.risk.common import MONEY
from finbuzz.services.risk.cost import BROKER, RATES
from finbuzz.services.risk.rates import Broker, Tariff, TypedRates, tariff
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol

PAID_WITHIN = timedelta(75)
"""A company pays a dividend some weeks after the ex-day."""
MOST_AT_ONCE = 6
"""Dividends that one payment is compared with."""
BEFORE = timedelta(7)
SECTOR_INDEX = {
    "banks": "NIFTYBANK", "software": "NIFTYIT", "pharma": "NIFTYPHARMA", "autos": "NIFTYAUTO",
    "metals": "NIFTYMETAL", "fmcg": "NIFTYFMCG", "property": "NIFTYREALTY",
    "energy": "NIFTYENERGY", "health": "NIFTYHEALTHCARE", "finance": "NIFTYFINSERVICE",
}  # fmt: skip


@dataclass(frozen=True)
class Known:
    """Everything the trades explain, and what they do not."""

    book: Book
    by_symbol: dict[str, Followed]
    deals: dict[str, list[Deal]]
    splits: dict[str, dict[date, float]]
    gone: list[list]
    """Symbol and why it is not in the return."""
    notes: list[str]
    income: list[Income]
    """Dividends, interest and fees up to the day that was asked for."""
    whole: dict[date, performance.Day] = field(default_factory=dict)
    cut: frozenset[str] = frozenset()
    """Shares of which a bonus left a part that nobody got."""
    unsure: str = ""
    """Why the money may not be all of it, as a code."""

    @property
    def partial(self) -> str:
        return "not_all_trades" if self.gone else self.book.unsure or self.unsure

    @property
    def own(self) -> list[Income]:
        """Interest and fees that belong to no share."""
        return [i for i in self.income if not i.symbol]

    @property
    def interest(self) -> Decimal:
        return sum((i.amount for i in self.own if i.amount > 0), ZERO)

    @property
    def fees(self) -> Decimal:
        return -sum((i.amount for i in self.own if i.amount < 0), ZERO)

    def sum(self, name: str) -> Decimal:
        return sum((getattr(f, name) for f in self.by_symbol.values()), ZERO)


class ReturnsInput(Given):
    portfolio: str = WHICH
    on: date | None = ON
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES


def known(ctx: Context, given: ReturnsInput) -> Known:
    book = load(ctx, given.portfolio, on=given.on)
    today = given.on or local_day(book.market)
    trades = [t for d in book.drafts for t in d.trades if t.day <= today]
    income = [i for d in book.drafts for i in d.income if i.day <= today]
    if not trades:
        raise CannotDo("a return needs your dated trades, and none are saved. Save the holdings "
                       "again with a file of your trades", "no_trades")  # fmt: skip
    good = [t for t in trades if t.symbol and not t.why]
    gone = [[t.name or t.symbol, f"a trade that was not matched: {t.why}"]
            for t in trades if t.why or not t.symbol]  # fmt: skip
    deals, notes, unsure = deals_of(ctx, good, book.market, given)
    bars, gaps = _prices(ctx, deals, today, book.market)
    held = {s: p.quantity for s, p in book.by_symbol().items()}
    unread = book.unknown_count | shares_since.unread(
        ctx, {s: (d[0].day, today) for s, d in deals.items()}, book.market, given.on
    )
    made, splits, counted, cut = {}, {}, Counter(), set()
    for symbol, mine in deals.items():
        if symbol in gaps:
            gone.append([symbol, gaps[symbol].reason])
            continue
        if symbol in unread:
            gone.append([symbol, shares_since.NOT_READ])
            continue
        try:
            splits[symbol], paid, told = actions_of(
                ctx, symbol, mine, income, book.market, given.on
            )
            closes = {r.day: r.close for r in bars[symbol].rows if r.day >= mine[0].day}
            found = performance.follow(mine, closes, splits[symbol], paid)
            if found.left != held.get(symbol, ZERO):
                # A part of a share is not given. That is tried only where the rest is explained.
                again = _whole(mine, closes, splits[symbol], paid)
                found = again if again and again.left == held.get(symbol, ZERO) else found
        except (NotExplained, DataGap) as problem:
            gone.append([symbol, str(problem)])
            continue
        if found.left != held.get(symbol, ZERO):
            gone.append([symbol, f"the trades give {found.left.normalize():f} shares, but "
                         f"{held.get(symbol, ZERO).normalize():f} are held"])  # fmt: skip
            continue
        made[symbol] = _with_income(found, symbol, income)
        counted["worked out" if paid else "none"] += 1
        notes += [f"{symbol}: {n}" for n in bars[symbol].notes]
        notes += told.matched
        if told.unsure:
            notes, unsure = [*notes, *told.unsure], unsure or "actions_unsure"
        if found.cut:
            cut.add(symbol)
            notes.append(
                f"{symbol}: a bonus or split left {found.cut:.2f} of a share. A part of a "
                "share is paid in money, which counts only if you entered it."
            )
    gone += [[p.symbol or p.name, "there are no trades of it" if not p.why else p.why]
             for p in book.positions if p.symbol not in deals]  # fmt: skip
    gone += _homeless(income, made, deals)
    if not made:
        raise CannotDo("the trades explain none of the holdings: " + "; ".join(
            f"{a}: {b}" for a, b in gone[:3]), "not_all_trades")  # fmt: skip
    if counted["worked out"]:
        notes.append("Dividends without an entry of yours are worked out from the shares held on "
                     "the ex-day. Whether they reached you is not checked.")  # fmt: skip
    fees = [i for i in income if not i.symbol]
    if fees:
        notes.append(f"{len(fees)} payments that belong to no share are in the return, but not "
                     "in the table of shares.")  # fmt: skip
    whole = _with_money(performance.together(list(made.values())), [
        (i.day, i.amount) for i in fees])  # fmt: skip
    return Known(book, made, deals, splits, gone, notes, income, whole, frozenset(cut), unsure)


def _whole(
    deals: list[Deal], closes: dict[date, float], splits: dict[date, float],
    paid: dict[date, float],
) -> Followed | None:  # fmt: skip
    try:
        found = performance.follow(deals, closes, splits, paid, whole=True)
    except NotExplained:
        return None
    return found if found.cut else None


def _homeless(income: list[Income], made: dict, deals: dict) -> list[list]:
    """Money entered for a share that is not in the return, by a slip of the pen or not."""
    sums: dict[str, Decimal] = {}
    for one in income:
        symbol = one.symbol.upper()
        if symbol and symbol not in made:
            sums[symbol] = sums.get(symbol, ZERO) + one.amount
    return [[s, f"you entered {total.normalize():f} for it, but " + (
        "it is not in the return" if s in deals else "there are no trades of it")]
        for s, total in sums.items()]  # fmt: skip


def deals_of(
    ctx: Context, trades: Sequence[Trade], market: str, given: ReturnsInput
) -> tuple[dict[str, list[Deal]], list[str], str]:
    """Trades of each symbol. Charges that nobody gave come from the rule book of that day."""
    fees: dict[date, Tariff | None] = {}

    def charges(trade: Trade) -> Decimal | None:
        if trade.charges is not None:
            return trade.charges
        if trade.day not in fees:
            try:
                fees[trade.day] = tariff(ctx, market, "delivery", given.broker, given.rates,
                                         on=trade.day)  # fmt: skip
            except DataGap:
                fees[trade.day] = None
        rule = fees[trade.day]
        # The rule book counts whole shares. A part of one costs next to nothing.
        return rule and rule.bill(trade.side, trade.price, int(trade.quantity)).total

    made: dict[str, list[Deal]] = {}
    worked = missing = 0
    for trade in sorted(trades, key=lambda t: t.day):
        cost = charges(trade)
        worked += trade.charges is None and cost is not None
        missing += cost is None
        made.setdefault(trade.symbol, []).append(
            Deal(trade.day, trade.side, trade.quantity, trade.price, cost or ZERO)
        )
    notes = []
    if worked:
        notes.append(f"The charges of {worked} of {len(trades)} trades were worked out from the "
                     "rule book, because they are not in your data.")  # fmt: skip
        notes += list(next(f for f in fees.values() if f).notes)
    if missing:
        notes.append(f"The charges of {missing} of {len(trades)} trades are not known and count "
                     "as zero.")  # fmt: skip
    return made, notes, "charges_missing" if missing else ""


@dataclass(frozen=True)
class Told:
    matched: list[str]
    """Which dividends an entry of the person was taken for."""
    unsure: list[str]
    """What the data says it does not know about splits and dividends."""


def _prices(
    ctx: Context, deals: dict[str, list[Deal]], today: date, market: str
) -> tuple[dict[str, Bars], dict[str, DataGap]]:
    first = min(d[0].day for d in deals.values()) - BEFORE
    found, gaps = ctx.data.many_bars(sorted(deals), first, today, market=market, adjusted=False)
    return priced_only(found, gaps)


def actions_of(
    ctx: Context, symbol: str, deals: list[Deal], income: list[Income], market: str,
    on: date | None = None,
) -> tuple[dict[date, float], dict[date, float], Told]:  # fmt: skip
    """Splits, dividends that the person has not entered, and what is to be said about them."""
    try:
        found = ctx.data.actions(symbol, market=market, known_on=on)
    except DataGap as gap:
        raise DataGap(gap.reason_code, f"its splits and dividends are not known: {gap.reason}") \
            from None  # fmt: skip
    since = [a for a in found if deals[0].day <= a.ex_day <= (on or date.max)]
    splits: dict[date, float] = {}
    for a in since:
        if a.kind in ("split", "bonus"):
            splits[a.ex_day] = splits.get(a.ex_day, 1.0) * a.value
    each: dict[date, float] = {}
    for a in since:
        if a.kind == "dividend":
            each[a.ex_day] = each.get(a.ex_day, 0.0) + a.value
    due = {day: Decimal(str(money)) * performance.held_before(deals, splits, day)
           for day, money in each.items()}  # fmt: skip
    open_ = {day: money for day, money in due.items() if money > 0}
    said = []
    for one in sorted((i for i in income if i.symbol.upper() == symbol and i.amount > 0),
                      key=lambda i: i.day):  # fmt: skip
        near = [d for d in sorted(open_) if d <= one.day <= d + PAID_WITHIN][-MOST_AT_ONCE:]
        if not near:
            continue
        taken = _best_fit({d: open_[d] for d in near}, one.amount)
        if len(near) > 1:
            days = " and ".join(f"{d:%d %b %Y}" for d in taken)
            said.append(f"{symbol}: your entry of {one.amount.normalize():f} on "
                        f"{one.day:%d %b %Y} was taken for the dividend of {days}.")  # fmt: skip
        open_ = {d: money for d, money in open_.items() if d not in taken}
    said += [
        f"{symbol} had a {'demerger' if a.kind == 'demerger' else 'rights issue'} on "
        f"{a.ex_day:%d %b %Y}. Its price fell by what went to the holders. Shares or rights you "
        "got count only where you entered them."
        for a in since if a.kind in ("demerger", "rights")
        and performance.held_before(deals, splits, a.ex_day) > 0
    ]  # fmt: skip
    unsure = [f"{symbol}: {n}" for n in getattr(found, "notes", ())]
    return splits, {d: each[d] for d in open_}, Told(said, unsure)


def _best_fit(due: dict[date, Decimal], amount: Decimal) -> tuple[date, ...]:
    """One payment may be for several dividends, and tax may be taken off it."""
    sets = [c for n in range(1, len(due) + 1) for c in combinations(due, n)]
    return min(sets, key=lambda c: (abs(sum(due[d] for d in c) - amount), len(c)))


def _with_income(found: Followed, symbol: str, income: list[Income]) -> Followed:
    """With the dividends and fees of this share that the person entered."""
    flows, mine = list(found.flows), []
    got = found.dividends
    received, paid, charges = found.received, found.paid, found.charges
    for one in income:
        if one.symbol.upper() != symbol:
            continue
        mine.append((one.day, one.amount))
        if one.amount >= 0:
            got, received = got + one.amount, received + one.amount
        else:
            paid, charges = paid - one.amount, charges - one.amount
    return Followed(found.left, found.value, paid, received, got, charges,
                    tuple(sorted([*flows, *mine])), _with_money(found.days, mine))  # fmt: skip


def _with_money(
    days: dict[date, performance.Day], money: list[tuple[date, Decimal]]
) -> dict[date, performance.Day]:  # fmt: skip
    """With what came in and what was paid, each on the next day that has a price."""
    made = dict(days)
    for when, amount in money:
        on = next((d for d in sorted(made) if d >= when), max(made))
        day = made[on]
        came = max(amount, ZERO)
        made[on] = replace(day, fee=day.fee - min(amount, ZERO), got=day.got + came,
                           income=day.income + came)  # fmt: skip
    return made


FALL = "on the time-weighted line since the first trade, so added money is no gain"
IN_WORDS: tuple[Sentence, ...] = (
    ("The money received and the value now, less the {} put in, come to {}.",
     ["Money put in", "Gain"]),
    ("The yearly return on this money is {}.", ["Yearly return on your money"]),
    ("The time-weighted return of the whole time is {}.", ["Time-weighted return"]),
)  # fmt: skip


@capability(
    id="portfolio.returns", service=MANAGER, title="Return of a portfolio",
    does="XIRR and time-weighted return of your trades, and how far below its high it is now",
    items=("X-DIV-08", "X-AT-022"), private=True, example={"portfolio": "Main"},
)  # fmt: skip
def portfolio_returns(ctx: Context, given: ReturnsInput) -> Answer:
    seen = known(ctx, given)
    book, money = seen.book, MONEY[seen.book.market]
    last = max(seen.whole)
    flows = [f for one in seen.by_symbol.values() for f in one.flows]
    own = [(i.day, i.amount) for i in seen.own]
    paid, got = seen.sum("paid") + seen.fees, seen.sum("received") + seen.interest
    value = seen.sum("value")
    gain = got + value - paid
    rate, why = _xirr([*flows, *own], last, value)
    grown = performance.growth(seen.whole)
    covered = book.percent(value)
    line = _line(seen.whole)
    now, worst = _falls(line)
    yearly = f"{100 * rate:.2f}% a year on your dated money" if rate is not None else why
    facts = [
        Fact(
            label="Gain",
            value=two(gain),
            unit=money,
            how="money received + value now - money put in",
        ),
        Fact(
            label="Yearly return on your money",
            unit="%",
            value=None if rate is None else round(100 * rate, 2),
            how="XIRR: the one yearly rate that fits every dated payment",
        ),
        Fact(
            label="Time-weighted return",
            value=round(100 * (grown - 1), 2),
            unit="%",
            how="of the whole time, as if nothing had been added or taken out",
        ),
        Fact(label="Below its high now", value=round(now, 2), unit="%", how=FALL),
        Fact(label="Worst fall from a high", value=round(worst, 2), unit="%", how=FALL),
        Fact(label="Money put in", value=two(paid), unit=money, how="purchases and charges"),
        Fact(
            label="Money received",
            value=two(got),
            unit=money,
            how="sales after charges, dividends and interest",
        ),
        Fact(label="Value then" if given.on else "Value now", value=two(value), unit=money),
        Fact(label="Dividends", value=two(seen.sum("dividends")), unit=money),
        *(
            [Fact(label="Interest that belongs to no share", value=two(seen.interest), unit=money)]
            if seen.interest
            else []
        ),
        Fact(
            label="Charges",
            value=two(seen.sum("charges") + seen.fees),
            unit=money,
            how="from your trades and the fees you entered; where a trade has none, by the rule "
            "book, and zero where that has no rate",
        ),
        Fact(label="First trade", value=min(d for d, _ in flows)),
        Fact(label="Part of the value that is covered", value=two(covered), unit="%"),
        *book.used,
    ]
    return Answer(
        headline=f"{'A gain' if gain >= 0 else 'A loss'} of {shown(abs(gain), money)}: "
        f"{yearly}.",
        facts=facts,
        tables=[*tell(last, facts, IN_WORDS), _shares(seen, last, money), *_gone(seen)],
        charts=[Chart(title="One hundred, time-weighted", x=[d for d, _ in line],
                      series={"Portfolio": [v for _, v in line]})],
        notes=[*([] if rate is not None else [f"No yearly rate: {why}."]),
               *(["Something is left out, so this is the return of a part."] if seen.gone else []),
               "Cash that lies idle, and taxes on gains, are not in it.", *seen.notes],
        status="partial" if seen.partial else "ok", reason_code=seen.partial,
        market=book.market, as_of=last,
        data={"xirr": rate, "twr": grown - 1, "gain": gain, "paid": paid, "received": got,
              "value": value, "left_out": seen.gone, "line": [[d, v] for d, v in line[-400:]]},
    )  # fmt: skip


def _xirr(
    flows: list[tuple[date, Decimal]], last: date, value: Decimal
) -> tuple[float | None, str]:
    try:
        dated = [(d, float(a)) for d, a in flows]
        return returns.xirr([*dated, (max(last, max(d for d, _ in flows)), float(value))]), ""
    except returns.NoRate as problem:
        return None, str(problem)


def _line(days: dict[date, performance.Day]) -> list[tuple[date, float]]:
    """The growth up to each day, worked out once from the start."""
    return [(day, round(100 * grown, 3)) for day, grown in performance.growths(days).items()]


def _falls(line: list[tuple[date, float]]) -> tuple[float, float]:
    """Percent below the highest value so far, now and at the worst. The start counts as one."""
    values = [100.0, *(v for _, v in line)]
    under = [100 * (v / high - 1) for v, high in zip(values, accumulate(values, max), strict=True)]
    return under[-1], min(under)


def _shares(seen: Known, last: date, money: str) -> Table:
    rows = []
    for symbol, one in sorted(seen.by_symbol.items(), key=lambda x: -abs(x[1].gain)):
        rate, _ = _xirr(list(one.flows), last, one.value)
        rows.append([symbol, two(one.paid), two(one.received), two(one.value), two(one.gain),
                     None if rate is None else round(100 * rate, 2),
                     round(100 * (one.growth - 1), 2)])  # fmt: skip
    return Table(
        title="Each share", rows=rows, units=["", money, money, money, money, "%", "%"],
        columns=["Symbol", "Put in", "Received", "Value now", "Gain", "Yearly return",
                 "Time-weighted, whole time"],
    )  # fmt: skip


def _gone(seen: Known) -> list[Table]:
    rows = [list(r) for r in dict.fromkeys(map(tuple, seen.gone))]
    return [Table(title="Not in the return", columns=["What", "Why"], rows=rows)] if rows else []


# Where it came from


OF_NO_SHARE = "Of no share"


class ExplainInput(ReturnsInput):
    index: Symbol | None = Field(
        None, description="ETF that stands for the market; empty for a Nifty 50 ETF"
    )


@capability(
    id="portfolio.explain_return", service=MANAGER, title="Return explained",
    does="Attribution of a past gain: index, sector, selection, dividends and charges",
    items=("N-40",), private=True, example={"portfolio": "Main"},
)  # fmt: skip
def explain_return(ctx: Context, given: ExplainInput) -> Answer:
    seen = known(ctx, given)
    book, money, main = seen.book, MONEY[seen.book.market], given.index or MAIN[seen.book.market]
    kinds = {p.symbol: p for p in book.positions}
    wanted = {s: _sector_index(kinds.get(s)) for s in seen.by_symbol}
    start = min(d[0].day for d in seen.deals.values()) - BEFORE
    names = sorted({main} | {i for i in wanted.values() if i})
    found, gaps = ctx.data.many_bars(names, start, given.on, market=book.market)
    found, gaps = corrected_only(found, gaps)
    if main not in found:
        raise DataGap("no_index", f"there are no prices of {main}: {gaps[main].reason}")
    lines = {s: {r.day: r.close for r in b.rows} for s, b in found.items()}
    rows, no_sector = [], []
    for symbol, one in seen.by_symbol.items():
        deals, splits = seen.deals[symbol], seen.splits[symbol]
        cut = symbol in seen.cut
        market = performance.mirrored(deals, lines[main], splits, whole=cut)
        near = lines.get(wanted[symbol] or "")
        sector = performance.mirrored(deals, near, splits, whole=cut) if near else None
        if sector is None:
            no_sector.append(symbol)
        own = one.price_gain - (market if sector is None else sector)
        rows.append([symbol, wanted[symbol] if sector is not None else "none", market,
                     0.0 if sector is None else sector - market, own, float(one.dividends),
                     -float(one.charges), float(one.gain)])  # fmt: skip
    labels = ["The whole market", "The sectors", "Your choice of shares", "Dividends", "Charges",
              "Together"]  # fmt: skip
    if seen.own:
        labels[3] = "Dividends and interest"
        rows.append([OF_NO_SHARE, "none", 0.0, 0.0, 0.0, float(seen.interest), -float(seen.fees),
                     float(seen.interest - seen.fees)])  # fmt: skip
    totals = [sum(r[n] for r in rows) for n in range(2, 8)]
    partial = seen.partial or ("no_sector_index" if no_sector else "")
    own = totals[2]
    return Answer(
        headline=f"Of a gain of {shown(totals[5], money)}, {shown(totals[0], money)} came from the "
        f"market, {shown(totals[1], money)} from the sectors and {shown(own, money)} from your own "
        "choice.",
        facts=[Fact(label="Gain", value=round(totals[5], 2), unit=money),
               Fact(label="From the market", value=round(totals[0], 2), unit=money,
                    how="the same money on the same days in the ETF, sold in the same parts"),
               Fact(label="From the sectors", value=round(totals[1], 2), unit=money,
                    how="the same in the index of each sector, less the market"),
               Fact(label="From your choice of shares", value=round(own, 2), unit=money,
                    how="price gain of the shares less that of their sector"),
               Fact(label="Compared with", value=main), *book.used],
        tables=[
            Table(title="Where the gain came from", columns=["Part", "Money"], units=["", money],
                  rows=[[a, round(b, 2)] for a, b in zip(labels, totals, strict=True)]),
            Table(title="Each share", units=["", "", *[money] * 6],
                  columns=["Symbol", "Sector index", *labels],
                  rows=[[r[0], r[1], *(round(v, 2) for v in r[2:])] for r in rows]),
            *_gone(seen),
        ],
        notes=[
            "Charges of the ETF and dividends of the indexes are not counted, so the market did a "
            "little better than shown.",
            *([f"No sector index for {', '.join(no_sector)}. What its sector did is in your own "
               "choice."] if no_sector else []),
            "This covers one period. It does not prove skill or its absence.", *seen.notes,
        ],
        status="partial" if partial else "ok", reason_code=partial, market=book.market,
        as_of=max(seen.whole), data={"parts": dict(zip(labels, totals, strict=True))},
    )  # fmt: skip


def _sector_index(held) -> str | None:
    if held is None or held.kind != "share":
        return None
    for name, index in SECTOR_INDEX.items():
        group = groups.KNOWN.get(name)
        if group and groups.belongs(group, held)[0] == "yes":
            return index
    return None
