"""Practice accounts: open one, and see its money, shares, orders and what it is worth each day."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Self
from uuid import UUID

import psycopg
from pydantic import Field, model_validator

from finbuzz.data.contracts import DataGap
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import day as days
from finbuzz.quant.practice import orders, seen
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.practice import begin, shown
from finbuzz.services.practice.evening import stand
from finbuzz.services.practice.shown import ABOUT, HOW_FILLED, OLDEST_RULES, VIRTUAL, number
from finbuzz.services.risk import limits as own_limits
from finbuzz.services.risk import switch
from finbuzz.services.risk import words as own_words
from finbuzz.services.risk.common import MARKET, MONEY, Market, Positive
from finbuzz.services.words import many, show

ACCOUNT = Field(
    "", max_length=accounts.LONGEST_NAME,
    description="Name of the practice account. Left out, your only one counts",
    json_schema_extra={"widget": "account", "of": "practice"},
)  # fmt: skip
STOPPED = "Orders are stopped until you allow them on the Stop page"
SPANS = (4, 8, 14)
"""Calendar days looked ahead for the next market days, a few first: the holidays of next year
become known late."""


# What the other files here share


def chosen(conn: psycopg.Connection, name: str, own: bool = False) -> dict:
    """The account of that name or number, or the only one. `own`: one in which you place the
    orders. A replay is only meant without its name when there is nothing else."""
    if name:
        found = accounts.named(conn, name) or _numbered(conn, name)
        if found is None:
            raise CannotDo(f"there is no practice account called {name}. {_there_are(conn)}",
                           "not_found", "missing")  # fmt: skip
        if own and found["kind"] not in accounts.YOURS:
            raise CannotDo(f"in {found['name']} only a strategy places orders", "wrong_account")
        return found
    every = [a for a in accounts.listed(conn) if a["kind"] in accounts.YOURS or not own]
    # Your own one is meant when there are others beside it.
    mine = [a for a in every if a["kind"] == "own"]
    present = [a for a in every if not accounts.is_replay(a)]
    for some in (every, present, mine):
        if len(some) == 1:
            return some[0]
    raise CannotDo(f"say which practice account you mean. {_there_are(conn)}" if every else
                   _there_are(conn), "which_account" if every else "no_account")  # fmt: skip


def _numbered(conn: psycopg.Connection, number: str) -> dict | None:
    try:
        id_ = UUID(number)
    except ValueError:
        return None
    return conn.execute("SELECT * FROM practice_accounts WHERE id = %s", (id_,)).fetchone()


def _there_are(conn: psycopg.Connection) -> str:
    names = [a["name"] for a in accounts.listed(conn)]
    if not names:
        return "You have no practice account yet. The service Open a practice account makes one"
    return f"You have: {', '.join(names)}"


def coming(ctx: Context, market: str, count: int) -> list[date]:
    """The next market days whose opening price nobody knows yet."""
    today, unknown = saving.local_day(market), None
    for span in sorted({*SPANS, count * 2 + SPANS[-1]}):
        try:
            found = ctx.data.trading_days(today, today + timedelta(span), market=market)
        except DataGap as gap:
            unknown = gap
            break
        ahead = [d for d in found if not orders.has_begun(market, d)]
        if len(ahead) >= count:
            return ahead[:count]
    raise CannotDo("the coming market days are not known that far"
                   f"{f': {unknown.reason}' if unknown else ''}. Choose fewer days",
                   "no_holiday_list", "missing")  # fmt: skip


def costs_now(conn: psycopg.Connection, market: str) -> tuple[dict, str]:
    """`quant.spec.Costs` with what your broker takes, and what must be said about it. What you
    said counts from today on, also for the orders of a replay."""
    today = saving.local_day(market, saving.clock(market))
    broker = own_words.read(conn, market, today).broker
    if broker is None:
        return {}, ("What your broker takes is not known, so brokerage counts as zero. Enter it "
                    "once in the service Say it once; it then counts for new orders.")  # fmt: skip
    return {"broker": broker.model_dump(mode="json", exclude_none=True)}, ""


# Open


class OpenInput(Given):
    name: str = Field(
        "", max_length=accounts.LONGEST_NAME,
        description="A name for it, such as Main. A replay may go without",
    )  # fmt: skip
    cash: Positive = Field(
        description="Virtual money at the start, in rupees, or in dollars for the US"
    )
    market: Market = MARKET
    from_day: date | None = Field(
        None, description="A market day of the past, to practise on days that have been, such as "
        "2020-03-02. Left out, it begins today",
    )  # fmt: skip
    surprise: bool = Field(
        False, description="Practise on days that have been, picked by chance. The names and the "
        "time stay hidden until you end it",
    )  # fmt: skip

    @model_validator(mode="after")
    def _fits(self) -> Self:
        if self.from_day and self.surprise:
            raise ValueError("name a day or be surprised, one of the two")
        if not self.name and not self.from_day and not self.surprise:
            raise ValueError("give the account a name, such as Main")
        return self


@capability(
    id="practice.open", title="Open a practice account",
    does="Opens an account with virtual money in which you can practise, from today on or on days "
         "that have been. No real order is ever sent",
    items=("X-EM-3",), writes=True, example={"name": "Main", "cash": 500_000}, **ABOUT,
)  # fmt: skip
def open_one(ctx: Context, given: OpenInput) -> Answer:
    if given.surprise:
        row = begin.save(ctx, begin.by_chance(ctx, given.market), given.name, given.cash)
    elif given.from_day:
        held = begin.named(ctx, given.market, given.from_day)
        row = begin.save(ctx, held, given.name, given.cash)
    else:
        row = saving.save(ctx, "account", lambda conn, key: accounts.open_account(
            conn, key, given.name, given.market, "own", given.cash))  # fmt: skip
    ctx.own("your practice account")
    with ctx.space() as conn:
        allowed = are_allowed(conn)
        has_limits = own_limits.newest(conn, given.market) is not None
        _, no_broker = costs_now(conn, given.market)
        at = stand(conn, accounts.locked(conn, UUID(row["id"])))
    past = at.held is not None
    steps = [
        ("Allow orders. They are stopped until you do it", "risk.allow_orders", not allowed),
        ("Save your risk limits. " + ("Until then the usual ones count" if past else
         "The check before a trade needs them"), "risk.set_limits", not has_limits),
        ("Say what your broker takes for an order", "risk.say_once", bool(no_broker)),
        ("Look at the market of that evening", "practice.look", past),
        ("Place an order", "practice.order", True),
        ("Go to the next market day", "practice.next_day", past),
        ("Bring the account up to date after the next market day", "practice.catch_up", not past),
    ]  # fmt: skip
    has = f"{row['name']} is open with {show(row['opening_cash'], MONEY[given.market])}"
    return at.marked(Answer(
        headline=f"{has} of virtual money.{'' if allowed else f' {STOPPED}.'}",
        facts=[Fact(label="Virtual money", value=row["opening_cash"], unit=MONEY[given.market]),
               Fact(label="Orders are allowed now", value=allowed)],
        tables=[Table(title="What to do next", columns=["What", "Where"],
                      rows=[[what, where] for what, where, is_open in steps if is_open])],
        notes=[VIRTUAL, HOW_FILLED, *([OLDEST_RULES] if past else [])],
        data={"account": row["id"], "name": row["name"], "allowed": allowed},
        market=given.market,
    ))  # fmt: skip


def are_allowed(conn: psycopg.Connection) -> bool:
    """For what is shown. Whoever saves an order asks the switch itself, under its lock."""
    row = switch.newest(conn)
    return row is not None and not row["stopped"]


# See


class AccountInput(Given):
    account: str = ACCOUNT


@capability(
    id="practice.account", title="Practice account",
    does="Shows the money, the shares, the value on each day, and every order with what became "
         "of it", items=("X-EM-3", "X-AT-013", "N-16"), example={"account": "Main"}, **ABOUT,
)  # fmt: skip
def see(ctx: Context, given: AccountInput) -> Answer:
    with ctx.space() as conn:
        at = stand(conn, chosen(conn, given.account))
    with at.evening(ctx):
        return at.marked(_seen(ctx, at.account))


def _seen(ctx: Context, account: dict) -> Answer:
    with ctx.space() as conn:
        held = Records(conn, account)
        shown.sources(ctx, conn, held.account["id"])
    ctx.own("your practice account")
    late, unknown = _late(ctx, held)
    closes, not_priced = last_closes(ctx, held)
    status, reason = ("stale", "not_up_to_date") if late else ("ok", "")
    waits = [o for o in held.orders if o["state"] in orders.OPEN]
    ended = [o for o in held.orders if o["state"] not in orders.OPEN and o["state"] != "filled"]
    return Answer(
        headline=_headline(held, late),
        facts=_facts(held),
        tables=[t for t in (
            _holdings(held, closes), shown.orders("Orders that wait", waits, held.market),
            shown.fills(held.fills, held.market), shown.charges(held.fills, held.market),
            shown.orders("Refused, cancelled or ended", ended, held.market),
            _others(held), _trades(held), shown.tickets(held.tickets, held.market),
        ) if t.rows],
        charts=[_chart(held)] if held.days else [],
        notes=[n for n in (VIRTUAL, _stop_note(held), unknown, not_priced, *_notes(held)) if n],
        data=_data(held, late), status=status, reason_code=reason,
        as_of=held.last_day, market=held.market,
    )  # fmt: skip


class Records:
    """All that the records of one account say, read at once."""

    def __init__(self, conn: psycopg.Connection, account: dict) -> None:
        self.account, self.market = account, account["market"]
        id_, today = account["id"], saving.local_day(self.market)
        self.book = accounts.book(conn, id_)
        self.last_day = accounts.last_day(conn, id_)
        self.cash, self.usable = accounts.cash(conn, id_, today)
        self.allowed = are_allowed(conn)
        self.days = conn.execute(
            "SELECT day, value, cash, made_from FROM practice_days WHERE account_id = %s "
            "ORDER BY day",
            (id_,),
        ).fetchall()
        self.orders = conn.execute(
            f"SELECT o.*, {orders.GOT} FROM practice_orders o "
            "WHERE o.account_id = %s ORDER BY o.placed_at DESC", (id_,),
        ).fetchall()  # fmt: skip
        self.fills = conn.execute(
            "SELECT f.*, o.symbol, o.side, o.made_from AS made_from_order "
            "FROM practice_fills f JOIN practice_orders o "
            "ON o.id = f.order_id WHERE o.account_id = %s ORDER BY f.day DESC, f.id DESC", (id_,),
        ).fetchall()  # fmt: skip
        self.moves = conn.execute(
            "SELECT day, kind, amount, about, made_from FROM practice_cash WHERE account_id = %s "
            "ORDER BY id",
            (id_,),
        ).fetchall()
        self.actions = conn.execute(
            "SELECT symbol, ex_day, kind, value, made_from FROM practice_actions "
            "WHERE account_id = %s AND kind = ANY(%s) ORDER BY ex_day",
            (id_, list(accounts.SHARES_CHANGE)),
        ).fetchall()
        self.tickets = conn.execute(
            "SELECT * FROM practice_tickets WHERE account_id = %s ORDER BY made_at DESC", (id_,)
        ).fetchall()

    def total(self, *kinds: str) -> Decimal:
        return sum((m["amount"] for m in self.moves if m["kind"] in kinds), Decimal(0))

    @property
    def put_in(self) -> Decimal:
        """Money that was given to it and not earned."""
        return self.total("opening", "added", "taken")

    @property
    def value(self) -> Decimal:
        return self.days[-1]["value"] if self.days else self.cash


def _late(ctx: Context, held: Records) -> tuple[int, str]:
    """How many market days are over and not worked yet, and why nobody can say."""
    if held.account["is_closed"]:
        return 0, ""
    until = seen.finished(held.market)
    since = held.last_day or held.account["opened_on"]
    if until <= since and held.last_day:
        return 0, ""

    def count() -> dict:
        try:
            sessions = ctx.data.trading_days(since, max(until, since), market=held.market)
        except DataGap as gap:
            return {"late": 0, "why": f"Nobody can say whether it is up to date: {gap.reason}"}
        over = [d for d in sessions if d <= until]
        with ctx.space() as conn:
            return {"late": len(days.missed(conn, held.account["id"], over)), "why": ""}

    found = ctx.step("days", count)
    return found["late"], found["why"]


def last_closes(ctx: Context, held: Records) -> tuple[dict[str, Decimal], str]:
    """The last close of each share on the last finished day. The value of the day was saved with
    the closes of that evening; when the source gives others now, that is said."""
    if not held.book.held or not held.last_day:
        return {}, ""
    symbols = sorted(held.book.held)
    try:
        found = seen.read(ctx, held.market, symbols, [held.last_day], seen.finished(held.market))
    except (DataGap, CannotDo) as gap:
        return {}, f"What each share is worth is not shown: {gap.reason.rstrip('.')}."
    closes = dict(found[held.last_day].last)
    if len(closes) < len(symbols):
        return closes, ""
    worth = sum(p.quantity * closes[s] for s, p in held.book.held.items())
    if held.days[-1]["cash"] + worth == held.days[-1]["value"]:
        return closes, ""
    return closes, ("The value of the account was saved with the prices of that evening. The "
                    "source gives other prices for that day now, so the shares below do not add "
                    "up to it.")  # fmt: skip


def _headline(held: Records, late: int) -> str:
    money, name = MONEY[held.market], held.account["name"]
    if held.days:
        gone = held.value - held.put_in
        moved = f"{show(abs(gone), money)} {'more' if gone > 0 else 'less'} than at the start"
        moved = moved if gone else "as much as at the start"
        said = (f"{name} was worth {show(held.value, money)} after {shown.on(held.last_day)}, "
                f"{moved}")  # fmt: skip
    else:
        said = f"{name} has {show(held.cash, money)} and no finished market day yet"
    if late:
        said += f". It is not up to date: {many(late, 'market day')} since then "
        said += "is missing" if late == 1 else "are missing"
    return f"{said}."


def _facts(held: Records) -> list[Fact]:
    money, gone = MONEY[held.market], held.value - held.put_in
    return [
        Fact(label="Money and shares", value=number(held.value), unit=money,
             how="at the closes of the last finished day"),
        Fact(label="Change since the start", value=number(gone), unit=money,
             how="after all charges, before income tax"),
        Fact(label="Change since the start in percent",
             value=round(float(100 * gone / held.put_in), 2) if held.put_in else None, unit="%"),
        Fact(label="Money", value=number(held.cash), unit=money),
        Fact(label="Money that can buy today", value=number(held.usable), unit=money,
             how="without sales whose money has not arrived"),
        Fact(label="Charges paid", value=number(-held.total("charge")), unit=money,
             how="brokerage, taxes and fees; slippage is in the prices"),
        Fact(label="Dividends received", value=number(held.total("dividend")), unit=money),
        Fact(label="Finished up to", value=held.last_day),
        Fact(label="Orders are allowed now", value=held.allowed),
    ]  # fmt: skip


def _holdings(held: Records, closes: dict[str, Decimal]) -> Table:
    money, rows = MONEY[held.market], []
    for symbol, p in sorted(held.book.held.items()):
        close = closes.get(symbol)
        gain = p.quantity * (close - p.price) if close is not None else None
        rows.append([symbol, p.quantity, round(number(p.price), 2), number(close),
                     number(p.quantity * close) if close is not None else None,
                     None if gain is None else round(number(gain), 2), p.opened])  # fmt: skip
    return Table(
        title="Shares held", units=["", "", money, money, money, money, ""], rows=rows,
        columns=["Symbol", "Shares", "Paid for one", "Last close", "Worth",
                 "Gain before charges", "Since"],
    )  # fmt: skip


def _others(held: Records) -> Table:
    """Money and shares that came from no order."""
    money = MONEY[held.market]
    rows = [[m["day"], m["about"].get("symbol", ""),
             "Dividend" if m["kind"] == "dividend" else "Part of a share, paid out",
             show(m["amount"], money)]
            for m in held.moves if "symbol" in m["about"]]  # fmt: skip
    rows += [[a["ex_day"], a["symbol"], a["kind"].capitalize(),
              f"{number(a['value']):g} shares for each one"] for a in held.actions]  # fmt: skip
    newest = sorted(rows, key=lambda r: r[0], reverse=True)[: shown.MOST_ROWS]
    return Table(title="Dividends, splits and bonuses", rows=newest,
                 columns=["Day", "Symbol", "What", "How much"])  # fmt: skip


def _trades(held: Records) -> Table:
    money = MONEY[held.market]
    done = held.book.trades[::-1][: shown.MOST_ROWS]
    return Table(
        title="Bought and sold again", units=["", "", money, "", money, "", money],
        columns=["Symbol", "Bought", "Price", "Sold", "Price sold", "Shares", "After charges"],
        rows=[[t.symbol, t.opened.day, round(float(t.opened.price), 2), t.closed.day,
               round(float(t.closed.price), 2), round(float(t.quantity), 6),
               round(float(t.net), 2)] for t in done],
    )  # fmt: skip


def _chart(held: Records) -> Chart:
    return Chart(
        title="Value on each day", unit=MONEY[held.market], x=[d["day"] for d in held.days],
        series={"Money and shares": [number(d["value"]) for d in held.days],
                "Money": [number(d["cash"]) for d in held.days]},
    )  # fmt: skip


def _stop_note(held: Records) -> str:
    return "" if held.allowed else f"{STOPPED}: no new order is taken, and those that wait end."


def _notes(held: Records) -> list[str]:
    said = [HOW_FILLED]
    if any(o["state"] in orders.OPEN and o["side"] == "buy" for o in held.orders):
        said.append("An order that waits sets no money aside. When its day comes it gets as many "
                    "shares as the money that is there then can buy.")  # fmt: skip
    if held.total("dividend"):
        said.append("Dividends count on the ex-day. In life they are paid some weeks later.")
    longest = max(len(held.orders), len(held.fills), len(held.book.trades))
    if longest > shown.MOST_ROWS:
        said.append(f"Each table shows its newest {shown.MOST_ROWS} rows.")
    return said


def _data(held: Records, late: int) -> dict:
    waits = [o for o in held.orders if o["state"] in orders.OPEN]
    return {
        "account": held.account["id"], "name": held.account["name"], "kind": held.account["kind"],
        "cash": held.cash, "usable": held.usable, "value": held.value, "put_in": held.put_in,
        "last_day": held.last_day, "days_missing": late, "allowed": held.allowed,
        "holdings": {s: p.quantity for s, p in sorted(held.book.held.items())},
        "open_orders": [shown.bare(o) for o in waits],
        "days": [[d["day"], d["value"]] for d in held.days],
    }  # fmt: skip
