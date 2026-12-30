"""What a practice account did, beside doing nothing clever: every figure is worked out by code."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pandas as pd

from finbuzz.data.contracts import DataGap
from finbuzz.finance import risk
from finbuzz.quant.practice import account as accounts
from finbuzz.quant.practice import replay
from finbuzz.quant.practice.account import SHARES_CHANGE
from finbuzz.quant.practice.past import BEGINS_AT
from finbuzz.services import saving
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.practice import shown
from finbuzz.services.practice.account import ACCOUNT, Records, chosen, last_closes
from finbuzz.services.practice.evening import Stand, stand
from finbuzz.services.practice.next_day import REPLAY, the_replay
from finbuzz.services.practice.shown import ABOUT, OLDEST_RULES, VIRTUAL, number
from finbuzz.services.risk.common import INDEX, MONEY
from finbuzz.services.words import many

SPARE = timedelta(14)
YOURS, THE_INDEX, KEPT = "Your account", "The index", "What you bought first, kept"
COMPARED = (
    "The index is counted by its price alone: its dividends, and what a fund that follows it would "
    "cost, are not in it."
)
KEPT_HOW = (
    "“What you bought first, kept” is your purchases of the first day on which you bought, never "
    "sold, with their dividends, and the rest of the money left lying."
)
HABITS = ("Limits broken", "Time held", "Soon after a loss", "Made larger while falling")


class ReviewInput(Given):
    account: str = ACCOUNT


@capability(
    id="practice.review", title="Review of a practice account",
    does="Compares the account with the index and with keeping what you bought first, and shows "
         "each trade with your reason, the charges, the largest fall and which rules you kept",
    items=("X-EM-3", "X-CV-4"), example={"account": "Main"}, **ABOUT,
)  # fmt: skip
def review(ctx: Context, given: ReviewInput) -> Answer:
    with ctx.space() as conn:
        at = stand(conn, chosen(conn, given.account))
    return _review(ctx, at)


class FinishInput(Given):
    account: str = REPLAY


@capability(
    id="practice.finish", title="End a replay",
    does="Ends a replay for good and shows its review. Of a hidden one it tells which shares and "
         "which time it was",
    items=("X-EM-3",), writes=True, example={"account": "Replay from 02 Mar 2020"}, **ABOUT,
)  # fmt: skip
def finish(ctx: Context, given: FinishInput) -> Answer:
    def find() -> dict:
        with ctx.space() as conn:
            return {"id": the_replay(conn, given.account)["id"]}

    id_ = UUID(ctx.step("replay", find)["id"])

    def close(conn, _: str) -> dict:
        replay.end(conn, id_)
        return {"ended": True}

    saving.save(ctx, "end", close)
    with ctx.space() as conn:
        at = stand(conn, accounts.locked(conn, id_))
    return _review(ctx, at)


def _review(ctx: Context, at: Stand) -> Answer:
    ctx.own("your practice account")
    with at.evening(ctx):
        with ctx.space() as conn:
            held = Records(conn, at.account)
            shown.sources(ctx, conn, held.account["id"])
            rules = conn.execute(
                "SELECT DISTINCT ON (rule_id) rule_id, text, made_from FROM risk_rules "
                "ORDER BY rule_id, version DESC"
            ).fetchall()
        if not held.days:
            raise CannotDo("no market day is finished in this account yet", "no_days", "missing")
        return at.marked(_told(ctx, at, held, {r["rule_id"]: r["text"] for r in rules}))


# Beside what it is compared


@dataclass(frozen=True)
class Line:
    """What the same money would have been worth on each day of the account."""

    values: list[float] = field(default_factory=list)
    why: str = ""
    """Why it cannot be said."""


def _index(ctx: Context, at: Stand, held: Records, days: list[date]) -> Line:
    """From the first evening of a replay on, or from the last close before the account began."""
    name = INDEX[held.market]
    try:
        rows = ctx.data.bars(name, days[0] - SPARE, days[-1], market=held.market).rows
    except DataGap as gap:
        return Line(why=f"The index is not known: {gap.reason.rstrip('.')}.")
    before = [r for r in rows if r.day < days[0] or (at.held and r.day == days[0])]
    if not before:
        return Line(why="The index is not known on the day on which the account began.")
    line = _on(days, {r.day: r.close for r in rows})
    return Line([float(held.put_in) * c / before[-1].close for c in line])


def _on(days: Sequence[date], closes: Mapping[date, float]) -> list[float]:
    """The newest close up to each day."""
    line = pd.Series(closes).sort_index()
    return [float(line[line.index <= day].iloc[-1]) for day in days]


def _kept(ctx: Context, held: Records, days: list[date]) -> Line:
    bought = [f for f in held.fills if f["side"] == "buy"]
    if not bought:
        return Line()
    first = min(f["day"] for f in bought)
    mine = [f for f in bought if f["day"] == first]
    money = held.put_in - sum(f["quantity"] * f["price"] + f["charges_total"] for f in mine)
    total = pd.Series(float(money), index=days)
    names = sorted({f["symbol"] for f in mine})
    found, gaps = ctx.data.many_bars(names, first - SPARE, days[-1], market=held.market)
    for symbol in names:
        if symbol in gaps or not found[symbol].adjusted:
            return Line(why=f"What you bought first cannot be followed: the prices of {symbol} "
                            "are not known, or not corrected for splits.")  # fmt: skip
    for fill in mine:
        closes = {r.day: r.close for r in found[fill["symbol"]].rows}
        if first not in closes:
            return Line(why=f"There is no price of {fill['symbol']} on {shown.on(first)} any more.")
        try:
            acts = ctx.data.actions(fill["symbol"], market=held.market)
        except DataGap as gap:
            return Line(why=f"What you bought first cannot be followed: {gap.reason.rstrip('.')}.")
        # Corrected prices move as a holding does that gets the shares of each split.
        each = float(fill["about"]["close"]) / closes[first]
        after = [d for d in days if d >= first]
        line = [fill["quantity"] * each * c for c in _on(after, closes)]
        for act in acts:
            if act.kind == "dividend" and first < act.ex_day <= days[-1]:
                shares = float(fill["quantity"])
                for split in acts:
                    if split.kind in SHARES_CHANGE and first < split.ex_day <= act.ex_day:
                        shares *= split.value
                line = [v + shares * act.value * (d >= act.ex_day)
                        for v, d in zip(line, after, strict=True)]  # fmt: skip
        total[after] += line
    # Before that day the money lay there.
    total[[d for d in days if d < first]] = float(held.put_in)
    return Line([float(v) for v in total])


def _fall(values: Sequence[float], days: Sequence[date]) -> risk.Drawdown | None:
    line = pd.Series(list(values), index=pd.DatetimeIndex(days))
    return risk.max_drawdown(line) if len(values) > 1 else None


# What is told


def _told(ctx: Context, at: Stand, held: Records, rules: dict[str, str]) -> Answer:
    market, money = held.market, MONEY[held.market]
    days, values = [d["day"] for d in held.days], [float(d["value"]) for d in held.days]
    lines = {THE_INDEX: _index(ctx, at, held, days), KEPT: _kept(ctx, held, days)}
    put_in, charged = float(held.put_in), -held.total("charge")
    compared = {YOURS: values, **{n: line.values for n, line in lines.items() if line.values}}
    rows = [[name, round(v[-1], 2), round(v[-1] - put_in, 2), _percent(v[-1], put_in),
             _depth(v, days)] for name, v in compared.items()]  # fmt: skip
    fall = _fall(values, days)
    closes, unknown = last_closes(ctx, held)
    trades, reasons = _trades(held, closes)
    habits, said = _habits(ctx, held)
    refused = [o for o in held.orders if o["state"] == "refused"]
    traded = sum(f["quantity"] * f["price"] for f in held.fills)
    return Answer(
        headline=_headline(compared, put_in, len(days), at),
        facts=[
            *_truly(at),
            Fact(label="Result", value=round(values[-1] - put_in, 2), unit=money,
                 how="after all charges, before income tax"),
            Fact(label="Result in percent", value=_percent(values[-1], put_in), unit="%"),
            Fact(label="Charges", value=number(charged), unit=money,
                 how="brokerage, taxes and fees; slippage is in the prices"),
            Fact(label="Charges for each 100 traded",
                 value=round(float(100 * charged / traded), 3) if traded else None),
            Fact(label="Largest fall", value=round(-100 * abs(fall.depth), 2) if fall else 0,
                 unit="%", how="from the highest evening before it"),
            *([Fact(label="Largest fall from", value=fall.peak),
               Fact(label="Largest fall until", value=fall.trough)]
              if fall and fall.depth else []),
            Fact(label="Orders the check refused", value=len(refused)),
            Fact(label="Trades with a written reason", value=f"{reasons} of {len(trades)}"),
        ],
        tables=[t for t in (
            Table(title="Beside doing nothing clever", rows=rows,
                  units=["", money, money, "%", "%"],
                  columns=["What", "Worth", "Result", "In percent", "Largest fall"]),
            _hidden(at), _trades_table(trades, money), _rules(held, rules), _looks(held),
            shown.orders("Orders that were refused", refused, market), *habits,
        ) if t.rows],
        charts=[Chart(title="Value on each evening", unit=money, x=days,
                      series={n: [round(x, 2) for x in v] for n, v in compared.items()})],
        notes=[n for n in (VIRTUAL, COMPARED if lines[THE_INDEX].values else lines[THE_INDEX].why,
                           KEPT_HOW if lines[KEPT].values else lines[KEPT].why,
                           *said, unknown, OLDEST_RULES if at.held else "",
                           shown.LEVEL if at.held and not at.held.is_hidden else "") if n],
        data={"put_in": held.put_in, "value": held.value, "days": len(days), "charges": charged,
              "compared": {r[0]: {"worth": r[1], "percent": r[3], "fall": r[4]} for r in rows},
              "is_evidence": False, "account": held.account["id"], "name": held.account["name"]},
        as_of=days[-1], market=market,
    )  # fmt: skip


def _percent(now: float, then: float) -> float:
    return round(100 * (now / then - 1), 2)


def _depth(values: Sequence[float], days: Sequence[date]) -> float:
    fall = _fall(values, days)
    return round(-100 * abs(fall.depth), 2) if fall else 0.0


def _headline(compared: dict[str, list[float]], put_in: float, days: int, at: Stand) -> str:
    def way(name: str) -> str:
        change = _percent(compared[name][-1], put_in)
        return f"{'made' if change >= 0 else 'lost'} {abs(change):g}%"

    said = f"In {many(days - 1 if at.held else days, 'market day')} the account {way(YOURS)}"
    others = [f"{'the index' if n == THE_INDEX else 'keeping what you bought first'} {way(n)}"
              for n in (THE_INDEX, KEPT) if n in compared]  # fmt: skip
    return f"{said}; {' and '.join(others)}." if others else f"{said}."


def _truly(at: Stand) -> list[Fact]:
    """When a hidden replay really was. Only after the end."""
    if not at.is_told:
        return []
    return [Fact(label=label, value=at.held.real(day), how=f"shown as {shown.on(day)}")
            for label, day in (("It really began on", at.held.begins),
                               ("It really ended on", at.day))]  # fmt: skip


def _hidden(at: Stand) -> Table:
    """Which shares they were. Only after the end."""
    if not at.is_told:
        return Table(title="", columns=[], rows=[])
    rows = [[letter, s.symbol, s.name, round(BEGINS_AT / s.factor, 2)]
             for letter, s in at.held.shares.items()]  # fmt: skip
    return Table(title="What was hidden", rows=rows,
                 units=["", "", "", MONEY[at.account["market"]]],
                 columns=["Shown as", "It was", "Name", "Real price on the first evening"],
                 )  # fmt: skip


def _trades(held: Records, worth: dict[str, Decimal]) -> tuple[list[list], int]:
    """Each purchase with what became of it, and how many of them have a written reason."""
    by_id = {o["id"]: o for o in held.orders}
    why: dict[tuple, str] = {}
    for fill in held.fills:
        order = by_id[fill["order_id"]]
        said = order["gate"].get("reason") or (
            "" if order["kind"] == "market" or fill["side"] == "buy" else
            f"your {order['kind']} order")  # fmt: skip
        why.setdefault((fill["symbol"], fill["day"], fill["side"]), said)
    rows = []
    for t in held.book.trades:
        paid = t.quantity * t.opened.price
        rows.append([
            t.symbol, t.opened.day, round(float(t.opened.price), 2), t.closed.day,
            round(float(t.closed.price), 2), round(float(t.quantity), 4), round(float(t.net), 2),
            round(float(100 * t.net / paid), 2), why.get((t.symbol, t.opened.day, "buy"), ""),
            why.get((t.symbol, t.closed.day, "sell"), "")])  # fmt: skip
    for symbol, p in sorted(held.book.held.items()):
        close = worth.get(symbol)
        gain = p.quantity * (close - p.price) if close is not None else None
        rows.append([
            symbol, p.opened, round(float(p.price), 2), "still held",
            close and round(float(close), 2),
            p.quantity, gain and round(float(gain), 2),
            gain and round(float(100 * gain / (p.quantity * p.price)), 2),
            why.get((symbol, p.opened, "buy"), ""), ""])  # fmt: skip
    return rows, sum(bool(r[8]) for r in rows)


def _trades_table(rows: list[list], money: str) -> Table:
    return Table(
        title="Each trade and why", rows=rows[: shown.MOST_ROWS],
        columns=["Symbol", "Bought", "Price", "Sold", "Price sold or now", "Shares",
                 "Result", "In percent", "Why bought", "Why sold"],
        units=["", "", money, "", money, "", money, "%", "", ""],
    )  # fmt: skip


def _rules(held: Records, texts: dict[str, str]) -> Table:
    """The person's own word on each of their rules, as given with each purchase."""
    said: dict[str, Counter] = {}
    for order in held.orders:
        if order["state"] != "refused":
            for one in order["gate"].get("answers", ()):
                said.setdefault(one["rule"], Counter())[one["answer"]] += 1
    return Table(
        title="Your own rules", columns=["Rule", "Kept", "Exception", "Did not apply"],
        rows=[[texts.get(rule, rule), n["followed"], n["exception"], n["not_applicable"]]
              for rule, n in sorted(said.items())],
    )  # fmt: skip


def _looks(held: Records) -> Table:
    rows = [[o["first_day"], o["symbol"], one["check"], one["why"]]
            for o in reversed(held.orders) if o["state"] != "refused"
            for one in o["gate"].get("look", ())]  # fmt: skip
    return Table(title="You went on after another look", rows=rows,
                 columns=["Day", "Symbol", "Check", "Reason"])  # fmt: skip


def _habits(ctx: Context, held: Records) -> tuple[list[Table], list[str]]:
    """The check of trading habits reads the same trades. It has nothing to say before a share was
    sold again."""
    if not held.book.trades:
        return [], []
    lines = ["symbol,trade_date,trade_type,quantity,price,charges"]
    lines += [f"{f['symbol']},{f['day']},{f['side']},{f['quantity']},{f['price']},"
              f"{f['charges_total']}" for f in reversed(held.fills)]  # fmt: skip
    try:
        found = ctx.call("risk.trade_coach", trades="\n".join(lines), market=held.market,
                         account=held.put_in)  # fmt: skip
    except (CannotDo, DataGap) as gap:
        return [], [f"Your habits were not looked at: {gap.reason.rstrip('.')}."]
    ctx.set_aside()
    kept = [t.model_copy(update={"title": f"Habits: {t.title[0].lower()}{t.title[1:]}"})
            for t in found.tables if t.title in HABITS and t.rows]  # fmt: skip
    return kept, [*found.notes] if found.status != "ok" else []
