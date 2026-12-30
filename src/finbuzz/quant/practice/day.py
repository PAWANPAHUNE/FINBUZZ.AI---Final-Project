"""One market day of a practice account, in one transaction: all of it is saved or nothing.

In this order, as `quant.engine.work_day` does it for a test:
1. When orders are stopped, or were stopped at any time after an order was placed, that order is
   cancelled. So no order is filled after a stop, also when orders were allowed again.
2. Dividends for the shares held the evening before, then splits and bonuses. Orders for a share
   that is split lapse: their numbers and prices are in old shares.
3. Sales: what happens at the opening, then stops, then limits. Never more than is held.
4. Purchases, in the order in which they were placed, as far as the usable money reaches.
5. Orders whose last day this was lapse. The account is valued at the closes.

A finished day is never worked again, so a price that its source changes later changes nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from finbuzz.data.contracts import BESIDE
from finbuzz.finance import sizing
from finbuzz.finance.money import exact, paise
from finbuzz.quant import costs, fills, store
from finbuzz.quant.book import NOTHING, as_fraction
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice.account import SHARES_CHANGE, book_cash
from finbuzz.quant.practice.orders import SWITCH, change, waiting
from finbuzz.quant.practice.seen import BANDS, Event, Seen, finished
from finbuzz.quant.spec import Costs
from finbuzz.services.kit import CannotDo, Context
from finbuzz.services.risk import switch
from finbuzz.services.risk.rates import price_step
from finbuzz.services.words import grouped

NEAR = timedelta(5)
"""Two sources, or one that corrected itself, may name days so far apart for one event."""
WHY = {
    "locked_upper": "the share stood at its upper price limit all day, so nobody sold",
    "locked_lower": "the share stood at its lower price limit all day, so nobody bought",
    "thin": "at most {percent}% of the shares traded on a day are filled, and there were too few",
    "no_bar": "the share did not trade on {day}",
    "limit_not_reached": "the price did not reach the limit",
    "stop_not_reached": "the price did not reach the stop",
    "no_money": "the money that can be used did not reach",
    "not_held": "the shares were not there any more",
    "split": "the share had a split or bonus on {day}, so the numbers of the order no longer fit",
    "beside": "a part of the share's value went to its holders on {day}, so the prices of the "
    "order no longer fit",
    "end": "the share is not traded any more since {day}",
    "closed": "the market did not open on its day",
}
JUMPED = "the opening was already beyond the stop, so it was filled at the opening"


def missed(conn: psycopg.Connection, account_id: UUID, sessions: Sequence[date]) -> list[date]:
    """The market days of `sessions` that are not finished in this account, oldest first."""
    account = conn.execute(
        "SELECT opened_on, made_from FROM practice_accounts WHERE id = %s", (account_id,)
    ).fetchone()
    done = accounts.last_day(conn, account_id) or date.min
    return sorted(d for d in set(sessions) if d >= account["opened_on"] and d > done)


def needed(conn: psycopg.Connection, account_id: UUID, day: date) -> list[str]:
    """The shares whose prices the days up to `day` need: held, or in an order for one of them."""
    wanted = (o["symbol"] for o in waiting(conn, account_id) if o["first_day"] <= day)
    return sorted({*accounts.held(conn, account_id), *wanted})


def watched(conn: psycopg.Connection, account_id: UUID, day: date) -> list[str]:
    """The same and the shares of open tickets: a split ends a ticket, so it must be seen."""
    tickets = conn.execute(
        "SELECT symbol, made_from FROM practice_tickets WHERE account_id = %s AND from_day <= %s "
        "AND state IN ('waiting', 'asked')", (account_id, day),
    ).fetchall()  # fmt: skip
    return sorted({*needed(conn, account_id, day), *(t["symbol"] for t in tickets)})


def settled(conn: psycopg.Connection, account_id: UUID, day: date) -> dict | None:
    return conn.execute(
        "SELECT * FROM practice_days WHERE account_id = %s AND day = %s", (account_id, day)
    ).fetchone()


def work(ctx: Context, conn: psycopg.Connection, account_id: UUID, day: date, seen: Seen) -> dict:
    """The row of the finished day, with what could not be booked under `told`.

    `seen` is what `seen.read` found before this transaction began. The transaction must be this
    day's own and short: the kill switch is held until it ends.
    """
    switch.orders_allowed(conn)  # Its lock first. Below, the version says which orders it stops.
    account = accounts.locked(conn, account_id)
    if done := settled(conn, account_id, day):
        return {**done, "told": []}
    _fits(conn, account, day, seen)
    return _Day(ctx, conn, account, seen).work()


def _fits(conn: psycopg.Connection, account: dict, day: date, seen: Seen) -> None:
    if (seen.day, seen.market) != (day, account["market"]):
        raise ValueError(f"these are the prices of {seen.day} in {seen.market}, not of {day}")
    if account["is_closed"]:
        raise CannotDo(f"the practice account {account['name']} is closed", "closed")
    if day > finished(account["market"]):
        raise CannotDo(f"the market day of {day:%d %b %Y} is not over yet", "not_over")
    last = accounts.last_day(conn, account["id"])
    if day < account["opened_on"] or (last and day < last):
        raise CannotDo(f"{day:%d %b %Y} lies before what this account has finished", "too_late")
    if strange := set(needed(conn, account["id"], day)) - seen.asked:
        raise CannotDo(
            f"the account changed while the prices were read: {', '.join(sorted(strange))} came "
            "new. Bring it up to date again", "changed",
        )  # fmt: skip


def _not_booked(event: Event) -> str:
    """What happened to a share that is held, and that the account leaves it as it is."""
    on = f"on {event.day:%d %b %Y}"
    if event.kind == "end":
        return (f"{event.symbol} is not traded any more since {event.day:%d %b %Y}. The practice "
                f"account still holds it at its last price, {event.value:f}.")  # fmt: skip
    if event.kind not in BESIDE:
        return f"{event.symbol} had a buyback {on}. The practice account does nothing about it."
    what = {"rights": "a rights issue", "demerger": "a demerger"}.get(
        event.kind, "a change of its price that no source explains")  # fmt: skip
    part = 100 * (1 - 1 / event.value)
    return (f"{event.symbol} had {what} {on}. About {part:.1f}% of its price went to the holders "
            "beside the share. The practice account does not count that, so its value looks lower "
            "than yours would be.")  # fmt: skip


class _Day:
    def __init__(self, ctx: Context, conn: psycopg.Connection, account: dict, seen: Seen) -> None:
        self._ctx, self._conn, self._account, self._seen = ctx, conn, account, seen
        self._id, self._day, self._market = account["id"], seen.day, account["market"]
        self._costs: dict[UUID, Costs] = {}
        self._taken: dict[str, int] = {}
        """Shares of each name that this account already traded today: together they are at most
        the part of the day's volume that one order may have."""
        self._sold: set[str] = set()
        self._told: list[str] = []
        self._fresh: set[str] = set()
        """The splits and dividends that this very day has booked."""
        self._bands: tuple = ()
        if self._market == "IN":
            self._bands = tuple(ctx.data.rule(BANDS, self._day).value)

    def work(self) -> dict:
        self._stop()
        for event in self._seen.events:
            self._happen(event)
        self._book = accounts.book(self._conn, self._id)
        mine = [o for o in waiting(self._conn, self._id) if o["first_day"] <= self._day]
        for one in (o for o in mine if o["last_day"] < self._day):
            self._end(one, "lapsed", one["done"], "closed")
        mine = [o for o in mine if o["last_day"] >= self._day]
        for one in sorted((o for o in mine if o["side"] == "sell"), key=self._moment):
            self._sell(one)
        for one in (o for o in mine if o["side"] == "buy"):
            self._buy(one)
        return self._close()

    # The kill switch

    def _stop(self) -> None:
        stops = self._conn.execute(
            "SELECT version, reason, made_from FROM risk_switch WHERE stopped "
            "ORDER BY version DESC LIMIT 1"
        ).fetchone()
        newest = switch.newest(self._conn)
        for one in waiting(self._conn, self._id):
            under = one["gate"].get(SWITCH, 0)
            if newest is None or (stops and stops["version"] > under):
                why = stops["reason"] if stops else "nobody has allowed orders yet"
                change(self._conn, one["id"], "cancelled", f"all orders were stopped: {why}")

    # Dividends, splits and bonuses

    def _happen(self, event: Event) -> None:
        """Books it once. One that its source named late is booked for its own day, now."""
        on_time = event.day > (accounts.last_day(self._conn, self._id) or date.min)
        if event.kind in (*SHARES_CHANGE, *BESIDE, "end"):
            self._forget_orders(event)
        before = accounts.book(self._conn, self._id, event.day - timedelta(1))
        held = before.held.get(event.symbol)
        if held is None or self._is_known(event):
            return
        if not on_time and self._near(event):
            self._told.append(
                f"A {event.kind} of {event.symbol} on {event.day:%d %b %Y} is named now, close to "
                "another one that is booked with a different value. It may be the same one, so it "
                "is not counted."
            )
            return
        if event.kind != "dividend" and event.kind not in SHARES_CHANGE:
            # Only many files later is it known that a share was gone. Its value stays an old one,
            # so each day says so.
            if on_time or event.kind == "end":
                self._told.append(_not_booked(event))
            return
        try:
            with self._conn.transaction():
                self._book_event(event, held.quantity, held.last)
                self._must_fit()
        except ValueError:
            self._told.append(
                f"A {event.kind} of {event.symbol} on {event.day:%d %b %Y} became known too late: "
                "it does not fit what was booked since then, so it is not counted."
            )
            return
        if not on_time:
            self._told.append(
                f"A {event.kind} of {event.symbol} on {event.day:%d %b %Y} became known only now. "
                "It is booked. The values and dividends of the days between are without it."
            )

    def _forget_orders(self, event: Event) -> None:
        why = WHY["beside" if event.kind in BESIDE else "end" if event.kind == "end" else "split"]
        why = why.format(day=f"{event.day:%d %b %Y}")
        # An order that came after the last trade has nobody to trade with either.
        until = self._day if event.kind == "end" else event.day
        for one in waiting(self._conn, self._id):
            if one["symbol"] == event.symbol and one["first_day"] <= until:
                change(self._conn, one["id"], "lapsed", _part(one["done"], one, why))
        self._conn.execute(
            "UPDATE practice_tickets SET state = 'lapsed', reason = %s WHERE account_id = %s "
            "AND symbol = %s AND state IN ('waiting', 'asked') AND from_day <= %s",
            (why.replace("order", "ticket"), self._id, event.symbol, until),
        )

    def _must_fit(self) -> None:
        """Something that is booked late must leave the money as it was paid."""
        saved, _ = accounts.cash(self._conn, self._id, self._day)
        if accounts.book(self._conn, self._id).cash != saved:
            raise ValueError("the money no longer adds up")

    def _is_known(self, event: Event) -> bool:
        return any(value == event.value for value in self._near(event))

    def _near(self, event: Event) -> list[Decimal]:
        """The values of what earlier days booked of this kind around that day."""
        kinds = [*SHARES_CHANGE] if event.kind in SHARES_CHANGE else [event.kind]
        return [r["value"] for r in self._conn.execute(
            "SELECT key, value, made_from FROM practice_actions WHERE account_id = %s "
            "AND symbol = %s AND kind = ANY(%s) AND ex_day BETWEEN %s AND %s",
            (self._id, event.symbol, kinds, event.day - NEAR, event.day + NEAR),
        ) if r["key"] not in self._fresh]  # fmt: skip

    def _book_event(self, event: Event, shares: int, bought_at: Decimal) -> None:
        key = f"{self._id}:{event.symbol}:{event.kind}:{event.day}:{event.value}"
        new = self._conn.execute(
            "INSERT INTO practice_actions (tenant_id, account_id, symbol, ex_day, kind, value, "
            "key) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, key) DO NOTHING RETURNING id",
            (self._id, event.symbol, event.day, event.kind, event.value, key),
        ).fetchone()
        if new is None:
            return
        self._fresh.add(key)
        about = {"symbol": event.symbol, "ex_day": f"{event.day}", "source": event.source}
        if event.kind == "dividend":
            money, kind = paise(event.value * shares), "dividend"
            about |= {"each": f"{event.value}", "shares": shares}
        else:
            by = as_fraction(float(event.value))
            part = shares * by - int(shares * by)
            last = self._seen.close_before(event.symbol, event.day) or bought_at
            worth = Fraction(last) / by * part
            money, kind = paise(Decimal(worth.numerator) / worth.denominator), "sell"
            about |= {"last_close": f"{last}", "part_of_a_share": f"{float(part):.6f}"}
            if not part:
                return
        book_cash(self._conn, self._id, self._day, kind, money, self._day, f"{key}:paid", **about)

    # Orders

    def _moment(self, order: dict) -> int:
        """0 at the opening, 1 a stop during the day, 2 a limit during the day: when a day reached
        both and nobody knows which came first, the stop counts."""
        bar = self._seen.bars.get(order["symbol"])
        if order["kind"] == "market" or bar is None:
            return 0
        if order["kind"] == "stop":
            return 0 if bar.open <= order["stop_price"] else 1
        return 0 if bar.open >= order["limit_price"] else 2

    def _costs_of(self, order: dict) -> Costs:
        """Of the strategy that placed it, or what the person's broker takes."""
        version = order["version_id"]
        if version is None:
            return Costs.model_validate(order["gate"].get("costs") or {})
        if version not in self._costs:
            self._costs[version] = store.read_version(self._conn, version)[1].costs
        return self._costs[version]

    def _fill(self, order: dict, quantity: int, held: Costs) -> fills.Filled:
        symbol, bar = order["symbol"], self._seen.bars.get(order["symbol"])
        step = Decimal("0.05")
        if bar:
            step, _ = price_step(
                self._ctx, self._market, "delivery", bar.last_close, None, on=self._day
            )
            if used := self._taken.get(symbol, 0):
                gone = used * 100 / exact(held.most_of_volume_percent)
                bar = replace(bar, volume=max(bar.volume - gone, NOTHING))
        wish = fills.Order(
            order["key"],
            symbol,
            order["side"],
            quantity,
            order["kind"],
            order["limit_price"],
            order["stop_price"],
            order["first_day"],
            order["last_day"],
        )
        return fills.fill(
            wish, bar, bands=self._bands, step=step, slippage_bps=held.slippage_bps,
            most_of_volume_percent=held.most_of_volume_percent,
        )  # fmt: skip

    def _sell(self, order: dict) -> None:
        wanted, position = order["quantity"] - order["done"], self._book.held.get(order["symbol"])
        there = min(wanted, position.quantity if position else 0)
        if there == 0:
            self._end(order, "lapsed", order["done"], "not_held")
            return
        found = self._fill(order, there, held := self._costs_of(order))
        if found.quantity:
            self._save(order, found.quantity, found, held)
        got, why = order["done"] + found.quantity, found.why
        if there < wanted and not found.left:
            self._end(order, "lapsed", got, "not_held")
        else:
            self._after(order, got, why, held)

    def _buy(self, order: dict) -> None:
        held = self._costs_of(order)
        found = self._fill(order, order["quantity"] - order["done"], held)
        shares, money, why = found.quantity, self._book.usable(self._day), found.why

        def cost(shares: int) -> Decimal:
            return self._bill(order, found.price, shares, held)[0].total

        if shares and shares * found.price + cost(shares) > money:
            shares, why = sizing.within(max(money, NOTHING), found.price, cost=cost), "no_money"
        if shares:
            self._save(order, shares, found, held)
        self._after(order, order["done"] + shares, why, held)

    def _bill(self, order: dict, price: Decimal, shares: int, held: Costs):
        return costs.bill(
            self._ctx, held, self._market, "delivery", order["side"], price, shares, self._day,
            sold_before=order["symbol"] in self._sold,
        )  # fmt: skip

    def _save(self, order: dict, shares: int, found: fills.Filled, held: Costs) -> None:
        symbol, day, price = order["symbol"], self._day, found.price
        bill, notes = self._bill(order, price, shares, held)
        bar, worth = self._seen.bars[symbol], shares * price
        about = {n: f"{getattr(bar, n)}" for n in ("open", "high", "low", "close", "volume",
                                                   "last_close")}  # fmt: skip
        about |= {"why": found.why, "slippage_bps": held.slippage_bps, "notes": list(notes),
                  "most_of_volume_percent": held.most_of_volume_percent,
                  "source": self._seen.sources[symbol]}  # fmt: skip
        self._conn.execute(
            "INSERT INTO practice_fills (tenant_id, order_id, day, quantity, price, charges, "
            "charges_total, about) VALUES (current_tenant(), %s, %s, %s, %s, %s, %s, %s)",
            (order["id"], day, shares, price, Jsonb({n: f"{v}" for n, v in bill.lines.items()}),
             bill.total, Jsonb(about)),
        )  # fmt: skip
        paid, key = day, f"{order['id']}:{day}"
        if order["side"] == "buy":
            self._book.buy(symbol, shares, price, bill.total, day)
            book_cash(self._conn, self._id, day, "buy", -worth, day, f"{key}:buy")
        else:
            # When the charges eat the whole sale, nothing is left that could arrive later.
            paid = self._seen.paid_on if worth > bill.total else day
            self._book.sell(symbol, shares, price, bill.total, day, paid)
            book_cash(self._conn, self._id, day, "sell", worth, paid, f"{key}:sell")
            self._sold.add(symbol)
        if bill.total:
            book_cash(self._conn, self._id, day, "charge", -bill.total, paid, f"{key}:charge")
        self._taken[symbol] = self._taken.get(symbol, 0) + shares

    def _after(self, order: dict, got: int, why: str, held: Costs) -> None:
        if got == order["quantity"]:
            jumped = JUMPED if why == "gap_through_stop" else ""
            change(self._conn, order["id"], "filled", jumped)
        elif order["last_day"] <= self._day:
            self._end(order, "lapsed", got, why, held)
        else:
            self._end(order, "partly" if got else "open", got, why, held)

    def _end(self, order: dict, state: str, got: int, why: str, held: Costs | None = None) -> None:
        percent = f"{held.most_of_volume_percent:g}" if held else ""
        text = WHY[why].format(day=f"{self._day:%d %b %Y}", percent=percent)
        change(self._conn, order["id"], state, _part(got, order, text))

    # The evening

    def _close(self) -> dict:
        for symbol, held in self._book.held.items():
            bar = self._seen.bars.get(symbol)
            # Without any price from the data its purchase price is the newest one there is.
            close = bar.close if bar else self._seen.last.get(symbol, held.last)
            self._book.see(symbol, close, self._day)
        self._prove()
        row = self._conn.execute(
            "INSERT INTO practice_days (tenant_id, account_id, day, value, cash) "
            "VALUES (current_tenant(), %s, %s, %s, %s) RETURNING *",
            (self._id, self._day, self._book.value(), self._book.cash),
        ).fetchone()
        return {**row, "told": self._told}

    def _prove(self) -> None:
        """What is in the records must be what was worked out. Otherwise nothing is saved."""
        again = accounts.book(self._conn, self._id)
        saved, _ = accounts.cash(self._conn, self._id, self._day)
        shares = [{s: p.quantity for s, p in b.held.items()} for b in (again, self._book)]
        if not saved == again.cash == self._book.cash or shares[0] != shares[1]:
            raise RuntimeError(f"the records of the practice account do not add up on {self._day}")


def _part(got: int, order: dict, why: str) -> str:
    """'40 of 100 were filled. The rest: ...'"""
    if not got:
        return why
    return f"{grouped(got, 0)} of {grouped(order['quantity'], 0)} were filled. The rest: {why}"
