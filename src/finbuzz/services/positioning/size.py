"""How many whole futures contracts fit the risk: world contracts, Indian index futures, others."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal, NamedTuple

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.data.symbols import INDICES
from finbuzz.finance import sizing
from finbuzz.finance.money import percent_of
from finbuzz.finance.sizing import Cost
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, capability
from finbuzz.services.options.common import look_up, lot_size
from finbuzz.services.positioning.markets import (
    CONTRACTS,
    SERVICE,
    WATCHED,
    PriceOf,
    prices,
    written,
)
from finbuzz.services.risk import limits, words
from finbuzz.services.risk.common import Percent, Positive, fits
from finbuzz.services.risk.rates import tariff
from finbuzz.services.risk.size import MOST_LOSS, Own
from finbuzz.services.saved import OLD_FILE
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

Name = Literal[
    "nifty50", "niftybank", "niftyfinserv", "niftymidselect", "niftynext50", "gold", "silver",
    "copper", "platinum", "crude", "natgas", "dollar", "euro", "yen", "pound",
    "australian_dollar", "canadian_dollar", "franc", "sp500", "nasdaq100", "dow", "russell2000",
    "vix", "ust2y", "ust5y", "ust10y", "ust30y", "bitcoin", "own",
]  # fmt: skip
MOST = 10**6
MUCH = 2
MOST_GAP = 5
"""Percent between an index and its future. More is a price of another day, or a mistake."""
AS_NSE = "Charges are counted as for a future on shares at NSE. Those of goods are different."
LEARN = " Whoever lives in India may not send its margin abroad, so this is to learn."
INDIAN_STEP = Decimal("0.05")
RULE = "lrs.futures_abroad"


class SizeInput(Given):
    contract: Name = Field(
        description="The future. own: any other, such as gold on the MCX; then type its size below"
    )
    short: bool = Field(False, description="Tick if you sell first and hope for a fall")
    entry: Positive | None = Field(
        None, description="Price at which you would trade. Empty: the last close"
    )
    stop: Positive = Field(description="Price at which you would give up")
    index_now: Decimal | None = Field(
        None, ge=0, description="Only if the stop is a price of the index or rate behind the "
        "future: its price now. The stop is then moved by the difference to the future"
    )  # fmt: skip
    account: Positive = Field(description="Value of your whole trading account")
    account_money: Literal["INR", "USD"] = Field("INR", description="Money of the account")
    risk_percent: Percent | None = MOST_LOSS
    usdinr: Positive | None = Field(
        None, description="Rupees for one US dollar. Empty: looked up when it is needed"
    )
    margin: Positive | None = Field(
        None, description="Margin your broker asks for one contract, in the money of the account"
    )
    cash: Positive | None = Field(
        None, description="Money free for margin. Empty: the whole account"
    )
    most: int | None = Field(None, ge=1, le=MOST, description="Never more contracts than this")
    own_size: Positive | None = Field(
        None, description="Only for own: money for one point of price. MCX gold is quoted for 10 "
        "grams, so a contract of 1 kg gives 100"
    )  # fmt: skip
    own_step: Positive | None = Field(None, description="Only for own: smallest step of the price")
    own_money: Literal["INR", "USD"] = Field("INR", description="Only for own: money of the price")
    old_file: bool = OLD_FILE


class Terms(NamedTuple):
    title: str
    size: Decimal
    step: Decimal
    money: str
    bond: bool = False
    source: str = ""
    first: str = ""
    notes: tuple[str, ...] = ()
    old: bool = False


@capability(
    id="positioning.futures_size", service=SERVICE, title="Futures contracts that fit your risk",
    does="Whole contracts of 23 world futures, of Indian index futures or of your own contract, "
    "never above the loss you accept", items=("skill:futures-position-sizer",), private=True,
    example={"contract": "nifty50", "entry": 24000, "stop": 23800, "account": 2000000},
)  # fmt: skip
def futures_size(ctx: Context, given: SizeInput) -> Answer:
    today = local_day("IN")
    ctx.own("your account and prices")
    entry, seen, notes = _entry(ctx, given, today)
    given, said = _moved_stop(given, entry)
    notes += said
    terms = _terms(ctx, given, entry, today)
    notes += _checked(terms, entry, given.stop, given.short)
    rate, said = _rate(ctx, given, terms, today)
    notes += said
    own = _own(ctx, "IN" if given.account_money == "INR" else "US")
    most, said = own.most_loss(given.risk_percent)
    notes += said
    budget, said = own.budget(percent_of(most, given.account),
                              "IN" if given.account_money == "INR" else "US")  # fmt: skip
    notes += said
    point = terms.size * rate
    try:
        fit = sizing.futures_lots(
            given.account, entry, given.stop, budget / given.account * 100, lot_size=1,
            point_value=point, short=given.short, margin_each=given.margin, funds=given.cash,
        )  # fmt: skip
    except ValueError as problem:
        raise fits(problem) from None
    each, value = abs(entry - given.stop) * point, entry * point
    cost, said = _charges(ctx, given, terms, entry, own)
    notes += said
    if cost:
        lot = int(terms.size)
        fit = min(fit, sizing.within(budget / rate, abs(entry - given.stop), lot=lot, cost=cost)
                  // lot)  # fmt: skip
    count = min(fit, given.most or fit)
    if own.position is not None and value * count > own.position:
        count = int(own.position // value)
        notes.append("Your saved limit for one share counts for the value of the contracts.")
    if count > MOST:
        raise CannotDo(f"{count} contracts cannot be right. Check the prices and the size of one")
    charged = cost(count * int(terms.size)) * rate if cost and count else Decimal(0)
    loss, money = each * count + charged, given.account_money
    word = "Sell" if given.short else "Buy"
    abroad = _abroad(ctx, terms, given, today)
    open_ = "old_file" if terms.old else "" if given.margin or not count else "no_margin"
    return Answer(
        headline=(f"{word} at most {count} {_title(terms, count)}; at the stop you lose "
        f"{show(float(loss), money)}.{terms.first}" if count else
        f"Not even one contract fits ({terms.title}): at the stop it loses "
        f"{show(float(each), money)}, and you accept {show(float(budget), money)}.{terms.first}")
        + ("" if given.margin or not count else " Whether your money is enough for the margin is "
           "not known: enter it.") + (LEARN if abroad else ""),
        facts=[
            Fact(label="Contracts", value=count, how="most loss / loss of one, rounded down"),
            Fact(label="Loss of one contract at the stop", value=float(each), unit=money,
                 how="(entry - stop) x size of one x exchange rate, without charges"),
            Fact(label="Loss at the stop", value=float(loss), unit=money,
                 how="with charges" if cost else "without charges"),
            *([Fact(label="Charges if stopped out", value=float(charged), unit=money)]
              if cost else []),
            Fact(label="Part of the account", unit="%",
                 value=round(float(loss / given.account * 100), 2)),
            Fact(label="Most loss you accept", value=float(budget), unit=money),
            Fact(label="Value of the contracts", value=float(value * count), unit=money),
            Fact(label="Entry", value=written(float(entry)), how=seen),
            Fact(label="Stop", value=written(float(given.stop))),
            Fact(label="Money for one point of price", value=float(terms.size), unit=terms.money),
            Fact(label="Smallest step", value=written(float(terms.step))),
            Fact(label="Charges", value="not counted"),
        ],
        notes=[
            *notes, *terms.notes,
            "A price can jump past the stop, and then you lose more.",
            *([] if given.margin else ["Enter the margin that your broker asks, or the size may "
                                       "need more money than you have."]),
            *(["Keep the stop where the idea is wrong. Do not move it closer only to make a "
               "contract fit; take a smaller contract or none."] if not count else []),
            *([f"You risk more than {MUCH}% of the account on one trade."]
              if most > MUCH else []),
            *abroad,
        ],
        data={"contracts": count, "loss": loss, "each": each, "entry": entry, "stop": given.stop,
              "point_value": terms.size, "short": given.short, "symbol": _symbol(given.contract),
              "market": "IN" if terms.money == "INR" else "US"},
        status="stale" if terms.old else "partial" if open_ else "ok", reason_code=open_,
        as_of=today, market="IN" if terms.money == "INR" else "GLOBAL",
    )  # fmt: skip


def _title(terms: Terms, count: int) -> str:
    return terms.title.replace("lots of", "lot of").replace("contracts of", "contract of") if (
        count == 1) else terms.title  # fmt: skip


def _symbol(contract: str) -> str:
    """GOLD and COPPER are also shares in the US. The journal must not measure on their prices."""
    name = contract.upper().replace("_", "-")
    return name if name in INDICES else f"{name}-FUT"


def _entry(ctx: Context, given: SizeInput, today: date) -> tuple[Decimal, str, list[str]]:
    if given.entry:
        return given.entry, "", []
    seen = WATCHED.get(given.contract)
    if seen is None or seen.kind in ("fund", ""):
        raise CannotDo("enter the price at which you would trade", "no_entry")
    try:
        held = prices(ctx, given.contract, PriceOf(), today - timedelta(14), today)
    except DataGap as gap:
        raise CannotDo(f"enter the price at which you would trade: {gap.reason}",
                       "no_entry") from gap  # fmt: skip
    last = held.days[-1]
    price = Decimal(f"{last.close:.10g}")
    return (
        price,
        f"close of {last.day:%d %b %Y}",
        ["The entry is the last close. Enter your real price before you trade.", *held.notes()],
    )


def _moved_stop(given: SizeInput, entry: Decimal) -> tuple[SizeInput, list[str]]:
    """An index that reaches the stop soon finds its future as far from it as now, and on the day
    the future ends no longer apart from it. The wider of the two distances counts."""
    if not given.index_now or (gap := entry - given.index_now) == 0:
        return given, []
    if abs(gap) > given.index_now * MOST_GAP / 100:
        raise CannotDo(f"the entry is more than {MOST_GAP}% from the index. Enter the price of the "
                       "future of today", "far_from_index")  # fmt: skip
    moved = given.stop + gap
    stop = max(moved, given.stop) if given.short else min(moved, given.stop)
    said = [f"The stop {written(float(given.stop))} is one of the index or rate, which is at "
            f"{written(float(given.index_now))}, with the future at {written(float(entry))}. When "
            f"the index gets there, the future is near {written(float(moved))} if that is soon, "
            f"and near {written(float(given.stop))} if that is on its last day. Counted with the "
            f"stop further away: {written(float(stop))}."]  # fmt: skip
    return given.model_copy(update={"stop": stop}), said


def _terms(ctx: Context, given: SizeInput, entry: Decimal, today: date) -> Terms:
    if given.contract == "own":
        if not given.own_size or not given.own_step:
            raise CannotDo("for a contract of your own enter its size and its smallest step, as "
                           "the exchange shows them", "no_contract")  # fmt: skip
        return Terms("contracts of your own", given.own_size, given.own_step, given.own_money)
    if given.own_size or given.own_step:
        raise CannotDo("the size of this contract is known. Choose own to type another one")
    if held := CONTRACTS.get(given.contract):
        return Terms(held.title, held.size, held.tick, "USD", held.bond, held.source)
    # The price is typed or the last close, so only the lot can be from a saved file.
    name = look_up(ctx, given.contract.upper(), entry, today, old_file=given.old_file)
    name.notes.clear()
    lot = lot_size(ctx, name, None, None, today)
    return Terms(f"lots of {name.symbol} ({lot} units)", Decimal(lot), INDIAN_STEP, "INR",
                 first=name.first, notes=tuple(name.notes), old=name.old)  # fmt: skip


def _checked(terms: Terms, entry: Decimal, stop: Decimal, short: bool) -> list[str]:
    try:
        far = sizing.distance(entry, stop, short=short)
    except ValueError as problem:
        raise fits(problem) from None
    if far < terms.step:
        raise CannotDo(f"the stop is closer than one step of the price ({terms.step})")
    off = [w for w, p in (("entry", entry), ("stop", stop)) if p % terms.step]
    if off and terms.bond:
        raise CannotDo(
            f"the {off[0]} is no price of this bond future, which moves in steps of {terms.step}. "
            "Bond prices are written in 32nds: 110'16 means 110 + 16/32 = 110.50, not 110.16",
            "off_step",
        )  # fmt: skip
    return [f"The {' and the '.join(off)} are between two steps of the price ({terms.step}). An "
            "order needs a full step."] if off else []  # fmt: skip


def _rate(ctx: Context, given: SizeInput, terms: Terms, today: date) -> tuple[Decimal, list[str]]:
    """Money of the account for one unit of the money of the contract."""
    if terms.money == given.account_money:
        return Decimal(1), []
    if given.usdinr:
        rupees, said = given.usdinr, []
    else:
        try:
            last = ctx.data.series("fx.usdinr")[-1]
        except DataGap as gap:
            raise CannotDo(f"enter the rupees for one dollar: {gap.reason}", "no_rate") from gap
        rupees = Decimal(str(last.value))
        said = [f"One dollar is counted as ₹{rupees} ({last.period_end:%d %b %Y})."]
    return (rupees if terms.money == "USD" else 1 / rupees), said


def _charges(
    ctx: Context, given: SizeInput, terms: Terms, entry: Decimal, own: Own
) -> tuple[Cost | None, list[str]]:  # fmt: skip
    """What both orders cost, in the money of the contract. Known for futures at NSE only."""
    if terms.money != "INR" or terms.size % 1:
        return None, ["Charges are not counted, so the loss is a little larger."]
    try:
        held = tariff(ctx, "IN", "future", own.broker, None)
    except DataGap as gap:
        return None, [f"Charges are not counted: {gap.reason}."]
    said = [AS_NSE] if given.contract == "own" else []
    return held.round_trip(entry, given.stop, given.short), [*held.notes, *said]


def _own(ctx: Context, market: str) -> Own:
    with ctx.space() as conn:
        held = limits.newest(conn, market)
        broker = words.read(conn, market, local_day(market)).broker
    if held or broker:
        ctx.own("your risk limits and your broker's charges")
    if held is None:
        return Own(broker=broker)
    return Own(percent_of(held.risk_per_trade, held.account),
               percent_of(held.most_position, held.account), broker,
               percent=held.risk_per_trade)  # fmt: skip


def _abroad(ctx: Context, terms: Terms, given: SizeInput, today: date) -> list[str]:
    if terms.money == "INR":
        return []
    if ctx.data.rule(RULE, today).value:
        return []
    known = f" The contract's terms are from {terms.source}, read on 17 July 2026 by the original "\
        "project and not opened again." if terms.source else ""  # fmt: skip
    return [
        "Whoever lives in India may not send money abroad for the margin of futures (RBI, FAQ on "
        "the remittance scheme, question 2). Use this to learn and for paper trading. Gold, "
        "silver, copper, crude oil and natural gas also trade in rupees on the MCX: choose own.",
        *([known.strip()] if known else []),
    ]
