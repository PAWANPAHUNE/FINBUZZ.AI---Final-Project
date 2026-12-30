"""Place a practice order, after the check before a trade, and take one back."""

from __future__ import annotations

from decimal import ROUND_CEILING, Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

import psycopg
from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.quant import costs
from finbuzz.quant.fills import Order
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import orders
from finbuzz.quant.practice import ticket as tickets
from finbuzz.quant.spec import Costs
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.practice import gate, shown
from finbuzz.services.practice.account import (
    ACCOUNT,
    are_allowed,
    chosen,
    coming,
    costs_now,
)
from finbuzz.services.practice.evening import Stand, stand
from finbuzz.services.practice.shown import ABOUT, HOW_FILLED, VIRTUAL
from finbuzz.services.risk import words as own_words
from finbuzz.services.risk.checks import LOOK, RuleAnswer
from finbuzz.services.risk.checks import Order as Checked
from finbuzz.services.risk.common import MONEY, Positive
from finbuzz.services.risk.rates import price_step
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import show

MOST_SHARES = 1_000_000_000
MOST_DAYS = 60
MOST_WHY = 500
TRADED = ("share", "etf")
WITH_YOURS = (
    "The check counts with your own risk limits and the account size in them, and what the "
    "practice account holds counts as held outside your journal."
)
CATCH_UP = (
    "Bring the account up to date after that day, and the order is filled or you see why not."
)
NEXT_DAY = "Go to the next day: it is filled, or you see why not."
Side = Literal["buy", "sell"]
Kind = Literal["market", "limit", "stop"]


def priced(kind: str, price: Decimal | None) -> None:
    if kind == "market" and price is not None:
        raise ValueError("a market order has no price; choose limit or stop, or leave it out")
    if kind != "market" and price is None:
        raise ValueError(f"a {kind} order needs its price")


class OrderInput(Given):
    symbol: Symbol = Field(description="Exchange symbol of a share or ETF, such as INFY")
    side: Side = Field(description="buy, or sell shares that the account holds")
    quantity: int = Field(gt=0, le=MOST_SHARES, description="Number of shares")
    kind: Kind = Field(
        "market",
        description="market: at the opening. limit: at your price or better. stop: a purchase once "
        "the price rises to yours, or a sale once it falls to yours",
    )
    price: Positive | None = Field(None, description="Your price, for a limit or stop order only")
    give_up: Positive | None = Field(
        None, description="For a purchase: the price at which you would sell with a loss. The "
        "check before a trade needs it. It places no order"
    )  # fmt: skip
    days: int = Field(
        1, ge=1, le=MOST_DAYS, description="On how many market days it may be filled"
    )  # fmt: skip
    price_now: Positive | None = Field(
        None, description="The price now, from your broker's screen. The check asks for it while "
        "the market is open"
    )  # fmt: skip
    in_plan: bool = Field(
        False, description="Tick if this purchase was written down elsewhere before"
    )
    idea: UUID | None = Field(
        None, description="The idea in your journal that it belongs to, if there is one",
        json_schema_extra={"widget": "idea"},
    )  # fmt: skip
    rules: Annotated[list[RuleAnswer], Field(max_length=100)] = Field(
        [], description="Your answer to each of your own rules",
        json_schema_extra={"widget": "rules"},
    )  # fmt: skip
    why: str = Field(
        "", max_length=MOST_WHY, description="Why you want this. The review shows it beside what "
        "came of it. In a replay it is your written plan",
    )  # fmt: skip
    account: str = ACCOUNT

    @model_validator(mode="after")
    def _fits(self) -> Self:
        priced(self.kind, self.price)
        return self


@capability(
    id="practice.order", title="Place a practice order",
    does="Checks a purchase first, asks you when something needs another look, and keeps the order "
         "for the next market day. Nothing is sent to a broker",
    items=("X-EM-3", "X-AT-013", "N-16", "X-WF-09"), writes=True,
    example={"symbol": "INFY", "side": "buy", "quantity": 10, "give_up": 1425}, **ABOUT,
)  # fmt: skip
def place(ctx: Context, given: OrderInput) -> Answer:
    # Fixed before anything is read, so a run that starts again finds its own order.
    key = f"{ctx.run.id}:{ctx.prefix}{ctx._calls}:order"
    with ctx.space() as conn:
        kept = orders.by_key(conn, key)
        account = chosen(conn, given.account, own=True) if kept is None else accounts.locked(
            conn, kept["account_id"])  # fmt: skip
        at = stand(conn, account)
        cost, no_broker = costs_now(conn, account["market"])
        mine = gate.yours(conn, account["market"], cost.get("broker")) if at.held else None
    if at.held and given.idea:
        raise CannotDo("an idea of your journal is of today, and this is a replay. Write your "
                       "reason under Why", "not_in_replay")  # fmt: skip
    ctx.own("your practice account")
    with at.evening(ctx):
        return at.marked(_place(ctx, given, key, at, mine, cost, no_broker, kept))


def _place(ctx: Context, given: OrderInput, key: str, at: Stand, mine: gate.Yours | None,
           cost: dict, no_broker: str, kept: dict | None) -> Answer:  # fmt: skip
    account = at.account
    if kept:
        shown.of(ctx, [kept["gate"]])
    else:
        with ctx.space() as conn:
            allowed = are_allowed(conn)
            held = accounts.held(conn, account["id"])
        kept = _new(ctx, given, key, account, held, cost, allowed, mine)
    if kept["state"] == "refused":
        raise CannotDo(f"the order was not placed: {kept['reason']}.{_what_now(kept)}", "refused")
    return _placed(kept, account, no_broker if not kept["gate"]["costs"] else "")


def _new(ctx: Context, given: OrderInput, key: str, account: dict, held: dict[str, Decimal],
         cost: dict, allowed: bool, mine: gate.Yours | None) -> dict:  # fmt: skip
    market = account["market"]
    symbol = _symbol(ctx, given, market, held)
    if given.price is not None:
        on_step(ctx, market, given.price)
    found = {"decision": orders.UNCHECKED}
    # Without the switch it is refused anyway, and a sale opens no new risk. So nobody is asked.
    if given.side == "buy" and allowed:
        found = _checked(ctx, given, account, symbol, held, Costs.model_validate(cost), mine)
    known = [s for s in ctx.sources.values() if s.licence_id != "own"]
    found |= {"costs": cost, "sources": [s.model_dump() for s in known], "reason": given.why}
    first, *more = coming(ctx, market, given.days)
    wanted = Order(
        key, symbol, given.side, given.quantity, given.kind,
        given.price if given.kind == "limit" else None,
        given.price if given.kind == "stop" else None, first, more[-1] if more else first,
    )  # fmt: skip
    with ctx.space() as conn:
        return orders.place(conn, account["id"], wanted, segment="delivery", gate=found)


def _symbol(ctx: Context, given: OrderInput, market: str, held: dict[str, Decimal]) -> str:
    """The name under which the account keeps this share. One that was renamed since stays under
    its old name there, or it would be two holdings."""
    if given.side == "sell" and given.symbol in held:
        return given.symbol
    return ctx.step("share", lambda: {"name": name_of(ctx, given.symbol, market, held)})["name"]


def name_of(ctx: Context, symbol: str, market: str, held: dict[str, Decimal]) -> str:
    try:
        known = ctx.data.instrument(symbol, market)
    except DataGap:
        raise CannotDo(f"no share called {symbol} is known. Look up its exchange symbol",
                       "unknown_symbol", "missing") from None  # fmt: skip
    if known.kind not in TRADED:
        raise CannotDo(f"{symbol} is no share or ETF, and only these can be practised",
                       "wrong_kind")  # fmt: skip
    for old in held:
        if old == known.symbol:
            break
        try:
            if ctx.data.instrument(old, market).symbol == known.symbol:
                return old
        except DataGap:
            continue
    return known.symbol


def on_step(ctx: Context, market: str, price: Decimal) -> None:
    step, _ = price_step(ctx, market, "delivery", price, None, on=saving.local_day(market))
    if price % step:
        raise CannotDo(f"the exchange takes no price of {price:f}: it must lie on steps of "
                       f"{step:f}", "price_step")  # fmt: skip


# The check before a trade


def _checked(ctx: Context, given: OrderInput, account: dict, symbol: str,
             held: dict[str, Decimal], cost: Costs, mine: gate.Yours | None) -> dict:  # fmt: skip
    """What the check says. When something needs another look a person is asked, and after a yes it
    is checked again: the yes may come two days later."""

    def check() -> dict:
        return _verdict(ctx, given, account, symbol, held, cost, mine)

    found = ctx.step("check", check)
    if found["decision"] == orders.NO or not (found["look"] or found["short"]):
        return found

    def look(other: Context) -> tuple[dict[str, str], str]:
        for source in ctx.sources.values():
            other.source(source)
        whys: dict[str, list[str]] = {}
        for one in found["look"]:
            whys.setdefault(one["check"], []).append(one["why"])
        doubts = {f"The check before a trade wants another look at: {check}":
                  f"{check}: {'; '.join(why)}" for check, why in whys.items()}  # fmt: skip
        if found["short"]:
            doubts["The money of the account does not reach for all of it"] = found["short"]
        return doubts, ""

    saving.ask_first(ctx, "practice order", look)
    again = ctx.step("check again", check)
    # The yes covers the words that were shown, and nothing that came after them.
    new = [one for one in _doubts(again) if one not in _doubts(found)]
    if again["decision"] != orders.NO and new:
        raise CannotDo(f"something changed after you were asked: {new[0]}. Place the order again",
                       "changed")  # fmt: skip
    return again


def _doubts(found: dict) -> list[str]:
    said = [f"{d['check']}: {d['why']}" for d in found["look"]]
    return [*said, found["short"]] if found["short"] else said


def _verdict(ctx: Context, given: OrderInput, account: dict, symbol: str,
             held: dict[str, Decimal], cost: Costs, mine: gate.Yours | None) -> dict:  # fmt: skip
    market = account["market"]
    entry = _entry(ctx, given, market, symbol)
    with ctx.space() as conn:
        there = _held_already(conn, account["id"], symbol, held, entry)
        ctx.practised = orders.bought(conn, account["id"])
    judge = _of_today if mine is None else _of_then
    said = judge(ctx, given, account, symbol, there, entry, mine)
    by = {what: [f for f in said["findings"] if f["decision"] == what]
          for what in (LOOK, orders.NO)}  # fmt: skip
    return {
        "decision": said["decision"], "look": by[LOOK], "give_up": given.give_up,
        "why": [f"{f['check']}: {f['why']}" for f in by[orders.NO]],
        "next": [s["do"] for s in said["next"]], "answers": said["answers"],
        "notes": said["notes"], "short": _short(ctx, given, account, entry, cost), "entry": entry,
        "loss": said["loss"],
    }  # fmt: skip


def _of_then(ctx: Context, given: OrderInput, account: dict, symbol: str, there: list[dict],
             entry: Decimal, mine: gate.Yours) -> dict:  # fmt: skip
    """In a replay the same rules look at the replay, and at nothing of the present."""
    with ctx.space() as conn:
        past = gate.read(conn, account)
    order = Checked(symbol=symbol, entry=entry, stop=given.give_up, quantity=given.quantity,
                    in_plan=given.in_plan or bool(given.why), rules=given.rules)  # fmt: skip
    return gate.verdict(ctx, account, order, there, mine, past)


def _of_today(ctx: Context, given: OrderInput, account: dict, symbol: str, there: list[dict],
              entry: Decimal, _: None) -> dict:  # fmt: skip
    market = account["market"]
    with ctx.space() as conn:
        words = own_words.read(conn, market, saving.local_day(market))
    said = ctx.call(
        "risk.check_trade", market=market, held_elsewhere=there,
        orders=[{"symbol": symbol, "in_plan": given.in_plan, "entry": entry,
                 "stop": given.give_up, "quantity": given.quantity, "idea": given.idea,
                 "rules": given.rules}],
        prices_now=[{"symbol": symbol, "price": given.price_now}] if given.price_now else [],
    )  # fmt: skip
    [one] = said.data["orders"]
    findings, decision = [*one["findings"]], said.data["decision"]
    if there and not words.journal_complete:
        # The check asks this only while nothing at all is named as held outside the journal.
        findings.append(
            {
                "decision": LOOK,
                "check": "Size and risk",
                "why": "you did not say "
                f"whether you hold {symbol} outside your journal and this account",
            }
        )
        decision = LOOK if decision == "GO" else decision
    return {"decision": decision, "findings": findings, "next": said.data["next"],
            "answers": one["answers"], "notes": [WITH_YOURS],
            "loss": one["loss_with_charges"] or one["loss"]}  # fmt: skip


def _entry(ctx: Context, given: OrderInput, market: str, symbol: str) -> Decimal:
    """What one share will cost, as far as anybody knows today."""
    if given.price is not None:
        return given.price
    last = given.price_now
    if last is None:
        since = saving.local_day(market) - shown.RECENT
        last = Decimal(f"{ctx.data.bars(symbol, since, market=market, adjusted=False).last.close}")
    step, _ = price_step(ctx, market, "delivery", last, None, on=saving.local_day(market))
    return (last / step).to_integral_value(ROUND_CEILING) * step


def _held_already(conn: psycopg.Connection, account_id: UUID, symbol: str,
                  held: dict[str, Decimal], entry: Decimal) -> list[dict]:  # fmt: skip
    """What the account has of this share, and what waits to be bought, counts with the new order.
    The stop of shares is a stop order that covers all of them."""
    waits = [o for o in orders.waiting(conn, account_id) if o["symbol"] == symbol]
    mine = [
        {"symbol": symbol, "quantity": o["quantity"] - o["done"],
         # One that a ticket placed was not checked, so it counts at the price of the new order.
         "average_cost": o["gate"].get("entry") or entry, "stop": o["gate"].get("give_up")}
        for o in waits if o["side"] == "buy"
    ]  # fmt: skip
    if symbol not in held:
        return mine
    position = accounts.book(conn, account_id).held[symbol]
    stops = [o["stop_price"] for o in waits if o["side"] == "sell" and o["kind"] == "stop"
             and o["quantity"] - o["done"] >= position.quantity]  # fmt: skip
    return [{"symbol": symbol, "quantity": position.quantity, "average_cost": position.price,
             "stop": max(stops, default=None)}, *mine]  # fmt: skip


def _short(ctx: Context, given: OrderInput, account: dict, entry: Decimal, cost: Costs) -> str:
    """Says so when the money that is there does not reach. It may, when a sale comes first."""
    market = account["market"]
    first, *_ = coming(ctx, market, 1)
    with ctx.space() as conn:
        _, usable = accounts.cash(conn, account["id"], first)
        others = sum((o["quantity"] - o["done"]) * Decimal(o["gate"]["entry"])
                     for o in orders.waiting(conn, account["id"])
                     if o["side"] == "buy" and "entry" in o["gate"])  # fmt: skip
    day = saving.local_day(market)
    bill, _ = costs.bill(ctx, cost, market, "delivery", "buy", entry, given.quantity, day)
    needs = given.quantity * entry + bill.total + others
    if needs <= usable:
        return ""
    both = "The order and your other purchases that wait need" if others else "The order needs"
    return (f"{both} about {show(needs, MONEY[market])} and {account['name']} has "
            f"{show(usable, MONEY[market])} that can be used on {shown.on(first)}, so it may get "
            "fewer shares")  # fmt: skip


# What is told


def _what_now(row: dict) -> str:
    if row["reason"].startswith("all orders are stopped"):
        return " When all is well, allow orders on the Stop page"
    steps = row["gate"].get("next") or []
    return f" What you can do: {' '.join(steps)}".rstrip(".") if steps else ""


def _placed(row: dict, account: dict, no_broker: str) -> Answer:
    market, found = account["market"], row["gate"]
    until = "" if row["last_day"] == row["first_day"] else \
        f" It is good until {shown.on(row['last_day'])}."  # fmt: skip
    looks = [[d["check"], d["why"]] for d in found.get("look", ())]
    checked = {"GO": "nothing speaks against it", LOOK: "you said yes after another look"}
    return Answer(
        headline=f"Your order to {shown.wish(row, market)} waits for the next market day, "
                 f"{shown.on(row['first_day'])}.{until}",
        facts=[
            Fact(label="Number", value=shown.short(row["id"]), how=shown.NAMES_IT),
            Fact(label="Account", value=account["name"]),
            Fact(label="Check before a trade",
                 value=checked.get(found["decision"], "not made, it opens no new risk")),
            Fact(label="First day", value=row["first_day"]),
            Fact(label="Last day", value=row["last_day"]),
        ],
        tables=[Table(title="What you looked at again", columns=["Check", "Reason"], rows=looks)]
        if looks else [],
        notes=[n for n in (
            VIRTUAL, HOW_FILLED,
            NEXT_DAY if accounts.is_replay(account) else CATCH_UP,
            *found.get("notes", ()), no_broker) if n],
        data={"order": shown.bare(row), "account": account["name"]}, market=market,
    )  # fmt: skip


# Take it back


class CancelInput(Given):
    number: str = Field(
        min_length=6, max_length=36, pattern=r"^[0-9a-fA-F-]+$",
        description="Number of the order or ticket, as your practice account shows it",
    )  # fmt: skip


@capability(
    id="practice.cancel", title="Cancel a practice order",
    does="Takes back an order or a ticket that still waits. What is already filled stays",
    items=("X-EM-3",), writes=True, example={"number": "3f2a9c1b"}, **ABOUT,
)  # fmt: skip
def cancel(ctx: Context, given: CancelInput) -> Answer:
    with ctx.space() as conn:
        what, row = _find(conn, given.number.lower())
        at = stand(conn, accounts.locked(conn, row["account_id"]))
    ctx.own("your practice account")
    with at.evening(ctx):
        return at.marked(_cancel(ctx, what, row, at.account["market"]))


def _cancel(ctx: Context, what: str, row: dict, market: str) -> Answer:
    today = saving.local_day(market)
    sessions = ctx.data.trading_days(today - shown.RECENT, today, market=market)
    begun = max((d for d in sessions if orders.has_begun(market, d)), default=None)
    if what == "ticket":
        done = saving.save(ctx, "cancel", lambda conn, key: tickets.cancel(conn, row["id"]))
        rest = ""
    else:
        done = saving.save(ctx, "cancel", lambda conn, key: orders.cancel(conn, row["id"], begun))
        with ctx.space() as conn:
            got = conn.execute(
                f"SELECT {orders.GOT} FROM practice_orders o WHERE o.id = %s", (row["id"],),
            ).fetchone()["done"]  # fmt: skip
        rest = f" {got} of its shares were already filled and stay." if got else ""
    return Answer(
        headline=f"Your {what} to {shown.wish(row, market)} is cancelled.{rest}",
        notes=[VIRTUAL], data={what: {k: v for k, v in done.items() if k != "gate"}}, market=market,
    )  # fmt: skip


def _find(conn: psycopg.Connection, number: str) -> tuple[str, dict]:
    found = [
        (what, row)
        for what, table in (("order", "practice_orders"), ("ticket", "practice_tickets"))
        for row in conn.execute(
            f"SELECT * FROM {table} WHERE starts_with(id::text, %s) LIMIT 2", (number,)
        )
    ]
    if not found:
        raise CannotDo(f"no order or ticket has the number {number}", "not_found", "missing")
    if len(found) > 1:
        raise CannotDo(f"more than one begins with {number}. Enter more of the number", "which_one")
    return found[0]
