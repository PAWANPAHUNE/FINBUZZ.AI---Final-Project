"""The market as an account sees it: of a past evening in a replay, of the last close otherwise."""

from __future__ import annotations

from datetime import timedelta

from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.quant.practice import orders
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.practice import shown
from finbuzz.services.practice.account import ACCOUNT, Records, chosen
from finbuzz.services.practice.evening import stand
from finbuzz.services.practice.next_day import give_ups
from finbuzz.services.practice.shown import ABOUT, number
from finbuzz.services.risk.common import INDEX, MONEY
from finbuzz.services.theses.store import Symbol
from finbuzz.services.words import grouped, many, show

MONTH, AVERAGE = 21, 50
"""Market days."""
CALENDAR = 1.6
"""Calendar days for a market day, with some to spare for holidays."""


class LookInput(Given):
    account: str = ACCOUNT
    symbol: Symbol | None = Field(
        None, description="A share, to see its prices day by day. Left out, the market as a whole"
    )
    days: int = Field(120, ge=20, le=750, description="Market days on the chart")


@capability(
    id="practice.look", title="Look at the market of a practice account",
    does="Shows the index and its shares, or one share day by day with your trades on it. In a "
         "replay nothing of it is later than its evening",
    items=("X-EM-3",), example={"account": "Main", "symbol": "INFY"}, **ABOUT,
)  # fmt: skip
def look(ctx: Context, given: LookInput) -> Answer:
    with ctx.space() as conn:
        at = stand(conn, chosen(conn, given.account))
    ctx.own("your practice account")
    with at.evening(ctx):
        made = _share(ctx, at.account, given) if given.symbol else _market(ctx, at.account, given)
        if at.held and not at.held.is_hidden:
            made = made.model_copy(update={"notes": [shown.LEVEL, *made.notes]})
        return at.marked(made)


def _changed(rows: list, back: int) -> float | None:
    """In percent, over so many trading days."""
    if len(rows) <= back or not rows[-1 - back].close:
        return None
    return round(100 * (rows[-1].close / rows[-1 - back].close - 1), 2)


def _price(value: float) -> float:
    return round(value, 2 if value >= 1 else 4)


# The market as a whole


def _market(ctx: Context, account: dict, given: LookInput) -> Answer:
    market = account["market"]
    index, day = INDEX[market], saving.local_day(market)
    since = day - timedelta(given.days * CALENDAR)
    line = ctx.data.bars(index, since, market=market)
    rows, last = list(line.rows)[-given.days :], line.last.day

    def look() -> dict:
        try:
            members = ctx.data.members(index)
        except DataGap as gap:
            return {"rows": [], "without": 0, "why": gap.reason.rstrip(".")}
        names = {i.symbol: i.name for i in members}
        found, gaps = ctx.data.many_bars(
            sorted(names), day - timedelta(MONTH * CALENDAR + 7), market=market
        )
        there = [[s, names[s], _price(b.last.close), _changed(list(b.rows), 1),
                  _changed(list(b.rows), MONTH)]
                 for s, b in found.items() if b.last.day == last]  # fmt: skip
        there.sort(key=lambda r: (r[3] is None, -(r[3] or 0), r[0]))
        return {"rows": there, "without": len(names) - len(there), "why": ""}

    shares = ctx.step("shares of the index", look)
    today, month = _changed(rows, 1), _changed(rows, MONTH)
    moves = [r[3] for r in shares["rows"] if r[3] is not None]
    notes = []
    if shares["why"]:
        notes.append(f"Which shares were in {index} is not known: {shares['why']}.")
    if shares["without"]:
        notes.append(f"{many(shares['without'], 'share')} of the index had no price on that day.")
    return Answer(
        headline=f"{_moved(index, today)} on {shown.on(last)}"
                 + (f", and {sum(m > 0 for m in moves)} of {len(moves)} of its shares rose."
                    if moves else "."),
        facts=[f for f in (
            Fact(label="Index", value=_price(line.last.close), how="its last close"),
            Fact(label="Index that day", value=today, unit="%"),
            Fact(label="Index in a month", value=month, unit="%", how=f"{MONTH} market days"),
            Fact(label="Shares that rose", value=sum(m > 0 for m in moves)) if moves else None,
            Fact(label="Shares that fell", value=sum(m < 0 for m in moves)) if moves else None,
        ) if f],
        charts=[Chart(title="The index", x=[r.day for r in rows],
                      series={"The index": [_price(r.close) for r in rows]})],
        tables=[Table(title="Its shares", rows=shares["rows"],
                      columns=["Symbol", "Name", "Last close", "That day", "In a month"],
                      units=["", "", MONEY[market], "%", "%"])] if shares["rows"] else [],
        notes=notes,
        data={"index": index, "day": last, "shares": [[r[0], r[1]] for r in shares["rows"]]},
        as_of=last, market=market,
    )  # fmt: skip


def _moved(name: str, change: float | None) -> str:
    if change is None:
        return f"{name} has a price"
    if change == 0:
        return f"{name} stood still"
    return f"{name} {'rose' if change > 0 else 'fell'} {abs(change):g}%"


# One share


def _share(ctx: Context, account: dict, given: LookInput) -> Answer:
    market, money = account["market"], MONEY[account["market"]]
    since = saving.local_day(market) - timedelta((given.days + AVERAGE) * CALENDAR)
    try:
        bars = ctx.data.bars(given.symbol, since, market=market)
    except DataGap as gap:
        raise CannotDo(gap.reason.rstrip("."), gap.reason_code, "missing") from None
    every = list(bars.rows)
    rows, last = every[-given.days :], every[-1]
    with ctx.space() as conn:
        held = Records(conn, account)
        limits = give_ups(conn, account["id"])
        shown.sources(ctx, conn, account["id"])
    position = held.book.held.get(given.symbol)
    average = _average([r.close for r in every])[-given.days :]
    today = _changed(every, 1)
    return Answer(
        headline=f"{_moved(given.symbol, today)} to {show(_price(last.close), money)} on "
                 f"{shown.on(last.day)}.",
        facts=[f for f in (
            Fact(label="Last close", value=_price(last.close), unit=money),
            Fact(label="That day", value=today, unit="%"),
            Fact(label="In a month", value=_changed(every, MONTH), unit="%",
                 how=f"{MONTH} market days"),
            Fact(label="Highest on the chart", value=_price(max(r.high for r in rows)), unit=money),
            Fact(label="Lowest on the chart", value=_price(min(r.low for r in rows)), unit=money),
            Fact(label="Shares you hold", value=position.quantity) if position else None,
            Fact(label="Paid for one", value=round(number(position.price), 2), unit=money)
            if position else None,
        ) if f],
        charts=[Chart(
            title="Day by day", kind="candles", unit=money, x=[r.day for r in rows],
            series={
                **{n: [_price(getattr(r, n)) for r in rows]
                   for n in ("open", "high", "low", "close")},
                "volume": [round(r.volume) for r in rows],
                **({f"{AVERAGE}-day average": average} if any(average) else {}),
            },
            marks=_marks(held, given.symbol, bars, rows[0].day, limits),
        )],
        notes=[n for n in (*bars.notes, "" if bars.adjusted else
               "These prices are not corrected for splits.") if n],
        data={"symbol": given.symbol, "day": last.day, "close": _price(last.close),
              "held": position.quantity if position else 0},
        as_of=last.day, market=market,
    )  # fmt: skip


def _average(closes: list[float]) -> list[float | None]:
    made: list[float | None] = []
    for n in range(1, len(closes) + 1):
        some = closes[max(0, n - AVERAGE) : n]
        made.append(_price(sum(some) / AVERAGE) if len(some) == AVERAGE else None)
    return made


def _marks(held: Records, symbol: str, bars: Bars, first: object, limits: dict) -> list[dict]:
    """What is the person's own: trades, orders that wait, the price at which to give up."""
    closes, marks = {r.day: r.close for r in bars.rows}, []
    for fill in reversed(held.fills):
        if fill["symbol"] != symbol or fill["day"] not in closes or fill["day"] < first:
            continue
        # The chart is in shares of the evening, the fill in those of its day.
        by = closes[fill["day"]] / float(fill["about"]["close"])
        what = "bought" if fill["side"] == "buy" else "sold"
        marks.append({"x": fill["day"], "y": round(float(fill["price"]) * by, 2), "yours": True,
                      "label": f"{what} {grouped(fill['quantity'], 0)}"})  # fmt: skip
    for order in held.orders:
        price = order["limit_price"] or order["stop_price"]
        if order["symbol"] == symbol and order["state"] in orders.OPEN and price:
            marks.append({"y": float(price), "yours": True,
                          "label": f"your {order['kind']} order to {order['side']}"})  # fmt: skip
    if symbol in held.book.held and symbol in limits:
        marks.append({"y": round(float(limits[symbol]), 2), "yours": True,
                      "label": "you give up here"})  # fmt: skip
    return marks


# All accounts


class ListInput(Given):
    ended: bool = Field(True, description="Also replays that have ended")


@capability(
    id="practice.accounts", title="Your practice accounts",
    does="Lists every practice account with its kind, its last evening and what it is worth",
    items=("X-EM-3",), example={}, **ABOUT,
)  # fmt: skip
def every(ctx: Context, given: ListInput) -> Answer:
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT a.id, a.name, a.kind, a.market, a.opening_cash, a.is_closed, r.is_hidden, "
            "d.day, COALESCE(d.value, a.opening_cash) AS value, a.made_from, "
            "r.made_from AS made_from_replay, d.made_from AS made_from_day "
            "FROM practice_accounts a "
            "LEFT JOIN practice_replays r ON r.account_id = a.id LEFT JOIN LATERAL (SELECT day, "
            "value, made_from FROM practice_days WHERE account_id = a.id ORDER BY day DESC "
            "LIMIT 1) d ON true "
            "WHERE NOT a.is_closed OR (%s AND a.kind = 'replay') ORDER BY a.at DESC",
            (given.ended,),
        ).fetchall()  # fmt: skip
    ctx.own("your practice accounts")
    kinds = {"own": "present", "forward": "a strategy", "contest": "contest", "replay": "replay"}
    return Answer(
        headline=f"You have {many(len(rows), 'practice account')}." if rows else
                 "You have no practice account yet.",
        tables=[Table(
            title="Accounts", columns=["Name", "Kind", "Last evening", "Worth", "Ended"],
            rows=[[r["name"], f"hidden {kinds[r['kind']]}" if r["is_hidden"] else kinds[r["kind"]],
                   r["day"], show(r["value"], MONEY[r["market"]]), r["is_closed"]] for r in rows],
        )] if rows else [],
        data={"accounts": [
            {"id": r["id"], "name": r["name"], "kind": r["kind"], "market": r["market"],
             "day": r["day"], "value": r["value"], "opening_cash": r["opening_cash"],
             "is_hidden": bool(r["is_hidden"]), "has_ended": r["is_closed"]} for r in rows
        ]},
    )  # fmt: skip
