"""The check before a trade: may I place this order by hand now? It only advises and keeps a log."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

import psycopg
from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk import breaker, losses, room, rules, switch
from finbuzz.services.risk import limits as own_limits
from finbuzz.services.risk.breaker import PRICES_NOW, Assessed, PaperChange
from finbuzz.services.risk.checks import (
    LOOK,
    RANK,
    Exchange,
    Order,
    after_loss,
    at_stop,
    band_notes,
    of_exchange,
    of_idea,
    of_market,
    of_order,
    of_plan,
    of_price,
    of_rules,
    verdict,
)
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market
from finbuzz.services.risk.cost import RATES, US_RATES
from finbuzz.services.risk.elsewhere import Elsewhere, of_portfolio
from finbuzz.services.risk.quotes import (
    BANDS,
    Quote,
    lot_of,
    quote,
    widest_band,
)
from finbuzz.services.risk.rates import (
    Broker,
    Segment,
    TypedRates,
    TypedUsRates,
    price_step,
)
from finbuzz.services.risk.shares import by_share
from finbuzz.services.risk.shocks import REACH
from finbuzz.services.risk.steps import Finding, next_steps
from finbuzz.services.risk.steps import table as steps_table
from finbuzz.services.risk.totals import (
    HeldElsewhere,
    Sum,
)
from finbuzz.services.risk.words import STRICTER, table
from finbuzz.services.saving import local_day
from finbuzz.services.theses import store
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import many

WORDS = {
    "GO": "No check speaks against it. The decision is yours",
    "NO_ACTIONABLE_ORDERS": "There is nothing to order, only shares to watch",
    "REVIEW_REQUIRED": "Look again before you order",
    "NO_GO": "Do not place this order now",
}


DATES_LAST = 7
"""Days after which a saved list of company dates may lack what was announced since. Our choice."""
AHEAD = timedelta(60)
"""In these days some company always has a date."""
FROM_LIST = ("results", "board_meeting")
"""What only the list of company events names. Other files name dividends and bans as well."""
DATE_ONLY = (
    "Stricter than the original skill on purpose: a loss whose time is not known counts until the "
    "end of its day, and then your calm hours begin."
)


class GateInput(Given):
    orders: list[Order] = Field(
        min_length=1, max_length=50, description="What you want to do",
        json_schema_extra={"widget": "cards"},
    )  # fmt: skip
    posture: Literal["NEW_ENTRY_ALLOWED", "REDUCE_ONLY", "CASH_PRIORITY", "not known"] = Field(
        "not known",
        description="Result of the market posture check of today, if you did not say it once today",
    )
    open_change: PaperChange | None = Field(
        None, description="Change of your open positions in money; left out, it comes from the data"
    )
    segment: Segment = Field("delivery", description="Decides which taxes and charges count")
    broker: Broker | None = Field(
        None, description="Your broker's charges. Left out, the plan you said once counts"
    )
    rates: TypedRates | None = RATES
    us_rates: TypedUsRates | None = US_RATES
    only_in_journal: bool | None = Field(
        None,
        description="Yes: you hold none of these shares outside your journal. Left out, "
        "what you said once counts",
    )
    held_elsewhere: Annotated[list[HeldElsewhere], Field(max_length=300)] = Field(
        [], description="Shares you hold that are not in your journal"
    )
    portfolio: str = Field(
        "", max_length=60, json_schema_extra={"widget": "portfolio", "all": True},
        description="Or a saved portfolio with everything you hold outside your journal",
    )  # fmt: skip
    prices_now: PRICES_NOW
    cash: Decimal | None = Field(
        None, ge=0, description="Money that is free for new orders, from your broker's screen. "
        "Left out: the value of your account less your open trades",
    )  # fmt: skip
    not_placed: Annotated[list[Symbol], Field(max_length=50)] = Field(
        [], description="Shares whose order passed this check today, but that you did not place"
    )
    market: Market = MARKET

    @model_validator(mode="after")
    def _from_one_place(self) -> Self:
        if self.held_elsewhere and self.portfolio:
            raise ValueError(
                "type what you hold elsewhere or choose a saved portfolio, one of the two"
            )
        return self


# With the journal, the calendar and the log


def _old_dates(ctx: Context, today: date, market: str) -> list[str]:
    """A list can cover the coming days and still be from before a company named its date."""
    try:
        ahead = ctx.data.events(today, today + AHEAD, market=market)
    except DataGap:
        ahead = []
    named = [e for e in ahead if e.symbol and e.kind in FROM_LIST]
    if not named:
        return ["nobody can say when a list of company dates was last read"]
    read = local_day(market, max(e.source.retrieved_at for e in named))
    if (today - read).days <= DATES_LAST:
        return []
    return [f"the newest list of company dates is from {read:%d %b}, so newer dates may be missing"]


def _events(ctx: Context, symbols: list[str], days: int, market: str) -> dict[str, list[Finding]]:
    """What is due, and what the list does not cover. An empty list alone says nothing."""
    if days == 0:
        return {}
    today = local_day(market)
    try:
        # For all shares: asked for one, the engine also speaks of its old splits and dividends.
        listed = ctx.data.events(today, today + timedelta(days), market=market)
    except DataGap as gap:
        why = f"no event calendar: {gap.reason}"
        return {s: [Finding(LOOK, "Events", why, fix="events")] for s in symbols}
    unsure = (*getattr(listed, "notes", (REACH,)), *_old_dates(ctx, today, market))
    return {
        s: [
            *(Finding(LOOK, "Events", f"{e.title} on {e.day:%d %b}", fix="events") for e in listed
              if e.symbol == s and e.kind != "holiday"),
            *(Finding(LOOK, "Events", why.rstrip("."), fix="events") for why in unsure),
        ]
        for s in symbols
    }  # fmt: skip


@capability(
    id="risk.check_trade", service=SERVICE, title="Check before a trade",
    does="Checks plan, stop, size, loss stop, a recent loss, events and your own rules",
    items=("skill:pre-trade-discipline-gate", "X-AT-058"), writes=True, private=True,
    example={"posture": "NEW_ENTRY_ALLOWED", "only_in_journal": True, "broker": {"flat": 20},
             "orders": [{"symbol": "INFY", "in_plan": True, "entry": 1500, "stop": 1425,
                         "quantity": 60, "planned_risk": 5000}]},
)  # fmt: skip
def check_trade(ctx: Context, given: GateInput) -> Answer:
    """It writes: your answers to your own rules are kept as your word, so a person sends it."""
    typed = breaker.once(given.prices_now)
    made = breaker.assess(ctx, given.market, given.open_change, typed)
    limits, day = made.limits, made.day
    given, used = _with_words(given, made)
    with ctx.space() as conn:
        lost = losses.with_times(conn, given.market, limits.calm_hours)
        ahead = own_limits.event_days(conn, given.market, day)
        held = rules.newest(conn, given.market)
        trades = store.listing(conn, statuses=store.OPEN, market=given.market)
        waiting = store.listing(conn, statuses=store.WAITING, market=given.market)
        ideas = {o.idea: _idea(conn, o.idea) for o in given.orders if o.idea}
        never_set = switch.newest(conn) is None
    shared = of_market(given.posture, made.state, made.asked)
    shared += after_loss(lost, saving.now(given.market), limits.calm_hours)
    orders = [o for o in given.orders if o.action == "order"]
    widest, narrowest = widest_band(ctx, given.market, day)

    def look(symbol: str) -> Quote:
        return quote(ctx, symbol, given.market, day, made.fresh, typed, widest)

    needed = set(made.prices_needed)

    def price(symbol: str) -> Decimal | None:
        """Of an option or a future. Its own close, or the price typed for it."""
        here = look(symbol)
        found = typed.get(symbol) if here.problem else here.last
        needed.update([] if found else [symbol])
        return found

    quotes = {s: look(s) for s in {o.symbol for o in orders}}
    needed |= {q.symbol for q in quotes.values() if q.needs_price}
    events = _events(ctx, [q.symbol for q in quotes.values()], ahead, given.market)
    others = Elsewhere()
    if given.portfolio and orders:
        names = {q.symbol for q in quotes.values()} | set(quotes)
        others = of_portfolio(
            ctx, given.portfolio, given.market, names, {t["symbol"] for t in trades}, day
        )
        # What the person chose is everything else they hold, unless they said that there is more.
        all_ = given.only_in_journal is not False
        given = given.model_copy(update={"held_elsewhere": others.held, "only_in_journal": all_})
    shares, notes = by_share(ctx, given, orders, quotes, trades, price, others.unknown)
    notes += others.notes
    exchange = {q.symbol: _exchange(ctx, given, q) for q in quotes.values()}
    results, every = [], []
    account = room.of_account(ctx, given.market, day, limits, made.at_least, made.realised,
                              trades, given.held_elsewhere, given.cash, typed)  # fmt: skip
    notes += account.notes
    closed = room.since(ctx, given.market, day)
    with ctx.space() as conn:
        room.wait_turn(conn, given.market)
        mine = f"{ctx.run.id}:{ctx.prefix}gate:"
        if ctx.is_practice:
            named = {h.symbol for h in given.held_elsewhere}
            before = room.of_practice(ctx.practised, closed, named)
        else:
            before = room.of_today(conn, given.market, day, closed, mine, given.not_placed, trades)
        earlier = before.waiting
        all_ = account.judge([s for w in shares.values() for s in w.alone.values()], set(shares),
                             before, given.segment, any(o.short for o in orders))  # fmt: skip
        for order in given.orders:
            found, plan, alone = [], None, None
            if order.action == "order":
                here = quotes[order.symbol]
                whole = shares[here.symbol]
                alone = whole.alone[id(order)]
                # Of a practice account they are among what is held elsewhere.
                again = room.together([p.sum for p in earlier if p.symbol == here.symbol
                                       and not ctx.is_practice])  # fmt: skip
                named = [ideas[order.idea]] if order.idea else waiting
                unplanned, plan = of_plan(
                    order, [i for i in named if i and i["symbol"] in (order.symbol, here.symbol)]
                )
                if plan:
                    notes.append(f"{here.symbol}: the written plan is your journal idea of "
                                 f"{plan['made_on']:%d %b %Y}.")  # fmt: skip
                found = [
                    *shared, *unplanned, *of_order(
                        order, limits, whole.total.plus(again),
                        _with(whole.with_, again.value > 0),
                    ),
                    # What is wrong with the order itself says more, so it comes first.
                    *all_,
                    *of_price(order, here, widest, given.segment), *of_rules(order, held),
                    *of_exchange(order, exchange[here.symbol]),
                    *(of_idea(order, here, ideas[order.idea], given.market) if order.idea else []),
                    *events.get(here.symbol, []),
                ]  # fmt: skip
                notes += band_notes(order, here, narrowest, given.market)
            every += found
            results.append(_result(order, found, plan, alone, quotes))
        asked = [r for r in results if r["action"] == "order"]
        decision = (
            max((r["decision"] for r in asked), key=RANK.index) if asked else "NO_ACTIONABLE_ORDERS"
        )
        # Not a saved step: a run that goes on after a stop may give another answer.
        breaker.record(conn, ctx, "gate", given.market, day, decision,
                       {"orders": results, "not_placed": given.not_placed}
                       | ({"practice": True} if ctx.is_practice else {}))  # fmt: skip
    if earlier and not ctx.is_practice:
        notes.append(f"{many(len(earlier), 'order')} passed this check since the market last "
                     f"closed and count as placed: {_names(earlier)}. If you did not place one, "
                     "say so and check again.")  # fmt: skip
    if before.looked:
        notes.append(f"{many(len(before.looked), 'order')} needed a look and do not count as "
                     f"placed: {_names(before.looked)}. If you placed one, enter it in your "
                     "journal first.")  # fmt: skip
    if never_set:
        notes.append("The order switch has never been set, so no program can send an order. It "
                     "does not hold back what you order yourself.")  # fmt: skip
    if given.market == "IN":
        notes.append(BANDS)
    steps = next_steps(every, sorted(needed))
    answer = _answer(
        given, made, decision, results, list(dict.fromkeys(notes)), used, steps, needed
    )
    return answer.model_copy(update={"facts": [*answer.facts, *others.facts]})


def _names(orders: tuple[room.Passed, ...]) -> str:
    return ", ".join(dict.fromkeys(p.symbol for p in orders))


def _with(others: str, earlier: bool) -> str:
    if not earlier:
        return others
    return f"{others} and {room.EARLIER}" if others else f", with {room.EARLIER}"


def _with_words(given: GateInput, made: Assessed) -> tuple[GateInput, tuple[str, ...]]:
    """What was said once fills what is not said now. Of two postures the stricter one counts."""
    words, used = made.words, []
    if words.first_trade and made.empty:
        used.append("first_trade")
    more = {}
    if given.broker is None and words.broker:
        more["broker"] = words.broker
        used.append("broker")
    if given.only_in_journal is None and words.journal_complete:
        more["only_in_journal"] = True
        used.append("journal_complete")
    if words.posture and given.posture not in STRICTER[STRICTER.index(words.posture) :]:
        more["posture"] = words.posture
        used.append("posture")
    return given.model_copy(update=more), tuple(used)


def _exchange(ctx: Context, given: GateInput, here: Quote) -> Exchange:
    """What the exchange asks of any order in this share."""
    step = None
    if here.last is not None:
        step, _ = price_step(ctx, given.market, given.segment, here.last, None)
    return Exchange(given.market, given.segment, step, lot_of(ctx, here, given.segment))


def _idea(conn: psycopg.Connection, idea: UUID) -> dict | None:
    try:
        return store.get(conn, idea)
    except store.NotPossible:
        return None


def _result(
    order: Order, found: list[Finding], plan: dict | None, alone: Sum | None,
    quotes: dict[str, Quote],
) -> dict:  # fmt: skip
    loss, idea = at_stop(order), order.idea or (plan and plan["id"])
    # With a charge missing the sum is too small, so it is not shown.
    known = alone is not None and not alone.unknown and loss is not None
    return {
        "symbol": order.symbol, "action": order.action, "idea": idea and str(idea),
        "share": quotes[order.symbol].symbol if alone else order.symbol, "short": order.short,
        "value": _number(alone.value) if alone else None,
        "loss": _number(loss), "loss_with_charges": _number(alone.risk) if known else None,
        "decision": verdict(found) if order.action == "order" else "NO_ACTIONABLE_ORDERS",
        "findings": [vars(f) for f in dict.fromkeys(found)],
        "answers": [a.model_dump() for a in order.rules],
        "entry": _text(order.entry), "stop": _text(order.stop), "quantity": _text(order.quantity),
        "planned_risk": _text(order.planned_risk), "band": _text(order.band),
    }  # fmt: skip


def _text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _number(value: Decimal | None) -> float | None:
    return None if value is None else round(float(value), 2)


def _answer(
    given: GateInput,
    made: Assessed,
    decision: str,
    results: list[dict],
    notes: list[str],
    used: tuple[str, ...],
    steps: list[dict],
    needed: set[str],
) -> Answer:
    rows = [
        [r["symbol"], f["decision"].replace("_", " "), f["check"], f["why"]]
        for r in results for f in sorted(r["findings"], key=lambda f: -RANK.index(f["decision"]))
    ]  # fmt: skip
    money = MONEY[given.market]
    losses_ = [
        [r["symbol"], r["loss"], r["loss_with_charges"],
         None if r["planned_risk"] is None else float(r["planned_risk"])]
        for r in results if r["loss"] is not None
    ]  # fmt: skip
    return Answer(
        headline=WORDS[decision] + ".",
        facts=[
            Fact(label="Decision", value=decision),
            Fact(label="Loss stop", value=made.state),
            Fact(label="Reasons against it", value=len(rows)),
        ],
        tables=[
            *([steps_table(steps)] if steps else []),
            Table(title="Orders", columns=["Symbol", "Decision"],
                  rows=[[r["symbol"], r["decision"].replace("_", " ")] for r in results]),
            *([Table(title="Loss at the stop", units=["", money, money, money],
                     columns=["Symbol", "Without charges", "With charges", "You planned"],
                     rows=losses_)] if losses_ else []),
            *([Table(title="Why", columns=["Symbol", "Decision", "Check", "Reason"], rows=rows)]
              if rows else []),
            *([table(made.words, used)] if used else []),
        ],
        notes=["This checks discipline, not whether the trade is a good one. Finbuzz does not "
               "place it.", *made.notes, *notes, DATE_ONLY],
        data={"decision": decision, "orders": results, "loss_stop": made.state,
              "next": steps, "prices_needed": sorted(needed)},
        as_of=made.day, market=given.market,
    )  # fmt: skip


class LogInput(Given):
    days: int = Field(30, ge=1, le=3650, description="Look back over this many days")
    market: Market = MARKET


@capability(
    id="risk.check_log", service=SERVICE, title="Log of your checks",
    does="Shows what the check before a trade said each time",
    items=("skill:pre-trade-discipline-gate",), private=True, example={"days": 30},
)  # fmt: skip
def check_log(ctx: Context, given: LogInput) -> Answer:
    start = local_day(given.market) - timedelta(given.days)
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT day, decision, details, made_from FROM risk_checks "
            "WHERE kind = 'gate' AND market = %s AND day >= %s AND NOT details ? 'practice' "
            "ORDER BY id DESC LIMIT 200",
            (given.market, start),
        ).fetchall()
    if not rows:
        raise CannotDo("you have not checked a trade in this time", "no_checks")
    ctx.own("your checks before trades")
    counts = {d: sum(r["decision"] == d for r in rows) for d in RANK}
    return Answer(
        headline=f"{len(rows)} checks, {counts['NO_GO']} of them said no.",
        facts=[Fact(label=d.replace("_", " ").capitalize(), value=n) for d, n in counts.items()],
        tables=[Table(title="Checks", columns=["Day", "Decision", "Symbols"],
                      rows=[[r["day"], r["decision"].replace("_", " "),
                             ", ".join(o["symbol"] for o in r["details"]["orders"])]
                            for r in rows])],
        data={"counts": counts}, market=given.market,
    )  # fmt: skip
