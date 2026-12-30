"""The Indian tax view of one financial year, from your trades and dated rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from fractions import Fraction
from functools import cache

from finbuzz.data.contracts import TRUSTS, DataGap
from finbuzz.files.accounts import one_spelling
from finbuzz.finance import tax
from finbuzz.finance.lots import VALUED, Event, walk
from finbuzz.finance.money import exact
from finbuzz.finance.tax import Loss
from finbuzz.services.kit import Answer, CannotDo, Context, capability
from finbuzz.services.saving import local_day
from finbuzz.services.tax import paid, shown
from finbuzz.services.tax import trades as reading
from finbuzz.services.tax.doubts import worst
from finbuzz.services.tax.form import EXAMPLE, TaxInput
from finbuzz.services.tax.law import Law
from finbuzz.services.tax.person import person
from finbuzz.services.tax.trades import Security
from finbuzz.services.tax.years import Facts, Sum, cost

SERVICE = "Income, Bonds & Tax"


@capability(
    id="tax.india", service=SERVICE, title="Indian tax on gains and dividends",
    does="Short and long-term gains lot by lot, losses set off and carried forward, dividends and "
    "a checklist for the end of the year", items=("N-45",), private=True, example=EXAMPLE,
)  # fmt: skip
def india(ctx: Context, given: TaxInput) -> Answer:
    today = local_day("IN")
    start = _year(given.year, today)
    if given.resident is False:
        raise CannotDo("these are the rules for people living in India. Who lives abroad is taxed "
                       "by others, which are not in the rule book", "not_resident")  # fmt: skip
    law = Law(ctx)
    facts, everything, unchecked, notes = _facts(ctx, given, start, today)
    own = person(law, given.top_rate, given.resident, tax.last_day(start))
    price = cache(lambda symbol: _price_2018(ctx, symbol))
    years, rests_on = worst(Sum(facts, law, price, start, own.rate), cost)
    found = None
    if given.dividends is None:
        shares = {s for s, k in facts.kinds.items() if k.kind == "share"} & facts.on_exchange
        found = paid.look_up(ctx, everything, shares - facts.unclear.keys(), start)
    return shown.answer(
        shown.Page(given, years, rests_on, facts, law, own, found, unchecked, today, notes)
    )


def _year(text: str, today: date) -> int:
    try:
        start = tax.read_year(text) if text else tax.year_of(today)
    except ValueError as problem:
        raise CannotDo(str(problem)) from None
    if start > tax.year_of(today):
        raise CannotDo(f"the year {tax.name_of(start)} has not begun")
    return start


def _facts(
    ctx: Context, given: TaxInput, start: int, today: date
) -> tuple[Facts, list[Event], list[str], list[str]]:  # fmt: skip
    kinds = {s.symbol.upper(): s for s in given.securities}
    if given.file:
        (trades, notes), twice = reading.from_file(ctx, given.file, kinds), 0
    else:
        (trades, twice), notes = reading.read(given.trades, kinds), []
        ctx.own("your trades")
    told = reading.events(given.happened, kinds)
    marks = reading.marks(ctx, given.file) if given.file else {}
    spelt = one_spelling((*trades, *told), marks)
    trades, told = spelt[: len(trades)], spelt[len(trades) :]
    symbols = {t.symbol for t in trades}
    kinds, listed, unclear = _known(ctx, symbols, kinds)
    trades = [_as_fund(t) if t.symbol in kinds and kinds[t.symbol].kind == "fund" else t
              for t in trades]  # fmt: skip
    # A fund house pays out no bonus that would have to be looked up.
    shares = sorted(s for s in symbols if s in kinds and kinds[s].kind == "share")
    more, doubtful, unchecked = reading.unsaid(ctx, trades, told, shares)
    everything = [e for e in (*trades, *told, *more) if e.day <= tax.last_day(start)]
    if not everything:
        raise CannotDo(f"there is no trade up to the end of {tax.name_of(start)}")
    notes += [f"{twice} trades were in the file twice and count once."] if twice else []
    notes += [f"Added from the data: a bonus of {e.symbol} on {e.day:%d %b %Y}." for e in more]
    facts = Facts(
        book=walk(everything), kinds=kinds, unclear={**doubtful, **unclear},
        bonuses=tuple(e for e in (*told, *more) if e.kind == "bonus"),
        kept={(h.symbol.upper(), h.day): h.kept_to_end for h in given.happened
              if h.kind == "redeemed"},
        on_exchange=frozenset(listed | (symbols if given.file else set())),
        old=_old(given, start, today), filed=given.filed_in_time,
    )  # fmt: skip
    return facts, everything, unchecked, notes


def _old(given: TaxInput, start: int, today: date) -> tuple[Loss, ...]:
    old = tuple(
        Loss(_year(o.year, today), term, Fraction(getattr(o, term)))
        for o in given.old_losses for term in ("long", "short") if getattr(o, term)
    )  # fmt: skip
    if late := [tax.name_of(o.year) for o in old if o.year >= start]:
        raise CannotDo(f"a loss of {late[0]} is not older than {tax.name_of(start)}")
    return old


def _as_fund(trade: Event) -> Event:
    return replace(trade, on_exchange=False)


def _known(
    ctx: Context, symbols: set[str], told: dict[str, Security]
) -> tuple[dict[str, Security], set[str], dict[str, str]]:
    """What the data says of each symbol: shares it knows as listed, funds of an unknown sort, and
    symbols where it says something else than the person."""
    kinds, listed, unclear = dict(told), set(), {}
    asked = {s for s in symbols if s not in told or told[s].kind == "share"}
    for symbol in sorted(asked):
        try:
            known = ctx.data.instrument(symbol)
        except DataGap:
            continue
        kind = "trust" if known.kind in TRUSTS else known.kind
        if kind == "share":
            listed.add(symbol)
            kinds.setdefault(symbol, Security(symbol=symbol, kind="share"))
        elif symbol in told:
            unclear[symbol] = (f"you call it a share, but the data calls it {kind}. Write "
                               "what it is under Securities")  # fmt: skip
        elif kind in ("fund", "etf"):
            kinds[symbol] = Security(symbol=symbol, kind="fund")
        elif kind in ("trust", "gold_bond"):
            kinds[symbol] = Security(symbol=symbol, kind=kind)
    return kinds, listed, unclear


def _price_2018(ctx: Context, symbol: str) -> Fraction:
    """The highest price of the last trading day up to 31 January 2018, as it was then."""
    bars = ctx.data.bars(symbol, date(2018, 1, 1), VALUED, adjusted=False)
    return Fraction(exact(str(round(bars.last.high, 2))))
