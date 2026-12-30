"""Hold or sell: the rules of the original exit manager on your open trades."""

from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import patterns
from finbuzz.services.charts.common import SERVICE, OneShare, Prices, prices
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import last_day, may_be_locked
from finbuzz.services.theses.store import Symbol

MOST = 50
YEAR = 250
FAR = math.log(1.35)
"""An entry this far from the price of its day belongs to another share count or another share."""
WHY = {
    "none": "no rule is met", "regime_exit": "the market score is below the floor of this style",
    "stop_loss": "at or below the stop", "drawdown_exit": "the loss is beyond the floor",
    "trailing_stop": "fell too far from its highest price", "take_profit": "reached the target",
    "timeout": "held long without enough gain",
}  # fmt: skip


class Bought(Given):
    symbol: Symbol = Field(description="Share")
    shares: Decimal = Field(gt=0, le=10**9, description="How many you hold")
    paid: Decimal = Field(gt=0, le=10**9, description="Price you paid for one")
    bought: date = Field(description="Day you bought them")


class ExitInput(Given):
    held: list[Bought] = Field(
        [], max_length=MOST, description="Open trades, one on each line. Empty: those of your "
        "journal",
    )  # fmt: skip
    style: Literal["conservative", "moderate", "growth", "aggressive"] = Field(
        "moderate", description="How much room a trade gets. Conservative: stop 2%, target 4%, 10 "
        "days. Moderate: 3%, 6%, 15 days. Growth: 4%, 8%, 18 days. Aggressive: 5%, 10%, 20 days",
    )  # fmt: skip
    market_score: float | None = Field(
        None, ge=0, le=100, description="A score of the whole market from 0 to 100, if you have "
        "one. Below a floor every trade is sold. Empty: this rule is not used",
    )  # fmt: skip
    market: Literal["IN", "US"] = Field("IN", description="IN for India, US for the United States")
    on: date | None = Field(None, description="The day to judge. Empty: the last finished day")


@capability(
    id="charts.exit_check", service=SERVICE, title="Hold or sell check", private=True,
    does="Checks each open trade against a stop, a target, a trailing stop and a time limit, with "
    "the rules of the original exit manager", items=("skill:exit-manager", "X-AT-015"),
    example={"held": [
        {"symbol": "INFY", "shares": 10, "paid": 1500, "bought": "2025-11-03"}]},
)  # fmt: skip
def exit_check(ctx: Context, given: ExitInput) -> Answer:
    if given.held:
        trades = [(t.symbol, float(t.shares), float(t.paid), t.bought) for t in given.held]
        left: dict[str, str] = {}
        ctx.own("your open trades")
    else:
        trades, left = _journal(ctx, given.market)
    day, _ = last_day(ctx, given.on, given.market)
    ready, seen, notes = [], {}, []
    for symbol, shares, paid, bought in trades:
        name = f"{symbol} of {bought:%d %b %Y}"
        try:
            if bought > day:
                raise DataGap("future", f"it was bought after {day:%d %b %Y}")
            held, position = _position(ctx, given, day, (symbol, shares, paid, bought))
        except DataGap as gap:
            left[name] = gap.reason
            continue
        seen[name] = held
        ready.append({**position, "symbol": name})
        notes += held.notes
    if not ready:
        why = next(iter(left.values()), "none is given")
        raise DataGap("no_trades", f"no open trade can be checked ({why})")
    args = ["--positions", f"{original.FILES}/held.json", "--profile", given.style]
    if given.market_score is not None:
        args += ["--breadth", str(given.market_score)]
    report = original.report("exit-manager", "exit_manager.py", args, {"held.json": ready},
                             starts="exit_manager")  # fmt: skip
    return _answer(given, day, report, seen, left, notes)


Trade = tuple[str, float, float, date]


def _journal(ctx: Context, market: str) -> tuple[list[Trade], dict[str, str]]:
    ideas = ctx.call("journal.ideas", show="open").data["ideas"]
    rows = [r for r in ideas if r["market"] == market]
    if not rows:
        raise CannotDo("your journal has no open trade. Type your trades, one on each line", "held")
    made, left = [], {}
    for r in rows:
        bought = datetime.fromisoformat(str(r["opened_on"])).date()
        if r["short"] or float(r["point_value"]) != 1:
            left[f"{r['symbol']} of {bought:%d %b %Y}"] = (
                "the original rules are for shares you bought, not for short sales or futures"
            )
            continue
        made.append((r["symbol"], float(r["quantity"]), float(r["average_entry"]), bought))
    return made, left


def _position(ctx: Context, given: ExitInput, day: date, trade: Trade) -> tuple[Prices, dict]:
    symbol, shares, paid, bought = trade
    sessions = max(YEAR, (day - bought).days * 5 // 7 + 15)
    asked = OneShare(symbol=symbol, market=given.market, on=day)
    held = prices(ctx, asked, sessions, 2)
    since = held.frame[held.frame.index.date >= bought]
    if since.empty or (since.index[0].date() - bought).days > 7:
        raise DataGap("no_price_then", f"no price of {bought:%d %b %Y} is known")
    factor = _shared_out(ctx, held, bought, paid, float(since["close"].iloc[0]))
    # What it cost before you bought it that day does not count as a high you had.
    highest = max([float(since["close"].iloc[0]), *since["high"].iloc[1:]])
    entry = paid / factor
    return held, {
        "qty": shares * factor, "avg_entry_price": entry, "current_price": held.last,
        "highest_price": max(entry, highest), "days_held": (day - bought).days,
    }  # fmt: skip


def _shared_out(ctx: Context, held: Prices, bought: date, paid: float, close: float) -> float:
    """The splits and bonuses that the price you paid does not know yet."""
    factor = 1.0
    for a in ctx.data.actions(held.symbol, market=held.market, known_on=held.day):
        if a.kind in ("split", "bonus") and bought < a.ex_day <= held.day:
            factor *= a.value
    away = {f: abs(math.log(paid / f / close)) for f in (factor, 1.0)}
    best = min(away, key=away.__getitem__)
    if away[best] > FAR:
        raise DataGap("odd_price", f"the price you gave is far from the price of {bought:%d %b %Y}")
    if best != 1:
        held.notes.append(f"{held.symbol} was split or gave a bonus after you bought it. Shares "
                          "and price paid are counted as of today.")  # fmt: skip
    return best


def _answer(
    given: ExitInput, day: date, report: dict, seen: dict[str, Prices], left: dict[str, str],
    notes: list[str],
) -> Answer:  # fmt: skip
    rows, sells = [], []
    for r in report["decisions"]:
        held = seen[r["symbol"]]
        gap = min(0.0, float(patterns.gaps(held.frame.iloc[-YEAR:]).min()))
        sell = r["decision"] == "SELL"
        if sell:
            sells.append(r["symbol"])
        rows.append([
            r["symbol"], "sell" if sell else "hold", WHY.get(r["reason"], r["reason"]),
            round(r["entry_price"], 2), r["current_price"], round(100 * r["unrealized_plpc"], 2),
            round(max(r["stop_price"], r["trailing_stop"]), 2) if r["highest_price"]
            > r["entry_price"] else round(r["stop_price"], 2),
            round(r["target_price"], 2), r["days_held"], round(r["current_price"] * (1 + gap), 2),
            may_be_locked(held.bars) or "no sign of it",
        ])  # fmt: skip
    money = next(iter(seen.values())).currency
    tables = [Table(
        title="Your open trades", rows=rows,
        columns=["Trade", "Rule says", "Why", "Paid", "Close", "Gain", "Stop now", "Target",
                 "Days held", "After a bad gap", "Daily limit"],
        units=["", "", "", money, money, "%", money, money, "", money, ""],
    )]  # fmt: skip
    if left:
        tables.append(Table(title="Not checked and why", columns=["Trade", "Why"],
                            rows=[[k, v] for k, v in left.items()]))  # fmt: skip
    limits = {"status": "partial", "reason_code": "trades_left_out"} if left else {}
    return Answer(
        headline=f"The rules say sell for {len(sells)} of {len(rows)} trades, judged on the "
        f"closing prices of {day:%d %b %Y}."
        + (f" {len(left)} could not be checked." if left else ""),
        facts=[Fact(label="Trades checked", value=len(rows)),
               Fact(label="Sell", value=len(sells)),
               Fact(label="Not checked", value=len(left))],
        tables=tables,
        notes=[
            "These are fixed rules of the original, made for short trades in American shares. They "
            "do not know your plan, and for a long investment they are wrong.",
            "Judged once a day on the close. During the day a stop may be passed and not seen.",
            "A sale happens at the next price, not at the stop. After a bad gap means the price "
            "after the worst opening of the last year. At the lower limit there may be no buyer.",
            "Shares bought on one day arrive on the next trading day.",
            *(["The rule for the whole market was not used, because you gave no score."]
              if given.market_score is None else []),
            *dict.fromkeys(notes),
        ],
        output_class="security_opinion", as_of=day, market=given.market,
        data={"day": day, "sell": sells, "left_out": left,
              "decisions": {r["symbol"]: [r["decision"], r["reason"]]
                            for r in report["decisions"]}}, **limits,
    )  # fmt: skip
