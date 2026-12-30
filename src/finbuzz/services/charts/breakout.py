"""Plans for buying a breakout, made by the original planner from the original screen."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import patterns
from finbuzz.services.charts.common import SERVICE, candles, frame
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import US_TUNED, ListInput, World, load, may_be_locked
from finbuzz.services.screens.vcp import LEAST, SESSIONS, WHOLE, judge

DRAWN = 3
YEAR = 250
LISTS = {
    "revalidation": "already above the pivot: only if it holds there with volume",
    "watchlist": "not good enough for a plan yet: watch the pivot",
    "deferred": "your limit for all open risk is used up",
    "constrained": "the size came out as zero shares",
}


class PlanInput(ListInput):
    account: Decimal = Field(
        gt=0, description="Value of your whole trading account",
        json_schema_extra={"yours": "limits.account"},
    )  # fmt: skip
    open_risk: Decimal = Field(
        ge=0, le=100, description="What you would lose now if every stop of your open trades were "
        "hit, in percent of the account. Write 0 if you hold none",
    )  # fmt: skip
    risk_percent: Decimal = Field(
        Decimal("0.5"), gt=0, le=5, description="Most you may lose on one trade, in percent of the "
        "account. The original raises it for the best grade and lowers it for a fair one",
    )  # fmt: skip
    most_position: Decimal = Field(
        Decimal(10), gt=0, le=100, description="Most in one share, in percent of the account"
    )
    most_sector: Decimal = Field(
        Decimal(30), gt=0, le=100, description="Most in one sector, in percent of the account"
    )
    most_open_risk: Decimal = Field(
        Decimal(6), gt=0, le=50, description="Most you may lose on all open trades together, in "
        "percent of the account",
    )  # fmt: skip


@capability(
    id="charts.breakout_plans", service=SERVICE, title="Breakout trade plans", private=True,
    does="Finds contraction patterns in your list and works out entry, stop, target and number of "
    "shares for each that is ready. It places no order", slow=True,
    items=("skill:breakout-trade-planner", "X-AT-003"),
    example={"index": "NIFTY50", "account": 500000, "open_risk": 0},
)  # fmt: skip
def breakout_plans(ctx: Context, given: PlanInput) -> Answer:
    if given.open_risk >= given.most_open_risk:
        raise CannotDo("your open trades already use all the risk you allow together", "open_risk")
    ctx.own("your account and limits")
    world = load(ctx, given, SESSIONS, least=LEAST, whole=WHOLE)
    screen = judge(ctx, world)
    if not screen["results"]:
        return _nothing(world, "No share of the list has a pattern that can be graded")
    alias = {f"S{n:04}": r["symbol"] for n, r in enumerate(screen["results"])}
    sectors = _sectors(ctx, world, list(alias.values()))
    results = [{**r, "symbol": a, "sector": sectors[r["symbol"]]}
               for a, r in zip(alias, screen["results"], strict=True)]  # fmt: skip
    plans = original.report(
        "breakout-trade-planner", "plan_breakout_trades.py",
        ["--input", f"{original.FILES}/screen.json", "--account-size", str(given.account),
         "--risk-pct", str(given.risk_percent), "--max-position-pct", str(given.most_position),
         "--max-sector-pct", str(given.most_sector),
         "--max-portfolio-heat-pct", str(given.most_open_risk),
         "--current-exposure-json", f"{original.FILES}/open.json",
         "--as-of", original.LAST.isoformat()],
        {"screen.json": {**screen, "results": results},
         "open.json": {"sector_exposure": {}, "open_risk_pct": float(given.open_risk)}},
        starts="breakout_trade_plan",
    )  # fmt: skip
    return _answer(world, plans, alias, given)


def _sectors(ctx: Context, world: World, symbols: list[str]) -> dict[str, str]:
    """A share whose sector nobody names gets one of its own, or all of them would share a cap."""
    held, unknown = {}, []
    for symbol in symbols:
        try:
            sector = ctx.data.instrument(symbol, world.market).sector
        except DataGap:
            sector = ""
        if not sector:
            unknown.append(symbol)
        held[symbol] = sector or f"not known: {symbol}"
    if unknown:
        world.notes.append("The sector is not known for some shares, so your limit for one sector "
                           f"was not checked for them: {', '.join(unknown[:20])}.")  # fmt: skip
    return held


def _answer(world: World, plans: dict, alias: dict[str, str], given: PlanInput) -> Answer:
    money = next(iter(world.bars.values())).currency
    rows, made, charts = [], [], []
    for order in plans["actionable_orders"]:
        symbol, plan = alias[order["symbol"]], order["trade_plan"]
        bars = frame(world.bars[symbol])
        gap = min(0.0, float(patterns.gaps(bars.iloc[-YEAR:]).min()))
        jumped = plan["shares"] * max(plan["risk_per_share"], -gap * plan["worst_entry"])
        rows.append([symbol, order["rating_band"], plan["signal_entry"], plan["worst_entry"],
                     plan["stop_loss_price"], plan["target_price"], plan["shares"],
                     plan["position_value"], plan["risk_dollars"], round(jumped, 2),
                     may_be_locked(world.bars[symbol]) or "no sign of it"])  # fmt: skip
        made.append({"symbol": symbol, "entry": plan["signal_entry"],
                     "limit": plan["worst_entry"], "stop": plan["stop_loss_price"],
                     "target": plan["target_price"], "shares": plan["shares"]})  # fmt: skip
        marks = [{"y": plan["target_price"], "label": "Target"},
                 {"y": plan["signal_entry"], "label": "Buy above"},
                 {"y": plan["stop_loss_price"], "label": "Stop"}]  # fmt: skip
        charts.append(candles(f"Plan {len(made)}", bars.iloc[-90:], money, marks=marks))
    others = [[alias[r["symbol"]], text] for name, text in LISTS.items() for r in plans[name]]
    if not made and not others:
        return _nothing(world, "No share of the list is ready for a breakout plan")
    tables = [Table(
        title="Plans, best grade first",
        columns=["Share", "Grade", "Buy above", "But not above", "Stop", "Target", "Shares",
                 "Money needed", "Loss at the stop", "Loss after a bad gap", "Daily limit"],
        rows=rows, units=["", "", money, money, money, money, "", money, money, money, ""],
    )] if rows else []  # fmt: skip
    if others:
        tables.append(Table(title="No plan yet", columns=["Share", "Why"], rows=others))
    lost = plans["summary"]["total_risk_dollars"]
    return Answer(
        headline=f"{len(made)} of {len(world.bars)} shares are ready for a plan on "
        f"{world.day:%d %b %Y}.{world.rest}",
        facts=[*world.facts(len(made)),
               Fact(label="Loss if every stop is hit", value=lost, unit=money),
               Fact(label="The same in percent of the account",
                    value=round(100 * lost / float(given.account), 2), unit="%")],
        charts=charts[:DRAWN], tables=[*tables, *world.tables()],
        notes=[*RULES, US_TUNED, *world.notes], output_class="security_opinion",
        as_of=world.day, market=world.market,
        data={"day": world.day, "plans": made, "others": dict(others), "left_out": world.left},
        **world.limits,
    )  # fmt: skip


RULES = [
    "Nothing is ordered. The size counts the highest price you would pay, not charges and taxes: "
    "Position size does that with your broker's rates.",
    "A stop is not a promise. At the lower limit of the day there may be no buyer, and a share "
    "can open below the stop. The loss after a bad gap takes the worst opening of the last year.",
    "Shares bought today arrive on the next trading day. Selling them before then can fail if "
    "the seller does not deliver.",
    "Move the prices to the step the exchange accepts for this share. Check for results or a "
    "corporate action in the coming days: this plan does not know them.",
]


def _nothing(world: World, why: str) -> Answer:
    return Answer(
        headline=f"{why} on {world.day:%d %b %Y}.{world.rest}", facts=world.facts(0),
        tables=world.tables(),
        notes=["No plan is also a result: most days have none.", *world.notes],
        output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "plans": [], "others": {}, "left_out": world.left}, **world.limits,
    )  # fmt: skip
