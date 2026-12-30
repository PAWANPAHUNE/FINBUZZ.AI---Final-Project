"""Did a share that rose too far give a signal to sell it short, on five-minute prices?

The three signals are the original's, which knows only the hours of New York. Each five minutes of
an Indian day get the name of the five minutes that lie as long after the opening there.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta

from pydantic import Field

from finbuzz.data.contracts import DataGap, Slot
from finbuzz.finance import intraday
from finbuzz.finance.intraday import STEP
from finbuzz.services import saving
from finbuzz.services.charts import short
from finbuzz.services.charts.common import SERVICE
from finbuzz.services.charts.hours import day_chart, hours
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import ListInput, Market, World, load, usual_limit
from finbuzz.services.theses.store import Symbol

OPENED = datetime.combine(original.LAST, saving.OPENS["US"], saving.ZONES["US"])
"""The opening of the New York day whose name every checked day gets."""
LATEST = timedelta(minutes=30)
"""Our choice: in India a short sale later than this before the close is too late to work out."""
FIRST = "first_red_5min"
WAITING = {
    "armed": "no signal", "red_marked": "the first red five minutes came, their low held",
    "first_crack_seen": "it fell below the average price of the day and did not come back to it",
    "vwap_retest_seen": "it came back to the average price of the day and was not turned away",
    "rejection_confirmed": "it was turned away at the average price, but its low held",
}  # fmt: skip


class ShortDayInput(short.ShortRules):
    symbol: Symbol = Field(description="Exchange symbol of the share, such as INFY")
    on: date | None = Field(None, description="The day to check. Empty: today")
    market: Market = Field("IN", description="IN for India, US for the United States")


@capability(
    id="charts.short_check", service=SERVICE, title="Check a short sale during the day",
    private=True, does="Reads five-minute prices of a share that rose too far and says whether it "
    "gave one of three signals to sell it short, with stop, number of shares and what came after. "
    "It places no order", items=("skill:parabolic-short-trade-planner",),
    example={"symbol": "INFY", "account": 500000, "short_now": 0, "on": "2025-12-16"},
)  # fmt: skip
def short_check(ctx: Context, given: ShortDayInput) -> Answer:
    short.budget(given)
    ctx.own("your account and limits")
    now = saving.now(given.market)
    day = given.on or now.date()
    if day > now.date():
        raise CannotDo("this day has not come yet", "on")
    before = list(ctx.data.trading_days(day - timedelta(12), day, market=given.market))
    if day not in before or len(before) < 2:
        raise CannotDo(f"the market was closed on {day:%d %b %Y}", "on")
    opens, closes = hours(day, given.market)
    if now < opens + STEP:
        raise CannotDo("the first five minutes of the day are not over", "on")
    _no_split(ctx, given, day)
    world = load(ctx, ListInput(symbols=[given.symbol], on=before[-2], market=given.market),
                 short.SESSIONS, least=short.LEAST, whole=short.SESSIONS)  # fmt: skip
    held = short.evening(ctx, world, given)
    [one] = held.found or [None]
    if one is None:
        raise CannotDo(
            f"the method is only for a share that rose too far. On {world.day:%d %b %Y} "
            f"{given.symbol} did not fit: {held.why[given.symbol]}", "does_not_fit"
        )  # fmt: skip
    if not one.planned:
        raise CannotDo(f"on {world.day:%d %b %Y} {given.symbol} got the grade {one.held['rank']}, "
                       "and the original plans only A and B", "does_not_fit")  # fmt: skip
    over = min(now, closes)
    slots = ctx.data.minutes(given.symbol, day, market=given.market)
    grid = [t for t in intraday.grid(opens, closes) if t + STEP <= over]
    rows = [s for s in slots.rows if s.start in set(grid)]
    if not rows:
        raise DataGap("no_minutes", f"there are no five-minute prices of {given.symbol} for the "
                      f"normal hours of {day:%d %b %Y}")  # fmt: skip
    states = _signals(ctx, held, given, rows, opens, over)
    close = ctx.data.bars(given.symbol, world.day, world.day, market=given.market,
                          adjusted=False).last.close  # fmt: skip
    seen = [_seen(s, rows, opens, closes, close, given.market) for s in states]
    return _answer(given, world, one, rows, seen, len(grid) - len(rows), now, closes)


def _no_split(ctx: Context, given: ShortDayInput, day: date) -> None:
    for a in ctx.data.actions(given.symbol, market=given.market):
        if a.kind in ("split", "bonus") and a.ex_day == day:
            raise DataGap("split_inside", f"{given.symbol} had a {a.kind} on that day, so its "
                          "prices cannot be compared with those of the evening before")  # fmt: skip


def _signals(
    ctx: Context, held: short.Evening, given: ShortDayInput, rows: Sequence[Slot], opens: datetime,
    over: datetime,
) -> list[dict]:  # fmt: skip
    """The original's state of each of the three signals after the last full five minutes."""
    [one] = held.found
    names = {(OPENED + (s.start - opens)).isoformat(): s for s in rows}
    bars = [{"ts_et": name, "o": s.open, "h": s.high, "l": s.low, "c": s.close, "v": s.volume}
            for name, s in names.items()]  # fmt: skip
    ctx.progress("Looking for the three signals")
    plans = short.recipe(ctx, held, given)
    report = original.report(
        short.SKILL, "monitor_intraday_trigger.py",
        ["--plans-json", f"{original.FILES}/plans.json", "--bars-source", "fixture",
         "--bars-fixture", f"{original.FILES}/bars.json", "--as-of", original.LAST.isoformat(),
         "--now-et", (OPENED + (over - opens)).isoformat(), "--include-watch-only",
         "--state-dir", "state"],
        {"plans.json": plans, "bars.json": {one.alias: bars}},
        starts="parabolic_short_intraday",
    )  # fmt: skip
    for state in report["monitored_plans"]:
        for key in ("triggered_at", "invalidated_at"):
            state[key] = names[state[key]] if state[key] else None
        if state["triggered_at"] and state["shares_actual"] is None:
            # Called off after the signal: the original drops the number of shares, but whoever
            # followed the signal had sold them.
            state["shares_actual"] = _shares(plans, state["entry_actual"], state["stop_actual"])
    return report["monitored_plans"]


def _shares(plans: dict, entry: float, stop: float) -> int:
    """The original's own formula for the number of shares."""
    size = plans["plans"][0]["entry_plans"][0]["size_recipe"]
    return int(min(size["risk_usd"] / (stop - entry), size["max_position_value_usd"] / entry))


def _seen(
    state: dict, rows: Sequence[Slot], opens: datetime, closes: datetime, close: float, market: str
) -> dict:
    """One signal in words, and what a person could have done with it."""
    kind, at = state["trigger_type"], state["triggered_at"]
    made = {
        "way": short.WAYS[kind][0], "at": at, "entry": state["entry_actual"],
        "stop": state["stop_actual"], "shares": state["shares_actual"], "usable": False,
    }  # fmt: skip
    # Without volume the average price is wrong, and every volume is 1.2 times nothing.
    if kind != FIRST and any(s.volume == 0 for s in rows):
        return {**made, "at": None, "entry": None, "stop": None, "shares": None, "unknown": True,
                "says": "cannot be judged: the data has no volume for part of the day"}  # fmt: skip
    if state["evaluation_status"] != "evaluated":
        return {**made, "unknown": True,
                "says": "cannot be judged: the first five minutes have no price"}  # fmt: skip
    if at is None:
        off = state["invalidated_at"]
        says = f"called off in the five minutes to {_end(off, opens)}" if off else (
            WAITING[state["state"]])  # fmt: skip
        return {**made, "says": says}
    stopped = ""
    if usual_limit(move := 100 * (at.close / close - 1)) and move < 0 and market == "IN":
        stopped = f"it stood {-move:.1f}% down, at a usual lower limit, where often nobody buys"
    elif market == "IN" and at.start + STEP > closes - LATEST:
        stopped = "too late in the day to buy it back in peace"
    return {**made, "usable": not stopped, **_after(state, at, rows, opens, close, market),
            "says": f"signal in the five minutes to {_end(at, opens)}"
            + (f", but {stopped}" if stopped else "")}  # fmt: skip


def _after(
    state: dict, at: Slot, rows: Sequence[Slot], opens: datetime, close: float, market: str
) -> dict:
    """The first thing that ended the trade: the stop, the rule, or the last price."""
    entry, stop, off = state["entry_actual"], state["stop_actual"], state["invalidated_at"]
    later = [s for s in rows if s.start > at.start]
    out, why = (later or [at])[-1].close, "the last price"
    for s in later:
        if s.high >= stop:
            out, why = max(stop, s.open), f"the stop, by {_end(s, opens)}"
            break
        if off and s.start == off.start:
            out, why = s.close, f"the rule called it off by {_end(s, opens)}"
            break
    locked = market == "IN" and any(
        usual_limit(up := 100 * (s.high / close - 1)) and up > 0 for s in later
    )
    return {"out": out, "why": why, "each": round(entry - out, 2), "locked": locked}


def _end(slot: Slot, opens: datetime) -> str:
    return f"{(slot.start + STEP).astimezone(opens.tzinfo):%H:%M}"


def _answer(
    given: ShortDayInput, world: World, one: short.Found, rows: Sequence[Slot], seen: list[dict],
    missing: int, now: datetime, closes: datetime,
) -> Answer:  # fmt: skip
    zone, money = saving.ZONES[given.market], world.bars[given.symbol].currency
    day = rows[0].start.astimezone(zone).date()
    given_ones, unknown = [s for s in seen if s["at"]], [s for s in seen if s.get("unknown")]
    good = [s for s in given_ones if s["usable"]]
    first = min(given_ones, key=lambda s: s["at"].start, default=None)
    when = f"on {day:%d %b %Y}"
    if good:
        head = f"{given.symbol} gave {len(good)} of 3 signals to sell it short {when}."
    elif given_ones:
        head = f"{given.symbol} gave a signal {when}, but nobody should have followed it."
    else:
        head = f"{given.symbol} gave no signal to sell it short {when}."
    if one.against:
        head += f" The evening before something spoke against it: {one.against[0]}."
    if unknown:
        head += f" {len(unknown)} of the 3 could not be judged."
    if missing:
        head += f" {missing} times five minutes have no price."
    size = [[s["way"], s["says"], s["entry"], s["stop"], s["shares"],
             None if s["shares"] is None else round(s["shares"] * (s["stop"] - s["entry"]), 2)]
            for s in seen]  # fmt: skip
    came = [[s["way"], s["entry"], round(s["out"], 2), s["why"], s["each"],
             round(s["each"] * s["shares"], 2),
             "it touched a usual upper limit: you may not have got out" if s["locked"] else ""]
            for s in given_ones]  # fmt: skip
    tables = [Table(title="The three signals", rows=size, columns=[
        "Way", "What happened", "Sell at", "Stop", "Shares", "Loss at the stop"],
        units=["", "", money, money, "", money])]  # fmt: skip
    if came:
        tables.append(Table(title="What came after", rows=came, columns=[
            "Way", "Sold at", "Bought back at", "Because of", "Result for one share",
            "Result for all", "Daily limit"],
            units=["", money, money, "", money, money, ""]))  # fmt: skip
    levels = one.held["key_levels"]
    marks = [{"y": first["entry"], "label": "sell"}, {"y": first["stop"], "label": "stop"},
             {"x": f"{first['at'].start.astimezone(zone):%H:%M}", "y": first["at"].close,
              "label": "signal"}] if first else []  # fmt: skip
    last = f"{(rows[-1].start + STEP).astimezone(zone):%H:%M}"
    notes = [
        "The result leaves out charges and the difference between buying and selling prices. Of a "
        "stop that was jumped over, the opening price of those five minutes counts."
    ]
    if now < closes:
        notes.insert(0, f"The newest price is of {last}, and it is {now:%H:%M}. This source can "
                     "be late, so this is no live alert.")  # fmt: skip
    if one.ask:
        notes.append(f"Look up first: {'; '.join(one.ask)}.")
    lacks = "volume_missing" if unknown else "minutes_missing" if missing else ""
    return Answer(
        headline=head,
        facts=[
            Fact(label="Grade on the evening before", value=one.held["rank"]),
            Fact(label="First target", value=round(levels["dma_10"], 2), unit=money,
                 how="average of the last 10 closes"),
            Fact(label="Second target", value=round(levels["dma_20"], 2), unit=money,
                 how="average of the last 20 closes"),
            Fact(label="Average daily range", value=round(one.held["metrics"]["atr_14"], 2),
                 unit=money, how="14 days"),
        ],
        tables=tables, charts=[day_chart(f"{given.symbol} {when}", rows, zone, money, marks=marks,
                                         lines={"Average price of the day": _average(rows)})],
        notes=[*notes, *short.notes_on(world, given)], output_class="security_opinion",
        as_of=day, market=given.market, status="partial" if lacks else "ok", reason_code=lacks,
        data={"symbol": given.symbol, "day": day, "against": one.against, "ask": one.ask,
              "signals": [{"way": s["way"], "usable": s["usable"], "entry": s["entry"],
                           "stop": s["stop"], "shares": s["shares"], "each": s.get("each"),
                           "at": f"{s['at'].start.astimezone(zone):%H:%M}" if s["at"] else None}
                          for s in seen]},
    )  # fmt: skip


def _average(rows: Sequence[Slot]) -> list[float]:
    """The original weighs closing prices with volume, from the opening on."""
    made, money, volume = [], 0.0, 0.0
    for s in rows:
        money, volume = money + s.close * s.volume, volume + s.volume
        made.append(money / volume if volume else s.close)
    return made
