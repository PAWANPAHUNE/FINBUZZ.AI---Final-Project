"""How orders, fills and tickets of a practice account are shown. Every word is written by code."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import psycopg

from finbuzz.core.contracts import Rights, SourceRef
from finbuzz.quant import say
from finbuzz.services import saving
from finbuzz.services.kit import Context, Table
from finbuzz.services.risk.common import INDEX, MONEY, RECENT_DAYS
from finbuzz.services.words import grouped, many, show

SERVICE = "Paper Trading & Execution Simulator"
ABOUT = {"service": SERVICE, "private": True, "feature": "private_paper_trading",
         "keeps_rights": True}  # fmt: skip
VIRTUAL = "This is practice with virtual money. Nothing is sent to a broker."
HOW_FILLED = (
    "A market order is filled at the opening price of its day plus 0.05% for slippage. One day "
    "fills at most 5% of the shares that were traded."
)
OLDEST_RULES = (
    "Charges and the days until the money of a sale can buy again follow the rules of their time. "
    "Where the rule book does not reach back so far, the oldest ones in it count."
)
LEVEL = (
    "Until “NSE (earlier years)” is fetched (page Sources), a price of long ago can stand lower "
    "here than it did on that evening: Yahoo corrects old prices for a later bonus, rights issue "
    "or demerger, and does not always name it. The moves in percent and what you gain or lose are "
    "right."
)
"""Yahoo, 12 March 2020: 6 of 47 shares of the index differ from the file of the exchange."""
NAMES_IT = "names it when you cancel it"
MOST_ROWS = 200
RECENT = timedelta(RECENT_DAYS)
SHORT = 8
"""So many signs of a long number are shown, and are enough to name an order."""
STATES = {
    "open": "waits", "partly": "filled in part, the rest waits", "filled": "filled",
    "cancelled": "cancelled", "refused": "refused", "lapsed": "ended without more shares",
    "waiting": "waits for its condition", "asked": "waits for your yes or no",
    "placed": "order placed",
}  # fmt: skip


def on(day: date | str) -> str:
    return f"{date.fromisoformat(day) if isinstance(day, str) else day:%d %b %Y}"


def short(id_: object) -> str:
    return f"{id_}"[:SHORT]


def wish(row: dict, market: str) -> str:
    """'buy 10 INFY at 1,450 or less', from an order or a ticket."""
    text = f"{row['side']} {grouped(row['quantity'], 0)} {row['symbol']}"
    if row["kind"] == "limit":
        better = "less" if row["side"] == "buy" else "more"
        return f"{text} at {show(row['limit_price'], MONEY[market])} or {better}"
    if row["kind"] == "stop":
        moves = "rises" if row["side"] == "buy" else "falls"
        return f"{text} once the price {moves} to {show(row['stop_price'], MONEY[market])}"
    return text


def in_words(condition: str, market: str) -> str:
    return say.rule(condition, {}, {}, INDEX[market])


def number(value: object) -> float | None:
    return None if value is None else float(Decimal(str(value)))


def sources(ctx: Context, conn: psycopg.Connection, account_id: object) -> None:
    """Declares the prices behind the records, also when none is read now: what was filled at
    closed prices is as closed as they are, for a model and for another reader."""
    rows = conn.execute(
        "SELECT f.about FROM practice_fills f JOIN practice_orders o ON o.id = f.order_id "
        "WHERE o.account_id = %(id)s UNION ALL "
        "SELECT about FROM practice_cash WHERE account_id = %(id)s UNION ALL "
        "SELECT gate FROM practice_orders WHERE account_id = %(id)s", {"id": account_id},
    ).fetchall()  # fmt: skip
    # Reading `made_from` is enough: `ctx.space` hears it.
    conn.execute(
        "SELECT jsonb_agg(DISTINCT one) AS made_from FROM ("
        "SELECT made_from FROM practice_accounts WHERE id = %(id)s UNION ALL "
        "SELECT made_from FROM practice_orders WHERE account_id = %(id)s UNION ALL "
        "SELECT f.made_from FROM practice_fills f JOIN practice_orders o ON o.id = f.order_id "
        "WHERE o.account_id = %(id)s UNION ALL "
        "SELECT made_from FROM practice_cash WHERE account_id = %(id)s UNION ALL "
        "SELECT made_from FROM practice_actions WHERE account_id = %(id)s UNION ALL "
        "SELECT made_from FROM practice_days WHERE account_id = %(id)s UNION ALL "
        "SELECT made_from FROM practice_tickets WHERE account_id = %(id)s"
        ") every, jsonb_array_elements(every.made_from) one", {"id": account_id},
    ).fetchone()  # fmt: skip
    of(ctx, (r["about"] for r in rows))
    # The value of a day, and the day on which a condition held, name only the sources that no
    # model may see. For another reader all of them stay closed.
    if conn.execute(
        "SELECT EXISTS (SELECT 1 FROM practice_fills f JOIN practice_orders o ON o.id = f.order_id "
        "WHERE o.account_id = %(id)s) OR EXISTS (SELECT 1 FROM practice_tickets "
        "WHERE account_id = %(id)s AND held_on IS NOT NULL) AS is_priced", {"id": account_id},
    ).fetchone()["is_priced"]:  # fmt: skip
        ctx.source(SourceRef(
            provider="the sources of these days", dataset="closing prices", licence_id="practice",
            retrieved_at=datetime.now(UTC),
            rights=Rights(store=True, display_owner=True, derive=True, paper_trading=True,
                          ai_process=True),
        ))  # fmt: skip


def of(ctx: Context, about: Iterable[dict]) -> None:
    seen: dict[str, dict] = {}
    for one in about:
        for source in (one.get("source"), *one.get("sources", ())):
            if source:
                seen.setdefault(f"{source}", source)
    for source in seen.values():
        ctx.source(SourceRef.model_validate(source))


def bare(order: dict) -> dict:
    """An order for other code, without the check: that one holds prices and is not needed."""
    return saving.readable({k: v for k, v in order.items() if k != "gate"})


# Tables


def orders(title: str, rows: Sequence[dict], market: str) -> Table:
    """`rows`: orders with the shares each already got under `done`."""
    return Table(
        title=title,
        columns=["Number", "Symbol", "Order", "Shares filled", "From", "Until", "State", "Why"],
        rows=[[short(r["id"]), r["symbol"], wish(r, market), r["done"], r["first_day"],
               r["last_day"], STATES[r["state"]], r["reason"]] for r in rows[:MOST_ROWS]],
    )  # fmt: skip


def fills(rows: Sequence[dict], market: str) -> Table:
    money = MONEY[market]
    return Table(
        title="Filled",
        columns=["Day", "Symbol", "Side", "Shares", "Price", "Shares × price", "Charges",
                 "Changes your money by"],
        units=["", "", "", "", money, money, money, money],
        rows=[[r["day"], r["symbol"], r["side"], r["quantity"], number(r["price"]),
               number(_worth(r)), number(r["charges_total"]), number(_moved(r))]
              for r in rows[:MOST_ROWS]],
    )  # fmt: skip


def _worth(fill: dict) -> Decimal:
    return fill["quantity"] * Decimal(str(fill["price"]))


def _moved(fill: dict) -> Decimal:
    worth = _worth(fill)
    charged = Decimal(str(fill["charges_total"]))
    return -worth - charged if fill["side"] == "buy" else worth - charged


def charges(rows: Sequence[dict], market: str) -> Table:
    """Line by line, and only what was taken."""
    return Table(
        title="Charges, line by line", columns=["Day", "Symbol", "Side", "Charge", "Money"],
        units=["", "", "", "", MONEY[market]],
        rows=[[r["day"], r["symbol"], r["side"], name, number(taken)]
              for r in rows for name, taken in r["charges"].items() if number(taken)][:MOST_ROWS],
    )  # fmt: skip


def tickets(rows: Sequence[dict], market: str) -> Table:
    return Table(
        title="Tickets",
        columns=["Number", "Symbol", "When", "Then", "Looked at from", "Until", "Held on", "State",
                 "Why"],
        rows=[[short(r["id"]), r["symbol"], in_words(r["condition"], market), wish(r, market),
               r["from_day"], r["ends_on"] or "you cancel it", r["held_on"], STATES[r["state"]],
               r["reason"]] for r in rows[:MOST_ROWS]],
    )  # fmt: skip


def what_happened(filled: int, others: int) -> str:
    said = [f"{many(filled, 'order')} filled, fully or in part" if filled else "",
            f"{many(others, 'order')} ended without a fill" if others else ""]  # fmt: skip
    return " and ".join(s for s in said if s) or "No order was filled"
