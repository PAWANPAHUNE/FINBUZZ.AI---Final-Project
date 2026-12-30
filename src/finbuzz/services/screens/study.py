"""What happened after shares moved a lot in five days: the Stockbee 20% study on your list."""

from __future__ import annotations

from datetime import date
from statistics import median
from typing import Literal

from pydantic import Field

from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import SERVICE, ListInput, World, load, may_be_locked

SKILL, SCRIPT, STATE = "stockbee-20pct-study", "run_20pct_study.py", "state.jsonl"
FLOORS = {"IN": (50, 100_000_000), "US": (5, 20_000_000)}
"""Price and money traded on the day. The Indian ones are our choice."""
HORIZONS = (1, 3, 5, 10, 20)
MOST, NEWEST = 200, 25
YEAR = 250
GROUPS = "direction,technical_context.pattern_label,technical_context.close_quality"
WARM_UP = 260


class StudyInput(ListInput):
    years: int = Field(2, ge=1, le=5, description="How many years back from the day")
    move: float = Field(20, ge=5, le=100, description="A big move: this many percent in five days")
    after: Literal[1, 3, 5, 10, 20] = Field(
        5, description="Compare the groups by the result this many trading days later"
    )
    falls: bool = Field(True, description="Study big falls too")


@capability(
    id="screens.big_movers", service=SERVICE, title="Study of big moves",
    does="Finds every move of 20% in five days in your list and shows what the shares did "
    "afterwards, with the original Stockbee script", slow=True,
    items=("skill:stockbee-20pct-study", "X-AT-049"), example={"index": "NIFTY50"},
)  # fmt: skip
def big_movers(ctx: Context, given: StudyInput) -> Answer:
    world = load(ctx, given, YEAR * given.years + WARM_UP, least=30, whole=YEAR * given.years)
    if len(world.bars) > MOST:
        raise CannotDo(f"this list has {len(world.bars)} shares and the study takes {MOST}. Give "
                       "a smaller index or your own list", "index")  # fmt: skip
    found, summary, start = _run(ctx, given, world)
    if not found:
        return Answer(
            headline=f"No share of the list moved {given.move:g}% in five days since "
            f"{start:%d %b %Y}.{world.rest}",
            facts=world.facts(0), tables=world.tables(), notes=world.notes,
            output_class="calculation", as_of=world.day, market=world.market,
            data={"day": world.day, "moves": 0, "groups": [], "left_out": world.left},
            **world.limits,
        )  # fmt: skip
    return _answer(given, world, found, summary, start)


def _run(ctx: Context, given: StudyInput, world: World) -> tuple[list[dict], dict, date]:
    days = sorted({r.day for b in world.bars.values() for r in b.rows})
    start = days[max(0, len(days) - YEAR * given.years)]
    price, money = FLOORS[given.market]
    prices = {"prices.json": {s: original.rows(b) for s, b in world.bars.items()}}
    ctx.progress("Looking for big moves on every day")
    down = ["--include-down-movers"] if given.falls else []
    made = original.written(
        SKILL, SCRIPT,
        ["backfill", "--from", start.isoformat(), "--to", world.day.isoformat(),
         "--prices-json", f"{original.FILES}/prices.json", "--min-abs-return-pct",
         str(given.move), "--min-price", str(price), "--min-dollar-volume", str(money), *down,
         "--state-file", STATE, "--output-dir", "."], prices,
    )  # fmt: skip
    if not original.read(made, "stockbee_20pct_backfill")["events"]:
        return [], {}, start
    ctx.progress("Working out what came after each")
    made = original.written(
        SKILL, SCRIPT,
        ["update-outcomes", "--prices-json", f"{original.FILES}/prices.json", "--horizons",
         ",".join(map(str, HORIZONS)), "--state-file", STATE, "--output-dir", "."],
        prices, begin={STATE: made[STATE]},
    )  # fmt: skip
    records = original.read(made, "stockbee_20pct_outcome_update")["records"]
    made = original.written(
        SKILL, SCRIPT,
        ["summarize", "--state-file", STATE, "--group-by", GROUPS, "--horizon", str(given.after),
         "--output-dir", "."], {}, begin={STATE: made[STATE]},
    )  # fmt: skip
    return records, original.read(made, "stockbee_20pct_cohort_summary"), start


def _answer(
    given: StudyInput, world: World, records: list[dict], summary: dict, start: date
) -> Answer:  # fmt: skip
    # A move stays above the limit for some days. Only its first day counts as one move.
    first = [r for r in records if r["event_day_index"] == 1]
    ways = {"UP": "rise", "DOWN": "fall"}
    rows, middle = [], {}
    for way, word in ways.items():
        some = [r for r in first if r["direction"] == way]
        if some:
            middle[word] = [_middle(some, h) for h in HORIZONS]
            done = [v for r in some if (v := _after(r, given.after)) is not None]
            went = sum(v > 0 for v in done) if way == "UP" else sum(v < 0 for v in done)
            rows.append([word, len(some), len(done), _share(went, len(done)),
                         middle[word][HORIZONS.index(given.after)],
                         sum(_locked(r, world) for r in some)])  # fmt: skip
    groups = [[ways[c["group"]["direction"]], _plain(c["group"][GROUPS.split(",")[1]]),
               _plain(c["group"][GROUPS.split(",")[2]]), c["sample_size"],
               round(100 * c["win_rate_directional"], 1), c["median_close_return_pct"]]
              for c in summary["cohorts"]]  # fmt: skip
    newest = sorted(first, key=lambda r: (r["event_date"], r["symbol"]), reverse=True)[:NEWEST]
    later = f"Middle result {given.after} days later"
    return Answer(
        headline=f"{len(first)} big moves in {len(world.bars)} shares between {start:%d %b %Y} "
        f"and {world.day:%d %b %Y}.{world.rest}",
        facts=[Fact(label="Big moves", value=len(first)), *world.facts()],
        charts=[Chart(title="Middle result after a big move", unit="%",
                      x=[f"{h} days" for h in HORIZONS],
                      series={f"after a {w}": v for w, v in middle.items()})],
        tables=[
            Table(title="What came after, each move counted once", rows=rows,
                  columns=["Move", "Moves", "With a result", "Went on in the same direction",
                           later, "Closed at a usual daily limit"],
                  units=["", "", "", "%", "%", ""]),
            Table(title="Groups of the original, every day above the limit counted", rows=groups,
                  columns=["Move", "Shape", "Close in its range", "Days", "Went on", later],
                  units=["", "", "", "", "%", "%"]),
            Table(title="Newest moves", rows=[[
                r["symbol"], r["event_date"], ways[r["direction"]],
                round(r["price_snapshot"]["return_pct"], 1), r["price_snapshot"]["close"],
                _after(r, given.after)] for r in newest],
                columns=["Share", "Day", "Move", "In five days", "Close",
                         f"{given.after} days later"],
                units=["", "", "", "%", next(iter(world.bars.values())).currency, "%"]),
            *world.tables(),
        ],
        notes=_notes(given, world), output_class="calculation", as_of=world.day,
        market=world.market,
        data={"day": world.day, "moves": len(first), "groups": summary["cohorts"],
              "prompts": [r["id"] for r in summary["rule_candidates"]],
              "newest": [[r["symbol"], r["event_date"], r["direction"]] for r in newest],
              "left_out": world.left}, **world.limits,
    )  # fmt: skip


def _notes(given: StudyInput, world: World) -> list[str]:
    price, money = FLOORS[given.market]
    return [
        "Results are measured from the close of the day of the move, without charges. A share "
        "closed at its limit could often not be bought or sold there.",
        "A result over a few moves is chance. The original asks for ten in a group, for charts "
        "looked at by hand, and for a test on other years before any rule is made of it.",
        "The list is that of today or of the day asked. Shares that failed and left it are "
        "missing, so the results look better than they were.",
        f"Only days with a price above {price:,} and {money:,} traded count"
        + (". Both are our choice for India." if given.market == "IN" else "."), *world.notes,
    ]  # fmt: skip


def _after(record: dict, days: int) -> float | None:
    held = (record["outcomes"] or {}).get(f"{days}d") or {}
    return round(held["close_return_pct"], 2) if held.get("status") == "MATURED" else None


def _middle(records: list[dict], days: int) -> float | None:
    held = [v for r in records if (v := _after(r, days)) is not None]
    return round(median(held), 2) if held else None


def _share(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 1) if whole else None


def _locked(record: dict, world: World) -> bool:
    bars = world.bars[record["symbol"]]
    then = [r for r in bars.rows if r.day.isoformat() <= record["event_date"]]
    return bool(may_be_locked(bars.model_copy(update={"rows": then[-2:]})))


def _plain(text: str) -> str:
    return text.replace("_", " ").lower()
