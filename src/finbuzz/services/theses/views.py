"""Capabilities that read the journal, and the look back at a finished trade."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import trades
from finbuzz.services import rights
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.priced import priced
from finbuzz.services.saving import TYPED, local_day, readable
from finbuzz.services.theses import store
from finbuzz.services.theses.changes import AN_ID, ITEMS, MONEY, OneIdea, market_of, saved
from finbuzz.services.words import many, show

ABOUT = {"service": "Trade Journal & Coach", "items": ITEMS, "private": True}
FEW = 20


class Wanted(Given):
    show: Literal["open", "waiting", "over", "all"] = Field(
        "all", description="open: held now. waiting: not bought yet. over: finished or dropped"
    )
    symbol: str = Field("", max_length=40, description="Only this share; empty for all")
    kind: str = Field("", max_length=60, description="Only this type of trade; empty for all")


@capability(
    id="journal.ideas", title="Your trade ideas",
    does="Lists your ideas and trades and which of them are due for a review",
    example={"show": "all"}, **ABOUT,
)  # fmt: skip
def ideas(ctx: Context, given: Wanted) -> Answer:
    wanted = {"open": store.OPEN, "waiting": store.WAITING, "over": store.ENDED, "all": ()}
    with ctx.space() as conn:
        rows = [
            readable(r) for r in store.listing(
                conn, statuses=wanted[given.show], symbol=given.symbol, kind=given.kind
            )
        ]  # fmt: skip
    ctx.own("your trade journal")
    due = [r for r in rows if r["next_review"] and r["next_review"] <= _today(r)]
    return Answer(
        headline=f"{many(len(rows), 'idea')}, {len(due)} due for a review.",
        facts=[
            Fact(label="Ideas", value=len(rows)),
            Fact(label="Held now", value=sum(r["status"] in store.OPEN for r in rows)),
            Fact(label="Due for a review", value=len(due)),
        ],
        tables=[
            Table(
                title="Ideas and trades",
                columns=["Symbol", "Type", "Status", "Held", "Entry", "Stop", "Target", "Result",
                         "Look again on", "Idea"],
                rows=[
                    [r["symbol"], r["kind"], r["status"].replace("_", " "), r["quantity"],
                     r["average_entry"] or r["planned_entry"], r["stop"], r["target"],
                     r["realised"], r["next_review"], r["id"]]
                    for r in rows
                ],
            )
        ],
        data={"ideas": rows, "due": [r["id"] for r in due]},
    )  # fmt: skip


def _today(row: dict) -> str:
    return local_day(row["market"]).isoformat()


@capability(
    id="journal.idea", title="One idea with its history",
    does="Shows one idea or trade and everything that happened to it",
    example={"idea": AN_ID}, **ABOUT,
)  # fmt: skip
def one(ctx: Context, given: OneIdea) -> Answer:
    row, events = _read(ctx, given.idea)
    ctx.own("your trade journal")
    return Answer(
        headline=f"{row['symbol']} is {row['status'].replace('_', ' ')}.",
        facts=_figures(row), tables=[_events(events)], market=row["market"],
        notes=[f"Idea: {row['statement']}"] + _lines(row), data={"idea": row, "history": events},
    )  # fmt: skip


def _read(ctx: Context, idea: UUID) -> tuple[dict, list[dict]]:
    """The idea and every row of its history, also those that a correction replaced."""
    market_of(ctx, idea)
    with ctx.space() as conn:
        rows = store.full_history(conn, idea)
        return readable(store.get(conn, idea)), [readable(e) for e in rows]


def _lines(row: dict) -> list[str]:
    about = row["about"]
    return [f"Reason: {r}" for r in about["reasons"]] + [
        f"Wrong if: {w}" for w in about["wrong_if"]
    ] + ([f"Lesson: {row['lessons']}"] if row["lessons"] else [])  # fmt: skip


def _events(events: list[dict]) -> Table:
    return Table(
        title="History",
        columns=[
            "Day",
            "What",
            "Quantity",
            "Price",
            "Charges",
            "Result",
            "Note",
            "Entry",
            "Replaced by",
            "Changed",
        ],
        rows=[
            [
                e["day"],
                e["kind"],
                # A note or a new plan has none of these.
                *(
                    "" if e[k] is None else e[k]
                    for k in ("quantity", "price", "charges", "realised")
                ),
                e["note"],
                str(e["id"]),
                str(e["replaced_by"] or ""),
                _changed(e),
            ]
            for e in events
        ],
    )


def _changed(event: dict) -> str:
    """What a new plan put in the place of what, and the new shares for one old share."""
    details = event["details"]
    if factor := details.get("factor"):
        return f"{show(float(factor), 'shares')} for one"
    before, after = details.get("before", {}), details.get("after", {})
    return ", ".join(
        f"{name.replace('_', ' ')}: {_price(before.get(name))} → {_price(new)}"
        for name, new in after.items()
    )


def _price(value: str | None) -> str:
    return show(float(value), "shares").removesuffix(" shares") if value else "none"


def _figures(row: dict) -> list[Fact]:
    money = MONEY[row["market"]]
    facts = [
        Fact(label="Held now", value=row["quantity"], unit="shares"),
        Fact(label="Average entry", value=row["average_entry"], unit=money),
        Fact(label="Planned entry", value=row["planned_entry"], unit=money),
        Fact(label="Stop", value=row["stop"], unit=money),
        Fact(label="Target", value=row["target"], unit=money),
        Fact(label="Result", value=row["realised"], unit=money, how="after all charges"),
        Fact(label="Result in units of the first risk", value=times_risk(row), unit="x",
             how="result / loss planned at the first stop"),
        Fact(label="Worst price while held", value=row["mae_percent"], unit="%",
             how="from the entry, by the low of the day (high for a short sale)"),
        Fact(label="Best price while held", value=row["mfe_percent"], unit="%",
             how="from the entry, by the high of the day (low for a short sale)"),
    ]  # fmt: skip
    return [f for f in facts if f.value is not None]


def times_risk(row: dict) -> float | None:
    if not row["risk_at_open"] or row["status"] not in store.ENDED:
        return None
    return round(row["realised"] / row["risk_at_open"], 2)


@capability(
    id="journal.look_back", title="Look back at a trade",
    does="Shows the result, how long it took and the worst and best price while you held it",
    example={"idea": AN_ID}, writes=True, **ABOUT,
)  # fmt: skip
def look_back(ctx: Context, given: OneIdea) -> Answer:
    row, every = _read(ctx, given.idea)
    events = [e for e in every if e["replaced_by"] is None]
    ctx.own("your trade journal")
    if row["opened_on"] is None:
        raise CannotDo("this idea was never bought, so there is no trade to look back at")
    notes, status, reason = [], "ok", ""
    as_of = None
    try:
        row = _measure(ctx, given.idea, row, events)
        as_of = date.fromisoformat(row["measured"]["to"])
        notes.append("Prices of the first and last day also count from before you bought or sold.")
    except DataGap as gap:
        # Earlier measured values stay as they are.
        status, reason = "partial", gap.reason_code
        notes.append(f"Worst and best price could not be measured now: {gap.reason}.")
    until = date.fromisoformat(row["closed_on"]) if row["closed_on"] else local_day(row["market"])
    held = (until - date.fromisoformat(row["opened_on"])).days
    over = row["status"] in store.ENDED
    return Answer(
        headline=f"{row['symbol']} "
        + (f"ended after {many(held, 'day')}." if over else f"is held since {many(held, 'day')}."),
        facts=[*_figures(row), Fact(label="Time held", value=held, unit="days")],
        tables=[_events(every)], notes=notes + _lines(row), status=status, reason_code=reason,
        data={"idea": row, "history": events, "days_held": held, "times_risk": times_risk(row)},
        market=row["market"], as_of=as_of,
    )  # fmt: skip


def _measure(ctx: Context, idea: UUID, row: dict, events: list[dict]) -> dict:
    """Real prices of the days it was held, on the share count of the purchase."""
    start = date.fromisoformat(row["opened_on"])
    end = date.fromisoformat(row["closed_on"]) if row["closed_on"] else local_day(row["market"])
    bars = priced(ctx.data.bars(row["symbol"], start, end, market=row["market"], adjusted=False))
    if (bars.rows[0].day - start).days > 0:
        raise DataGap("no_first_day", "there is no price for the day of the entry")
    splits = [
        (a.ex_day, a.value) for a in ctx.data.actions(row["symbol"], market=row["market"])
        if a.kind in ("split", "bonus") and start < a.ex_day <= bars.last.day
    ]  # fmt: skip
    known, recorded = 1.0, float(store.split_factor(events))
    stated = store.stated_on(events)
    for on, factor in splits:
        known *= factor
        if stated and on <= stated:
            recorded *= factor  # The statement has it in its number of shares already.
    if abs(known / recorded - 1) > 0.001:
        raise DataGap(
            "split_not_recorded",
            "the splits and bonuses in the price data and in your journal differ. "
            "Record the split first",
        )
    entry = float(row["average_entry"]) * recorded
    far = trades.reach(entry, start, bars.rows, splits, short=row["short"])
    about = {
        "source": bars.source.provider, "from": str(start), "to": str(bars.last.day),
        "prices": "high and low of each day, as traded",
        # The rights of these two figures stay with them, not with the trade that you typed.
        rights.COLUMN: rights.saved(ctx.sources.values()),
    }  # fmt: skip
    today = local_day(row["market"])
    return saved(
        ctx, "measure",
        lambda c, key: store.measured(c, idea, key, today, far.worst, far.best, about), TYPED,
    )  # fmt: skip


class Period(Given):
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    start: date | None = Field(None, description="Trades that ended from this day; empty for all")
    end: date | None = Field(None, description="Up to this day; empty for today")


@capability(
    id="journal.results", title="Results of your trades",
    does="Win rate, average win and loss and expectancy of your finished trades, by type",
    example={"market": "IN"}, **ABOUT,
)  # fmt: skip
def results(ctx: Context, given: Period) -> Answer:
    end = (given.end or local_day(given.market)).isoformat()
    start = given.start.isoformat() if given.start else ""
    with ctx.space() as conn:
        rows = [readable(r) for r in store.listing(conn, statuses=store.ENDED, market=given.market)]
        sold = store.results(
            conn, given.market, given.start or date.min, given.end or local_day(given.market)
        )
    ctx.own("your trade journal")
    ended = [r for r in rows if r["opened_on"] and start <= r["closed_on"] <= end]
    counted = [r for r in ended if r["status"] == "closed"]
    # Money that was made or lost in this time by trades that had not ended when it was over.
    over = {r["id"] for r in ended}
    running = [float(s["realised"]) for s in sold if str(s["thesis_id"]) not in over]
    parts, some = round(sum(running), 2), bool(running)
    if not counted:
        lost = show(sum(float(r["realised"]) for r in ended), MONEY[given.market])
        wrong = f"; {len(ended)} ended as proven wrong and gave {lost}" if ended else ""
        if some:
            wrong += f"; part sales of open trades gave {show(parts, MONEY[given.market])}"
        raise CannotDo(f"there is no finished trade in this time yet{wrong}", "no_trades")
    total, money = summary(counted), MONEY[given.market]
    wrong = round(sum(float(r["realised"]) for r in ended if r["status"] != "closed"), 2)
    # Each sale counts in the time in which it was made, so two periods never count it twice.
    together = round(sum(float(s["realised"]) for s in sold), 2)
    earlier = round(total["result"] + wrong + parts - together, 2)
    kinds = sorted({r["kind"] for r in counted})
    notes = ["A win is a finished trade with a result above zero after charges."]
    if left := len(ended) - len(counted):
        notes.append(
            f"{left} trades ended as proven wrong. They are not in the win rate and the "
            "averages, but in the result of all trades."
        )
    if earlier:
        notes.append(
            f"{show(earlier, money)} of the finished trades came from sales before this time. It "
            "is in their averages, but not in the result of all trades."
        )
    if len(counted) < FEW:
        notes.append(
            f"Only {many(len(counted), 'trade')}: too few to say anything about your skill."
        )
    alone = _one_carries(sold, together)
    if alone:
        name, gave, rest = alone
        notes.insert(
            0,
            f"One trade carries this result: {name} gave {show(gave, money)}. Without it all "
            f"others together gave {show(rest, money)}.",
        )
    if len(rows) == store.MOST_LISTED:
        notes.append(f"Only the latest {store.MOST_LISTED} ideas were read.")
    return Answer(
        headline=f"{total['wins']} of {total['trades']} finished trades made money; all trades "
        f"together gave {show(together, money)}.",
        facts=[
            Fact(label="Win rate", value=total["win_rate"], unit="%", how="wins / finished trades"),
            Fact(label="Result of all trades", value=together, unit=money,
                 how="after all charges, with those proven wrong and part sales of open trades"),
            Fact(label="Result of trades proven wrong", value=wrong, unit=money),
            Fact(label="Result of part sales of open trades", value=parts, unit=money),
            Fact(label="Average win", value=total["average_win"], unit=money),
            Fact(label="Average loss", value=total["average_loss"], unit=money),
            Fact(label="Average result of one trade", value=total["expectancy"], unit=money),
            Fact(label="Wins for each rupee lost", value=total["profit_factor"], unit="x",
                 how="sum of wins / sum of losses"),
            Fact(label="Average in units of the first risk", value=total["times_risk"], unit="x"),
        ],
        tables=[
            Table(
                title="By type of trade", units=["", "", "%", money, money],
                columns=["Type", "Trades", "Win rate", "Result", "Average"],
                rows=[
                    [k, s["trades"], s["win_rate"], s["result"], s["expectancy"]]
                    for k in kinds for s in [summary([r for r in counted if r["kind"] == k])]
                ],
            )
        ],
        notes=notes, market=given.market,
        data={"total": total, "proven_wrong": left, "result_proven_wrong": wrong,
              "result_of_all": together, "result_of_part_sales": parts,
              "result_of_earlier_sales": earlier,
              "one_trade_carries": {"symbol": alone[0], "gave": alone[1], "without": alone[2]}
              if alone else None,
              "ideas": [r["id"] for r in counted]},
    )  # fmt: skip


CARRIES = 2 / 3


def _one_carries(sold: list[dict], together: float) -> tuple[str, float, float] | None:
    """The trade that made at least two thirds of what all gave: its name, its money, the rest."""
    names = {str(s["thesis_id"]): s["symbol"] for s in sold}
    gave: dict[str, float] = {}
    for sale in sold:
        who = str(sale["thesis_id"])
        gave[who] = gave.get(who, 0) + float(sale["realised"])
    if together <= 0 or len(gave) < 2:
        return None
    best = max(gave, key=gave.__getitem__)
    if gave[best] < CARRIES * together:
        return None
    made = round(gave[best], 2)
    return names[best], made, round(together - made, 2)


def summary(closed: list[dict]) -> dict:
    """Of trades that are over. A trade that only paid its charges back is not a win."""
    gained = [float(r["realised"]) for r in closed]
    wins, losses = [g for g in gained if g > 0], [g for g in gained if g < 0]
    risks = [t for t in map(times_risk, closed) if t is not None]
    return {
        "trades": len(gained), "wins": len(wins), "losses": len(losses),
        "win_rate": round(100 * len(wins) / len(gained), 1), "result": round(sum(gained), 2),
        "average_win": _mean(wins), "average_loss": _mean(losses), "expectancy": _mean(gained),
        "profit_factor": round(sum(wins) / -sum(losses), 2) if losses else None,
        "times_risk": _mean(risks),
    }  # fmt: skip


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None
