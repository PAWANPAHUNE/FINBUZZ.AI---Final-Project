"""Shares that rose too far too fast, and a plan to sell them short. It places no order.

The grade and the size come from the original scripts, unchanged. What a short sale may and may not
do is Indian here: the same day only, or through futures.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.candles import candles, frame
from finbuzz.services.charts.common import SERVICE
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import (
    US_TUNED,
    ListInput,
    World,
    load,
    usual_limit,
)

SKILL = "parabolic-short-trade-planner"
Size = Literal["large companies", "any size"]
MODES = {"large companies": "safe_largecap", "any size": "classic_qm"}
RISE = {"large companies": 30, "any size": 100}
PRICE = {"IN": 50, "US": 5}
TRADED = {"large companies": "₹20 crore", "any size": "₹5 crore"}
IN_RUPEES = 10
"""The original wants 20 (or 5) million dollars traded a day. Here it is ₹20 (or ₹5) crore, our own
choice, so the shares traded are divided by 10 before the script sees them. Every other rule
compares volumes with each other, so nothing else changes."""
SESSIONS, LEAST = 252, 21
WINDOW = SESSIONS * 7 // 5 + 25
PLAN_GRADES = ("A", "B")
WAYS = {
    "orl_5min_break": (
        "Break of the first low",
        "five minutes close below the low of the first five, on 1.2 times their volume",
        "the high of the day and a quarter of an average daily range",
    ),
    "first_red_5min": (
        "First red five minutes",
        "the price falls below the low of the first five minutes that closed lower",
        "the high of those five minutes",
    ),
    "vwap_fail": (
        "Failed return to the average price of the day",
        "it fell below that average, came back to it, was turned away, and falls below that low",
        "the high of the five minutes in which it came back",
    ),
}
REJECTED = re.compile(r"Rejected (S\d{4}): (.+)$", re.M)
GOT = re.compile(r"got (-?[\d.]+|None)%?, need >=([\d.]+)")


class ShortRules(Given):
    account: Decimal = Field(
        gt=0, description="Value of your whole trading account",
        json_schema_extra={"yours": "limits.account"},
    )  # fmt: skip
    short_now: Decimal = Field(
        ge=0, description="Value of everything you have sold short now, in money. Write 0 if you "
        "hold no short trade",
    )  # fmt: skip
    risk_percent: Decimal = Field(
        Decimal("0.5"), ge=Decimal("0.01"), le=5, description="Most you may lose on one trade, in "
        "percent of the account",
    )  # fmt: skip
    most_position: Decimal = Field(
        Decimal(5), gt=0, le=100, description="Largest part of the account in one share, in percent"
    )
    most_short: Decimal = Field(
        Decimal(20), gt=0, le=100, description="Largest part of the account in all short trades "
        "together, in percent",
    )  # fmt: skip
    size: Size = Field(
        "large companies", description="Large companies: a rise of 30% in five days counts. Any "
        "size: 100%, as in the original for small companies",
    )  # fmt: skip
    least_rise: float | None = Field(
        None, ge=5, le=500, description="Least rise in five days, in percent. Empty: as the "
        "original has it",
    )  # fmt: skip


class ShortInput(ListInput, ShortRules):
    pass


@dataclass
class Found:
    """One share that rose far enough, with what stands in the way of a short sale."""

    symbol: str
    alias: str
    held: dict
    """The original's own record."""
    against: list[str] = field(default_factory=list)
    """Why it must not be sold short yet."""
    mind: list[str] = field(default_factory=list)
    ask: list[str] = field(default_factory=list)
    """What nobody could answer. The person must look it up."""
    longer: str = ""

    @property
    def planned(self) -> bool:
        return self.held["rank"] in PLAN_GRADES


@dataclass
class Evening:
    found: list[Found]
    why: dict[str, str]
    """Each share that does not fit, with the first rule it fails."""
    report: dict | None


@capability(
    id="charts.short_plans", service=SERVICE, title="Plans to sell short after a wild rise",
    private=True, slow=True, does="Finds shares of your list that rose far too fast, grades them, "
    "and says how, how much and whether you may sell them short. It places no order",
    items=("skill:parabolic-short-trade-planner", "X-AT-009"),
    example={"index": "NIFTY50", "account": 500000, "short_now": 0},
)  # fmt: skip
def short_plans(ctx: Context, given: ShortInput) -> Answer:
    budget(given)
    ctx.own("your account and limits")
    world = load(ctx, given, SESSIONS, least=LEAST, whole=SESSIONS)
    held = evening(ctx, world, given)
    plans = recipe(ctx, held, given)
    return _answer(world, held, plans, next_day(ctx, world), given)


def budget(given: ShortRules) -> None:
    if given.short_now >= given.account * given.most_short / 100:
        raise CannotDo("your open short trades already use all you allow for them together",
                       "short_now")  # fmt: skip


def next_day(ctx: Context, world: World) -> date | None:
    try:
        days = ctx.data.trading_days(world.day + timedelta(1), world.day + timedelta(12),
                                     market=world.market)  # fmt: skip
    except DataGap:
        return None
    return days[0] if days else None


def evening(ctx: Context, world: World, rules: ShortRules) -> Evening:
    """What the original's screen says of these shares after the close of `world.day`."""
    names = original.Names(world)
    alias = {f"S{n:04}": s for n, s in enumerate(world.bars)}
    why, given = {}, []
    for a, symbol in alias.items():
        bars = world.bars[symbol]
        if bars.last.close < PRICE[world.market]:
            why[symbol] = f"its price is below {PRICE[world.market]}, which is our floor"
        else:
            given.append(_share(world, names, a, bars))
    first, said = _run(ctx, given, rules, names.last)
    why |= {alias[a]: _words(text, rules.size) for a, text in said.items()}
    if not first["candidates"]:
        return Evening([], why, None)
    # Days of results are asked only for shares that passed: each costs a request.
    passed = [c["ticker"] for c in first["candidates"]]
    results = _results(ctx, world, [alias[a] for a in passed])
    again = [
        {**s, **results.get(alias[s["ticker"]], {})} for s in given if s["ticker"] in set(passed)
    ]
    report, said = _run(ctx, again, rules, names.last)
    why |= {alias[a]: _words(text, rules.size) for a, text in said.items()}
    found = [Found(alias[c["ticker"]], c["ticker"], c) for c in report["candidates"]]
    day = next_day(ctx, world)
    bans = _bans(ctx, world, day) if found else None
    for one in found:
        _in_the_way(ctx, world, one, bans, day)
    return Evening(found, why, report)


def _share(world: World, names: original.Names, alias: str, bars: Bars) -> dict:
    parts = IN_RUPEES if world.market == "IN" else 1
    rows = [{**r, "volume": r["volume"] / parts} for r in reversed(names.rows(bars))]
    young = bars.rows[0].day > world.day - timedelta(WINDOW - 21)
    listed = (world.day - bars.rows[0].day).days if young else None
    return {"ticker": alias, "bars": rows, "quote": {}, "profile": {"days_listed_actual": listed}}


def _run(ctx: Context, given: list[dict], rules: ShortRules, day: str) -> tuple[dict, dict]:
    if not given:
        return {"candidates": []}, {}
    ctx.progress("Running the original screen")
    rise = [] if rules.least_rise is None else ["--min-roc-5d", str(rules.least_rise)]
    ran = original.done(
        SKILL, "screen_parabolic.py",
        ["--dry-run", "--fixture", f"{original.FILES}/bars.json", "--mode", MODES[rules.size],
         "--as-of", day, "--top", str(len(given)), "--verbose", *rise, "--output-dir", "."],
        {"bars.json": {"symbols": given}},
    )  # fmt: skip
    return original.read(ran.files, "parabolic_short"), dict(REJECTED.findall(ran.stderr))


def _words(text: str, size: str) -> str:
    """The original's reason for leaving a share out, for a person."""
    got, need = m.groups() if (m := GOT.search(text)) else ("", "")
    if text.startswith("min_roc_5d"):
        return f"its price changed by {got}% in five days, and a rise of {need}% is needed"
    if text.startswith("min_ma20_extension"):
        return f"it stands {got}% above its average of 20 days, and {need}% is needed"
    if text.startswith("min_atr_extension"):
        return (f"it stands {got} average daily ranges above its average of 20 days, and {need} "
                "are needed")  # fmt: skip
    if "earnings_within" in text:
        return "its next results come within two days"
    if "listed_only" in text:
        return "it has traded for less than 60 days"
    if "adv_" in text:
        return "too little of it is traded in a day"
    return "it has too few days of prices"


def _results(ctx: Context, world: World, symbols: Sequence[str]) -> dict[str, dict]:
    """How far the next and the last results are, for each share whose days are known."""
    day = world.day
    try:
        events = ctx.data.events(day - timedelta(20), day + timedelta(9), symbols=list(symbols),
                                 market=world.market, known_on=day)  # fmt: skip
    except DataGap:
        return {}
    held: dict[str, dict] = {}
    for e in events:
        if e.kind != "results":
            continue
        one = held.setdefault(e.symbol, {})
        if e.day > day:
            one["earnings_within_days"] = min(one.get("earnings_within_days", 99),
                                              (e.day - day).days)  # fmt: skip
        else:
            one["trading_days_since_earnings"] = sum(
                e.day < r.day for r in world.bars[e.symbol].rows
            )
    return held


def _bans(ctx: Context, world: World, day: date | None) -> set[str] | None:
    """The shares in which no new futures may be opened. None: the list of that day is not saved."""
    if world.market != "IN" or day is None:
        return None
    try:
        events = ctx.data.events(day, day, market="IN")
    except DataGap:
        return None
    return {e.symbol for e in events if e.kind == "fo_ban"} or None


def _in_the_way(
    ctx: Context, world: World, one: Found, bans: set[str] | None, day: date | None
) -> None:
    last, before = world.bars[one.symbol].rows[-1], world.bars[one.symbol].rows[-2]
    since = one.held["trading_days_since_earnings"]
    if one.held["state_caps"]:
        one.against.append("it closed near its high, at the highest price of the year: wait for "
                           "the first weak day")  # fmt: skip
    if one.held["earnings_within_days"] is None:
        one.ask.append("the day of its next results")
    if "recent_earnings_catalyst" in one.held["warnings"]:
        one.mind.append(f"results came {since} trading days ago, so the rise may have a good "
                        "reason")  # fmt: skip
    if "too_early_to_short" in one.held["warnings"]:
        one.mind.append("it closed strong on high volume, so it may rise on")
    if world.market == "US":
        if last.low <= 0.9 * before.close:
            one.against.append("it fell 10% below the close before, so on the next day too it can "
                               "be sold short only above the best bid")  # fmt: skip
        one.ask.append("whether your broker can borrow it, and the fee")
        return
    if usual_limit(top := 100 * (last.high / before.close - 1)) and top > 0:
        one.against.append("it touched a usual upper limit: locked there, nobody sells, and you "
                           "could not buy it back")  # fmt: skip
    one.longer = _longer(ctx, world, one.symbol, bans, day)


def _longer(
    ctx: Context, world: World, symbol: str, bans: set[str] | None, day: date | None
) -> str:
    """Whether futures let you hold it longer than a day."""
    if bans and symbol in bans:
        return f"no: new futures are banned on {day:%d %b %Y}"
    try:
        lots = {c.lot_size for c in ctx.data.chain(symbol, known_on=world.day).contracts
                if c.kind == "future"}  # fmt: skip
    except DataGap:
        return "not known: no file with its futures is saved"
    if not lots:
        return "not known: the saved file has no future on it"
    lot = f", in lots of {lots.pop()}" if len(lots) == 1 and None not in lots else ""
    return f"with futures{lot}" + ("" if bans else ". The ban list of that day is not saved")


def recipe(ctx: Context, held: Evening, rules: ShortRules) -> dict | None:
    """The original's plan for each share with a good enough grade. The sizes are in money."""
    if not any(f.planned for f in held.found):
        return None
    ctx.progress("Working out the size")
    return original.report(
        SKILL, "generate_pre_market_plan.py",
        ["--candidates-json", f"{original.FILES}/screen.json", "--broker", "none",
         "--account-size", str(rules.account), "--risk-bps", str(int(rules.risk_percent * 100)),
         "--max-position-pct", str(rules.most_position),
         "--max-short-exposure-pct", str(rules.most_short),
         "--current-short-exposure", str(rules.short_now), "--ssr-state-dir", "state"],
        {"screen.json": held.report}, starts="parabolic_short_plan",
    )  # fmt: skip


def notes_on(world: World, rules: ShortRules) -> list[str]:
    need = rules.least_rise or RISE[rules.size]
    notes = [f"A share counts from a rise of {need:g}% in five days, 25% above its average of 20 "
             "days and four average daily ranges above it. The value of the whole company was not "
             "checked."]  # fmt: skip
    if world.market == "US":
        return [*notes, "A share that is sold short can rise without end, so the loss has no limit "
                "until you buy it back."]  # fmt: skip
    return [
        "In India you can sell short only for the same day: buy it back before your broker closes "
        "the trade, or the exchange buys it for you at a price that can be far worse. To hold it "
        "longer you need futures, or borrowed shares, which were not checked.",
        "A share without futures has a daily limit. Locked at the upper one, nobody sells and you "
        "cannot buy it back. A share that settles trade for trade cannot be sold short at all: "
        "your broker shows it.",
        f"Our floors: a price of ₹{PRICE['IN']} and {TRADED[rules.size]} traded a day.", *notes,
        *(["With daily limits a rise of 100% in five days is hardly possible in India. Give a "
           "smaller least rise."] if need >= 100 else []),
        US_TUNED,
    ]  # fmt: skip


def _answer(
    world: World, held: Evening, plans: dict | None, day: date | None, given: ShortInput
) -> Answer:
    money = next(iter(world.bars.values())).currency
    planned = [f for f in held.found if f.planned]
    free = [f for f in planned if not f.against]
    when = f"{day:%d %b %Y}" if day else "the next trading day"
    if not held.found:
        head = f"No share of the list rose far enough to {world.day:%d %b %Y} for a short sale."
    else:
        head = f"{len(free)} of {len(world.bars)} shares can be watched for a short sale on {when}."
        if others := len(held.found) - len(free):
            head += f" {others} more rose far, but something stops each of them."
        if any(f.ask for f in planned):
            head += " Some facts could not be checked: look them up first."
    facts, tables, charts = [*world.facts(len(free))], [], []
    if plans:
        size = plans["plans"][0]["entry_plans"][0]["size_recipe"]
        facts = [
            Fact(label="Most to lose on one trade", value=size["risk_usd"], unit=money),
            Fact(label="Largest position", value=size["max_position_value_usd"], unit=money,
                 how="made smaller by your open short trades"
                 if size["exposure_cap_applied"] else ""), *facts,
        ]  # fmt: skip
    if held.found:
        tables.append(_shares(held.found, money, world.market))
    if plans:
        ways = [list(w) for w in WAYS.values()]
        tables.append(Table(title="Three ways to enter, on the day itself",
                            columns=["Way", "Sell short when", "Stop"], rows=ways))  # fmt: skip
        for one in planned[:3]:
            bars = frame(world.bars[one.symbol])
            lines = {f"Average of {n} days": bars["close"].rolling(n).mean() for n in (10, 20)}
            charts.append(candles(one.symbol, bars.iloc[-60:], money, lines))
    if held.why:
        count = Counter(_kind(w) for w in held.why.values())
        tables.append(Table(title="Why the others do not fit", columns=["Reason", "Shares"],
                            rows=[[w, n] for w, n in count.most_common()]))  # fmt: skip
    limits = world.limits
    if any(f.ask for f in planned):
        limits = {"status": "partial", "reason_code": "not_all_checked"}
    return Answer(
        headline=f"{head}{world.rest}", facts=facts, tables=[*tables, *world.tables()],
        charts=charts, notes=[*world.notes, *notes_on(world, given)],
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "for": day, "left_out": world.left, "why": held.why,
              "plans": [{"symbol": f.symbol, "grade": f.held["rank"], "score": f.held["score"],
                         "against": f.against, "ask": f.ask} for f in planned]}, **limits,
    )  # fmt: skip


def _shares(found: list[Found], money: str, market: str) -> Table:
    rows = []
    for f in found:
        m, levels = f.held["metrics"], f.held["key_levels"]
        low = [] if f.planned else ["its grade is too low for a plan"]
        rows.append([
            f.symbol, f.held["rank"], f.held["score"], m["close"], m["return_5d_pct"],
            m["ext_20dma_pct"], m["ext_20dma_atr"], levels["dma_10"], levels["dma_20"],
            "; ".join([*low, *f.against]) or "nothing found", "; ".join(f.mind),
            "; ".join(f.ask), *([f.longer] if market == "IN" else []),
        ])  # fmt: skip
    longer = ["Longer than a day"] if market == "IN" else []
    return Table(
        title="Shares that rose far, best grade first",
        columns=["Share", "Grade", "Points", "Close", "Rise in 5 days %",
                 "Above the 20-day average %", "The same in daily ranges", "First target",
                 "Second target", "What stops it", "Keep in mind", "Look up first", *longer],
        rows=[[round(v, 2) if isinstance(v, float) else v for v in r] for r in rows],
        units=["", "", "", money, "", "", "", money, money, "", "", "", *([""] if longer else [])],
    )  # fmt: skip


def _kind(why: str) -> str:
    """The reason without the figures of one share."""
    if why.startswith("its price changed"):
        return "it did not rise enough in five days"
    if why.startswith("it stands"):
        return "it is not far enough above its average of 20 days"
    return why
