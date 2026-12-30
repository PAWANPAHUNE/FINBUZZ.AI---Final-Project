"""Going from what you hold to something else: preview, drift, regular money, rules and risk."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance.indicators import sma
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.portfolio import groups, limits, plans
from finbuzz.services.portfolio.asked import PLAN, WHICH
from finbuzz.services.portfolio.book import AS_TRADED, ZERO, Book, beside, load
from finbuzz.services.portfolio.build import (
    FEATURE,
    FUND_NOTE,
    HOLDS_SAVED_LIMITS,
    SAVE_AS,
    named,
    propose,
)
from finbuzz.services.portfolio.content import Limit, Limits, Target, Targets, symbols
from finbuzz.services.portfolio.health import look_table, notes, priced_holdings
from finbuzz.services.portfolio.saving import BUILDER, MANAGER
from finbuzz.services.priced import corrected
from finbuzz.services.risk.common import INDEX, MONEY, Percent, Positive
from finbuzz.services.risk.cost import BROKER, RATES
from finbuzz.services.risk.own import Compared, not_compared, of_books
from finbuzz.services.risk.rates import Broker, TypedRates, tariff
from finbuzz.services.saving import local_day
from finbuzz.services.theses.store import Symbol

EVENT_DAYS = 5
FINE = {"kept": "yes", "broken": "no", "not verified": "not known"}
ALL_COUNTED = (
    "For the limit for one share under Risk limits, all that you hold in this market was counted: "
    "all your saved portfolios together."
)
AVERAGE = 200
BAND = Decimal(5)
Others = Annotated[
    list[Symbol],
    Field(max_length=50, description="Other shares that may be bought, one on each line"),
]


# Deployment preview


class PreviewInput(Given):
    plan: str = Field("Plan", max_length=60, description="The saved plan", json_schema_extra=PLAN)
    portfolio: str = WHICH
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES


@capability(
    id="portfolio.preview", service=BUILDER, title="Preview of a plan",
    does="Every order from what you hold to a saved plan, at today's prices, with charges and "
    "checks. Places none", items=("X-WF-02", "X-AT-017"), private=True, **FEATURE,
    example={"plan": "Plan", "portfolio": "Main"},
)  # fmt: skip
def preview(ctx: Context, given: PreviewInput) -> Answer:
    goal = load(ctx, given.plan)
    held = load(ctx, given.portfolio, [p.symbol for p in goal.positions if p.tradable],
                goal.limits)  # fmt: skip
    if goal.market != held.market:
        raise CannotDo("the plan and the holdings are in two markets", "two_markets")
    fees = tariff(ctx, held.market, "delivery", given.broker, given.rates)
    now, wanted, orders, other = held.by_symbol(), goal.by_symbol(), [], []
    quantities, cash = {}, held.cash
    for symbol in sorted(now.keys() | wanted.keys()):
        a, b = now.get(symbol), wanted.get(symbol)
        step = (b.quantity if b else ZERO) - (a.quantity if a else ZERO)
        if not step:
            continue
        if a is None or not a.tradable or step != step.to_integral_value():
            other.append([symbol, step, "not in whole shares at a market price"])
            continue
        side, count = ("buy" if step > 0 else "sell"), int(abs(step))
        bill = fees.bill(side, a.price, count).total
        cash -= step * a.price + bill
        quantities[a.key] = a.quantity + step
        orders.append([symbol, side, count, a.price, a.price * count, bill])
    orders.sort(key=lambda o: (o[1] == "buy", o[0]))
    after = held.holding(quantities, cash)
    mine = [*goal.limits, *(x for x in held.limits if x not in goal.limits)]
    found = limits.check(after, mine) if cash >= 0 else []
    others = beside(ctx, held) if cash >= 0 else []
    account = of_books(ctx, after, *others) if cash >= 0 else Compared()
    broken = [c.label for c in found if c.status == "broken"]
    open_ = [c.label for c in found if c.status == "not verified"]
    money, ready = MONEY[held.market], "yes" if cash >= 0 else "no"
    partial = held.unsure or goal.unsure or ("not_verified" if open_ else "") or (
        "charges_missing" if fees.missing and orders else "")  # fmt: skip
    checks = [_enough(ready, fees.missing if orders else ()), _kept(ready, found, broken, open_),
              *([["Limit for one share under Risk limits", FINE[account.state], account.says]]
                if account.state else []),
              *_ahead(ctx, [o[0] for o in orders], held.market)]  # fmt: skip
    return Answer(
        headline=f"Orders that would lead from {held.title} to {goal.title}: {len(orders)}."
        if ready == "yes" else "There is not enough money for this plan at today's prices.",
        facts=[
            Fact(label="Orders", value=len(orders)),
            Fact(label="Bought and sold", value=round(sum((o[4] for o in orders), ZERO), 2),
                 unit=money),
            Fact(label="Charges", value=round(sum((o[5] for o in orders), ZERO), 2), unit=money),
            Fact(label="Cash now", value=limits.two(held.cash), unit=money),
            Fact(label="Cash after it", value=limits.two(cash), unit=money),
            *(f.model_copy(update={"label": "Saved plan used"}) for f in goal.used), *held.used,
            *(fees.facts if orders else ()),
        ],
        tables=[
            Table(title="Orders", columns=["Symbol", "Side", "Shares", "Price", "Value", "Charges"],
                  units=["", "", "shares", money, money, money],
                  rows=[[*o[:3], *map(limits.two, o[3:])] for o in orders]),
            Table(title="Before you order", columns=["Check", "Fine", "Detail"], rows=checks),
            *limits.tables(found),
            *([Table(title="Not part of the orders", columns=["Holding", "Change", "Why"],
                     rows=other)] if other else []), *look_table(held),
        ],
        notes=["Nothing was ordered. You place each order yourself, and the price will be another "
               "one.", f"Prices are {AS_TRADED}.", *fees.notes,
               *([FUND_NOTE] if any(p.kind == "etf" for p in after.positions) else []),
               *([ALL_COUNTED, not_compared()] if account.state else []), *notes(held)],
        output_class="security_opinion", market=held.market, as_of=held.as_of,
        status="partial" if partial else "ok", reason_code=partial,
        data={"orders": [dict(zip(("symbol", "side", "quantity", "price", "value", "charges"), o,
                                  strict=True)) for o in orders], "ready": ready == "yes",
              "broken": broken},
    )  # fmt: skip


def _enough(ready: str, missing: tuple[str, ...]) -> list[str]:
    said = "cash now plus sales, less purchases and charges"
    if ready == "yes" and missing:
        return ["Money for all of it", "not known", f"{said}, but without {' and '.join(missing)}"]
    return ["Money for all of it", ready, said]


def _kept(ready: str, found: list, broken: list[str], open_: list[str]) -> list[str]:
    """Only limits that are all kept for sure are a yes."""
    if not found:
        why = "there is no limit" if ready == "yes" else "there is not enough money for the orders"
        return ["Limits after it", "not tested", why]
    if broken:
        return ["Limits after it", "no", "; ".join(broken)]
    if open_:
        return ["Limits after it", "not known", f"not verified: {'; '.join(open_)}"]
    return ["Limits after it", "yes", "tested at today's prices"]


def _ahead(ctx: Context, symbols: list[str], market: str) -> list[list]:
    if not symbols:
        return []
    name = f"No event in {EVENT_DAYS} days"
    try:
        found = ctx.call("risk.events", symbols=symbols, days=EVENT_DAYS, market=market)
    except (DataGap, CannotDo) as gap:
        return [[name, "not known", gap.reason]]
    hit, unsure = found.data["with_event"], found.data["unsure"]
    state = "no" if hit else "not known" if unsure else "yes"
    return [[name, state, ", ".join(hit) or "; ".join(unsure) or "a calendar can miss one"]]


# Drift and rebalancing


class RebalanceInput(Given):
    portfolio: str = WHICH
    targets: Targets = Field([], description="Wished shares; empty for the saved ones")
    band: Percent = Field(BAND, description="Act only beyond this many percent points")
    anyway: bool = Field(False, description="Tick for a plan also when nothing is beyond the band")
    shares: Others = []
    cash_left: Percent | None = Field(None, description="Most cash to leave, in percent")
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES
    save_as: str = SAVE_AS


@capability(
    id="portfolio.rebalance", service=BUILDER, title="Drift and rebalancing",
    does="The drift of each holding from your targets, and a plan back when it leaves the band",
    items=("X-WF-03", "X-AT-018"), private=True, **FEATURE,
    example={"portfolio": "Main", "targets": [{"what": "cash", "percent": 10}], "band": 5},
    remade=HOLDS_SAVED_LIMITS,
)  # fmt: skip
def rebalance(ctx: Context, given: RebalanceInput) -> Answer:
    book = load(ctx, given.portfolio, given.shares, typed=symbols(given.targets))
    targets = tuple(given.targets or book.targets)
    if not targets:
        raise CannotDo("no wished shares are saved or entered", "no_targets")
    if book.unvalued or not book.total:
        raise CannotDo("something in it has no price, so no share is known", "no_price")
    rows = [_drift(book, t, given.band) for t in targets]
    table = Table(title="Drift", rows=rows, units=["", "%", "%", "%", "", ""],
                  columns=["Part", "Wished", "Now", "Drift", "State", "Why"])  # fmt: skip
    beyond = [r[0] for r in rows if r[4] == "beyond the band"]
    if beyond or given.anyway:
        wish = plans.Wish(
            limits=book.limits, targets=targets, goal="targets", cash_left=given.cash_left
        )
        said = f"{len(beyond)} of {len(rows)} parts are beyond the band of {given.band}%."
        made = propose(ctx, book, wish, given.broker, given.rates, [table], said)
        made = named(ctx, made, given.save_as)
        return made.model_copy(update={"tables": [table, *(t for t in made.tables if t != table)]})
    open_ = any(r[4] == "not verified" for r in rows)
    partial = book.unsure or ("not_verified" if open_ else "")
    return Answer(
        headline=f"Every known part is inside the band of {given.band}%. Nothing is proposed.",
        facts=[Fact(label="Parts beyond the band", value=0),
               Fact(label="Parts not verified", value=sum(r[4] == "not verified" for r in rows)),
               *book.used],
        tables=[table, *look_table(book)], notes=notes(book), market=book.market,
        as_of=book.as_of, status="partial" if partial else "ok", reason_code=partial,
        data={"beyond": []},
    )  # fmt: skip


def _drift(book: Book, target: Target, band: Decimal) -> list:
    maybe = ZERO
    if target.what == "cash":
        name, worth = "cash", book.cash
    else:
        name = target.name.upper() if target.what == "symbol" else target.name
        if target.what == "group":
            group = groups.find(target.name)
            name = group.name
            state = {p.key: groups.belongs(group, p)[0] for p in book.positions}
        else:
            keys = plans.members(book, target.model_copy(update={"percent": ZERO}))
            state = {p.key: "yes" if p.key in keys
                     else "maybe" if p.why or (target.what == "kind" and p.kind == "not known")
                     else "no" for p in book.positions}  # fmt: skip
        worth = sum((p.value for p in book.positions if state[p.key] == "yes"), ZERO)
        maybe = sum((p.value for p in book.positions if state[p.key] == "maybe"), ZERO)
    now = book.percent(worth)
    most = book.percent(worth + maybe)
    drift = now - target.percent
    # With something unknown it is beyond the band only if that holds at both ends.
    ends = (now - target.percent, most - target.percent)
    if all(e > band for e in ends) or all(e < -band for e in ends):
        state = "beyond the band"
    elif maybe:
        state = "not verified"
    else:
        state = "inside"
    why = f"up to {limits.two(most)}% if everything unknown belonged to it" if maybe else ""
    return [name, target.percent, limits.two(now), limits.two(drift), state, why]


# Regular money


class ContributeInput(Given):
    portfolio: str = WHICH
    amount: Positive = Field(description="Money each time")
    every: Literal["month", "quarter"] = Field("month", description="How often")
    times: int = Field(12, ge=1, le=60, description="How many times to list")
    first: date | None = Field(None, description="First day; empty for today")
    targets: Targets = Field([], description="Wished shares; empty for the saved ones")
    shares: Others = []
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES


@capability(
    id="portfolio.contribute", service=BUILDER, title="Monthly investment",
    does="Which holdings to buy each month to come nearer to your targets. Sells nothing",
    items=("X-AT-024",), private=True, **FEATURE, example={"portfolio": "Main", "amount": 25000},
)  # fmt: skip
def contribute(ctx: Context, given: ContributeInput) -> Answer:
    book = load(ctx, given.portfolio, given.shares, typed=symbols(given.targets))
    book = book.holding({}, book.cash + given.amount, keep_empty=True)
    targets = tuple(given.targets or book.targets)
    wish = plans.Wish(limits=book.limits, targets=targets, never_sell=True, new_money=given.amount,
                      only_new=True,
                      goal="targets" if targets else "even")  # fmt: skip
    days = dates_of(given.first or local_day(book.market), given.every, given.times)
    table = Table(title="Dates", columns=["Number", "Day", "Money"],
                  units=["", "", MONEY[book.market]],
                  rows=[[n, d, given.amount] for n, d in enumerate(days, 1)])  # fmt: skip
    made = propose(ctx, book, wish, given.broker, given.rates, [table])
    kept = plans.stays_as_cash(wish, book.cash)
    return made.model_copy(update={"notes": [
        *([f"Your {limits.money(kept, MONEY[book.market])} of cash is left as it is. To invest it "
           "too, wish a part for cash, also 0%."] if kept else []),
        "Only the first purchase is worked out. Run this again on each date: prices will differ.",
        "A date on a holiday moves to the next trading day.", *made.notes,
    ]})  # fmt: skip


def dates_of(first: date, every: str, times: int) -> list[date]:
    made = []
    for n in range(times):
        month = first.month - 1 + n * (3 if every == "quarter" else 1)
        year, month = first.year + month // 12, month % 12 + 1
        last = calendar.monthrange(year, month)[1]
        made.append(date(year, month, min(first.day, last)))
    return made


# Allocation by a rule


class ShiftInput(Given):
    portfolio: str = WHICH
    calm: Percent = Field(Decimal(95), description="Invested in percent while the market is calm")
    careful: Percent = Field(Decimal(60), description="Invested in percent otherwise")
    index: Symbol | None = Field(None, description="Index to look at; empty for the main one")
    limits: Limits = Field([], description="Limits to keep; empty for the saved ones")
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES


@capability(
    id="portfolio.shift", service=MANAGER, title="Allocation by a rule",
    does="How much to have invested by your own rule on the 200-day average, and a plan to it",
    items=("X-AT-019",), private=True, **FEATURE,
    example={"portfolio": "Main", "calm": 95, "careful": 60},
)  # fmt: skip
def shift(ctx: Context, given: ShiftInput) -> Answer:
    if given.careful > given.calm:
        raise CannotDo("the careful share is above the calm one")
    book = load(ctx, given.portfolio, limits=given.limits)
    name = given.index or INDEX[book.market]
    since = local_day(book.market) - timedelta(2 * AVERAGE)
    bars = corrected(ctx.data.bars(name, since, market=book.market))
    line = bars.frame()["close"]
    average = sma(line, AVERAGE).iloc[-1]
    if not average > 0:
        raise DataGap("too_short", f"{name} has fewer than {AVERAGE} days of prices")
    calm = bool(line.iloc[-1] >= average)
    wanted = given.calm if calm else given.careful
    kept, rule = given.limits or book.limits, Limit(what="all_holdings", most=wanted)
    # The rule is one more limit beside your own. It is a most, so it never buys.
    wish = plans.Wish(limits=(*(x for x in kept if x != rule), rule), goal="least_change")
    in_it = None if not book.total else limits.two(100 - book.percent(book.cash))
    facts = [
        Fact(label="Market by this rule", value="calm" if calm else "careful",
             how="calm: the index closed at or above its 200-day average"),
        Fact(label="Index", value=round(float(line.iloc[-1]), 2)),
        Fact(label="Its 200-day average", value=round(float(average), 2)),
        Fact(label="Wanted invested part", value=wanted, unit="%", how="at most, by your rule"),
        Fact(label="Invested part now", value=in_it, unit="%"),
    ]  # fmt: skip
    made = propose(ctx, book, wish, given.broker, given.rates)
    return made.model_copy(update={
        "facts": [*facts, *made.facts],
        "headline": f"By your rule the market is {facts[0].value}, so at most {wanted}% is "
        f"invested. {made.headline}",
        "notes": ["Nobody tested here whether this rule would have paid. It only follows what you "
                  "entered.",
                  "It is a most: with less invested than that, this rule buys nothing.",
                  *bars.notes, *made.notes],
    })  # fmt: skip


# Risk


class ReduceInput(Given):
    portfolio: str = WHICH
    shares: Others = []
    limits: Limits = Field([], description="Limits to keep; empty for the saved ones")
    broker: Broker | None = BROKER
    rates: TypedRates | None = RATES


@capability(
    id="portfolio.reduce_risk", service=MANAGER, title="Mix with less risk",
    does="Which holdings bring the risk, and another mix with smaller losses in the worst weeks",
    items=("X-AT-025",), private=True, **FEATURE, example={"portfolio": "Main"},
)  # fmt: skip
def reduce_risk(ctx: Context, given: ReduceInput) -> Answer:
    book = load(ctx, given.portfolio, given.shares, given.limits)
    now = ctx.call("risk.moves", holdings=priced_holdings(book), index=INDEX[book.market],
                   market=book.market)  # fmt: skip
    wish = plans.Wish(limits=tuple(given.limits or book.limits), targets=book.targets,
                      goal="lowest_risk")  # fmt: skip
    made = propose(ctx, book, wish, given.broker, given.rates)
    then = (made.data.get("tested") or [{}])[0].get("moves", {})
    before, after = now.data["volatility"], then.get("volatility")
    money = MONEY[book.market]
    where = next(t for t in now.tables if t.title == "Where the risk comes from")
    facts = [Fact(label="Loss on a bad day now", value=limits.two(now.data["var"]), unit=money,
                  how="reached or passed on the worst days of the past year"),
             Fact(label="Loss on a bad day with the plan", unit=money,
                  value=None if then.get("var") is None else limits.two(then["var"])),
             Fact(label="Volatility now", value=round(100 * before, 2), unit="%"),
             Fact(label="Volatility with the plan", unit="%",
                  value=None if after is None else round(100 * after, 2),
                  how="of the shares alone, without the cash")]  # fmt: skip
    return made.model_copy(update={
        "facts": [*facts, *made.facts], "tables": [where, *made.tables],
        "notes": ["A calm past is no promise. The mix that was calmest is chosen with hindsight, "
                  "so its real risk is usually higher than shown.",
                  *(["This plan makes the worst weeks smaller. The usual ups and downs do not get "
                     "smaller with it."] if after and after > before else []), *made.notes],
    })  # fmt: skip
