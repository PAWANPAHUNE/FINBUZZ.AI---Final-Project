"""CANSLIM after O'Neil, scored by the original script on Finbuzz's prices and results."""

from __future__ import annotations

from pydantic import Field

from finbuzz.data.contracts import Bars, DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.priced import corrected
from finbuzz.services.screens import original
from finbuzz.services.screens.common import (
    SERVICE,
    US_TUNED,
    ListInput,
    World,
    load,
    may_be_locked,
)
from finbuzz.services.screens.earnings import statements
from finbuzz.services.screens.strength import BENCHMARK
from finbuzz.services.theses.store import Symbol

SESSIONS = 260
MOST = 60
"""The original screens forty. Each share needs its own results from the source."""
FEAR = {"IN": "INDIAVIX", "US": "VIX"}
OLD = "https://financialmodelingprep.com/api/v3"


class Owned(Given):
    symbol: Symbol = Field(description="Share")
    institutions: int = Field(ge=0, le=100_000, description="How many institutions hold it")
    percent: float = Field(ge=0, le=100, description="Percent of the company they hold together")


class CanslimInput(ListInput):
    institutions: list[Owned] = Field(
        [], max_length=MOST, description="Institutions that hold each share, from the "
        "shareholding pattern on the exchange's site, one share on each line. Without a line the "
        "share gets no grade",
    )  # fmt: skip


@capability(
    id="screens.canslim", service=SERVICE, title="CANSLIM screen",
    does="Scores shares for profit growth, new highs, demand, leadership, institutions and the "
    "market, with the original script", items=("skill:canslim-screener",), slow=True,
    example={"symbols": ["INFY", "TCS", "HCLTECH"]},
)  # fmt: skip
def canslim(ctx: Context, given: CanslimInput) -> Answer:
    owned = {o.symbol: (o.institutions, o.percent) for o in given.institutions}
    if len(owned) < len(given.institutions):
        raise CannotDo("one share has two lines", "institutions")
    if owned:
        ctx.own("figures you entered")
    if len(given.symbols) > MOST:
        raise CannotDo(f"at most {MOST} shares at once, because each needs its results", "symbols")
    world = load(ctx, given, SESSIONS)
    if len(world.asked) > MOST:
        raise CannotDo(f"this list has {len(world.asked)} shares and the screen takes {MOST}. "
                       "Run a filter first and give the shares that fit", "index")  # fmt: skip
    reports = _results(ctx, world)
    alias = {f"S{n:04}": s for n, s in enumerate(world.bars)}
    made, fear_known = _market(ctx, world)
    for name, symbol in alias.items():
        made += _replies(name, world.bars[symbol], reports[symbol], owned.get(symbol))
    ctx.progress("Running the original screen")
    args = ["--universe", *alias, "--max-candidates", str(len(alias)), "--top", str(len(alias))]
    report = original.report("canslim-screener", "screen_canslim.py", args, {}, replies=made,
                             starts="canslim_screener")  # fmt: skip
    held = [{**r, "symbol": alias[r["symbol"]]} for r in report["results"]]
    if len(held) != len(alias):
        raise DataGap("not_all_judged", "the original left out shares without saying which")
    for r in list(held):
        if lost := sorted(set(r["evaluation_unavailable"]) - {"I"}):
            held.remove(r)
            world.leave_out(r["symbol"], f"the original could not judge part {', '.join(lost)}")
    if not held:
        raise DataGap("not_all_judged", "the original could not judge any share of the list")
    held.sort(key=lambda r: (-r["composite_score"], r["symbol"]))
    return _answer(world, held, owned, report["metadata"]["market_condition"], fear_known)


def _results(ctx: Context, world: World) -> dict[str, dict]:
    held = {}
    ctx.progress("Getting the results of each company")
    for symbol in list(world.bars):
        try:
            held[symbol] = statements(ctx, symbol, world.market, world.day)
        except DataGap as gap:
            world.leave_out(symbol, gap.reason)
    if not held:
        why = next(iter(world.left.values()))
        raise DataGap("no_results", f"no share of the list has the results this needs ({why})")
    return held


def _market(ctx: Context, world: World) -> tuple[list[dict], bool]:
    """The index of the market, and its fear index when a source has it for that very day."""
    first, name = min(b.rows[0].day for b in world.bars.values()), BENCHMARK[world.market]
    more = {"market": world.market, "known_on": world.day}
    index = corrected(ctx.data.bars(name, first, world.day, **more))
    if index.last.day != world.day:
        raise DataGap("old_index", f"{name} has no price on {world.day:%d %b %Y}")
    made = original.replies({"^GSPC": index})
    nothing = {"url": f"{original.FMP}/quote", "params": {"symbol": "^VIX"}, "body": []}
    old = {"url": f"{OLD}/quote/%5EVIX", "body": []}
    try:
        fear = ctx.data.bars(FEAR[world.market], first, world.day, **more)
    except DataGap:
        return [*made, nothing, old], False
    if fear.last.day != world.day:
        return [*made, nothing, old], False
    return [*made, {**nothing, "body": [{"symbol": "^VIX", "price": fear.last.close}]}], True


def _replies(alias: str, bars: Bars, held: dict, owned: tuple[int, float] | None) -> list[dict]:
    only, place = {"symbol": alias}, "institutional-ownership"
    made = original.replies({alias: bars})
    profile = {"symbol": alias, "companyName": alias, "sector": "", "mktCap": 0}
    made.append({"url": f"{original.FMP}/profile", "params": only, "body": [profile]})
    for asked, period in (("quarter", "quarter"), ("annual", "year")):
        made.append({"url": f"{original.FMP}/income-statement", "params": {**only, "period": asked},
                     "body": held[period]})  # fmt: skip
    sums = f"{original.FMP}/{place}/symbol-positions-summary"
    summary = [{"investorsHolding": owned[0], "ownershipPercent": owned[1]}] if owned else []
    # Without a figure from the person every place the original looks at has an empty answer.
    return [
        *made,
        {"url": sums, "params": only, "body": summary},
        {"url": f"{original.FMP}/{place}/extract-analytics/holder", "params": only, "body": []},
        {"url": f"{OLD}/institutional-holder/{alias}", "body": []},
        {"url": "https://finviz.com/quote.ashx", "body": "", "status": 404},
    ]


PARTS = {"c": "Quarter", "a": "Years", "n": "New high", "s": "Demand", "l": "Leader",
         "i": "Institutions"}  # fmt: skip


def _answer(world: World, held: list[dict], owned: dict, market: dict, fear_known: bool) -> Answer:
    whole = [r for r in held if r["symbol"] in owned]
    passed = [r["symbol"] for r in whole if r["threshold_check"]["passes_all"]]
    rows = []
    for r in held:
        full = r["symbol"] in owned
        score = r["composite_score"]
        parts = [r[f"{p}_component"]["score"] for p in PARTS if p != "i" or full]
        rows.append([r["symbol"], score if full else f"at least {score}",
                     r["rating"] if full else "no grade", *parts, *([] if full else ["not known"]),
                     may_be_locked(world.bars[r["symbol"]]) or "no sign of it"])  # fmt: skip
    notes = [
        "Each part is scored from 0 to 100 by the original, and it needs all of them for a pass.",
        "The market part uses the main index of the country and its average of 50 days.",
        US_TUNED, *world.notes,
    ]  # fmt: skip
    if len(whole) < len(held):
        notes.insert(0, "No source here says how many institutions hold a share. Where you gave no "
                     "line for it, that part counts zero and the share gets no grade. Add the "
                     "lines to get one.")  # fmt: skip
    if not fear_known:
        notes.append("The fear index of that day is not known, so it did not change the score.")
    headline = f"{len(passed)} of {len(held)} shares meet every minimum of CANSLIM."
    if not whole:
        headline = f"{len(held)} shares scored, none can be graded without its institutions."
    elif len(whole) < len(held):
        headline = (
            f"{len(passed)} of {len(whole)} graded shares meet every minimum of CANSLIM. "
            f"{len(held) - len(whole)} could not be graded without their institutions."
        )
    headline += world.rest
    limits = world.limits
    if len(whole) < len(held):
        limits = {"status": "partial", "reason_code": "institutions_not_known"}
    return Answer(
        headline=headline,
        facts=[*world.facts(len(passed) if len(whole) == len(held) else None),
               Fact(label="Market", value=market["trend"].replace("_", " ")),
               Fact(label="Market score out of 100", value=market["M_score"])],
        tables=[Table(title="Scores, best first", columns=["Share", "Score", "Grade",
                                                           *PARTS.values(), "Daily limit"],
                      rows=rows), *world.tables()],
        notes=notes, output_class="security_opinion", as_of=world.day, market=world.market,
        data={"day": world.day, "fits": passed, "left_out": world.left,
              "scores": {r["symbol"]: r["composite_score"] for r in held},
              "ungraded": [r["symbol"] for r in held if r["symbol"] not in owned],
              "market_score": market["M_score"]},
        **limits,
    )  # fmt: skip
