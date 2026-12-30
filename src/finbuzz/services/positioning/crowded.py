"""Which futures markets are crowded on one side, from the weekly reports of the CFTC and, for the
Nifty, from the exchange's daily files."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from pydantic import Field

from finbuzz.data.contracts import DataGap, Figure
from finbuzz.finance.crowds import Side, crowd, place
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.positioning.markets import SERVICE, WATCHED, WORLD, Place
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

WEEKS, SHORT = 156, 26
SESSIONS, FEWEST = 250, 60
OLD, OLD_INDIA = 14, 7
"""Days. A report comes every week; looking back, Finbuzz counts it as known only 7 days after its
own day, so 13 days is normal. The Indian file is a daily one."""
LAG = (
    "The positions are those of a Tuesday and come out on the Friday after. Looking back, Finbuzz "
    "counts a report only from 7 days after its own day, so nothing is used before it was public."
)
ALONE = (
    "Crowded alone is no reason to trade: a crowd can stay right for months. The gate asks for two "
    "more proofs."
)


@dataclass(frozen=True)
class Reading:
    market: str
    day: date
    index: float
    side: Side | None
    net: float
    """Contracts long minus short."""
    change: float | None
    share: float | None
    """Net in percent of all open contracts; in India the percent of the group that is long."""
    short: float | None
    history: list[tuple[date, float]]

    @property
    def title(self) -> str:
        return WATCHED[self.market].title

    @property
    def among(self) -> str:
        """Said beside a place that stands on less than the usual past."""
        few = self.market == "nifty50" and len(self.history) < SESSIONS
        return f" among only {len(self.history)} days" if few else ""


class Edges(Given):
    high: float = Field(90, gt=50, le=100, description="From this place up it is crowded long")
    low: float = Field(10, ge=0, lt=50, description="From this place down it is crowded short")


def read_world(ctx: Context, market: str, on: date | None, edges: Edges,
               back: int = WEEKS, short: int = SHORT) -> Reading:  # fmt: skip
    """`on` is only set to look back: then only reports that were public on that day are read."""
    held: list[Figure] = ctx.data.series(f"cot.{market}", known_on=on)
    last, values = held[-1], [f.value for f in held]
    _fresh(last.period_end, on, OLD, "report")
    index = place(values, back)
    if index is None:
        why = f"needs {back} weekly reports and has {len(values)}" if len(values) < back else (
            "the position never changed")  # fmt: skip
        raise DataGap("too_short", why)
    all_open = {f.period_end: f.value
                for f in ctx.data.series(f"cot.{market}.open_interest", known_on=on)}  # fmt: skip
    total = all_open.get(last.period_end)
    return Reading(
        market=market, day=last.period_end, index=index, side=crowd(index, edges.high, edges.low),
        net=last.value, change=values[-1] - values[-2] if len(values) > 1 else None,
        share=last.value / total * 100 if total else None, short=place(values, short),
        history=[(f.period_end, f.value) for f in held[-back:]],
    )  # fmt: skip


def read_india(ctx: Context, who: str, on: date | None, edges: Edges,
               back: int = SESSIONS) -> Reading:  # fmt: skip
    """Percent of a group's index futures that is long. Contracts would jump with every change of
    the lot size; a percentage does not."""
    sides = [
        {
            f.period_end: f.value
            for f in ctx.data.series(f"in.{who}_future_index_{way}", known_on=on)
        }
        for way in ("long", "short")
    ]
    long, short = sides
    days = [d for d in sorted(long.keys() & short.keys()) if long[d] + short[d] > 0]
    if not days:
        raise DataGap("no_series", "the saved files hold no index futures of this group")
    _fresh(days[-1], on, OLD_INDIA, "file")
    parts = [long[d] / (long[d] + short[d]) * 100 for d in days]
    # The first weeks of a new Finbuzz hold fewer days than a person asks for.
    back = min(back, max(len(days), FEWEST))
    index = place(parts, back)
    if index is None:
        raise DataGap("too_short", f"needs the files of {back} trading days and has {len(days)}")
    net = [long[d] - short[d] for d in days]
    return Reading(
        market="nifty50", day=days[-1], index=index, side=crowd(index, edges.high, edges.low),
        net=net[-1], change=net[-1] - net[-2] if len(net) > 1 else None, share=parts[-1],
        short=place(parts, SHORT), history=list(zip(days, parts, strict=True))[-back:],
    )  # fmt: skip


def _fresh(day: date, on: date | None, most: int, what: str) -> None:
    if ((on or local_day("IN")) - day).days > most:
        raise DataGap("old_report", f"the newest {what} is from {day:%d %b %Y}, which is too old")


def held(days: int, asked: int) -> list[str]:
    """What a person must know when the place is among fewer days than they asked for."""
    return [] if days >= asked else [
        f"Only {days} trading days are here and not {asked}: the place is one among a shorter "
        "past, so it moves more from day to day."]  # fmt: skip


class CrowdedInput(Edges):
    market: Place | None = Field(None, description="Only this market. Empty: all of them")
    weeks: int = Field(WEEKS, ge=26, le=500, description="Compare with this many weekly reports; "
                       "156 are three years")  # fmt: skip
    sessions: int = Field(
        SESSIONS, ge=FEWEST, le=1500, description="For the Nifty: compare with this many saved days"
    )
    on: date | None = Field(
        None, description="Look back: only what was public on this day counts. Empty: today"
    )


@capability(
    id="positioning.crowded", service=SERVICE, title="Crowded futures markets",
    does="Where large speculators all stand on one side: gold, crude, the dollar, US indices and "
    "others from the weekly CFTC reports, and the Nifty from NSE's daily files",
    items=("skill:cot-contrarian-detector", "X-AT-011"), example={},
)  # fmt: skip
def crowded(ctx: Context, given: CrowdedInput) -> Answer:
    if given.on and given.on > local_day("IN"):
        raise CannotDo("the day to look back to is still ahead")
    found, missing = [], []
    for name in [given.market] if given.market else [*WORLD, "nifty50"]:
        try:
            found.append(
                read_india(ctx, "fii", given.on, given, given.sessions) if name == "nifty50"
                else read_world(ctx, name, given.on, given, given.weeks)
            )  # fmt: skip
        except DataGap as gap:
            if given.market:
                raise
            missing.append(f"{WATCHED[name].title} is left out: {gap.reason}.")
    if not found:
        raise DataGap("no_reports", "no market could be read. " + missing[0])
    found.sort(key=lambda r: abs(r.index - 50), reverse=True)
    full = [r for r in found if r.side]
    world = [r for r in found if r.market != "nifty50"]
    chosen = given.market or (full[0].market if full else None)
    return Answer(
        headline=_headline(full, len(found))
        + (f" {len(missing)} of {len(missing) + len(found)} markets could not be read." if missing
           else ""),
        facts=[
            Fact(label="Markets read", value=len(found)),
            Fact(label="Crowded", value=len(full)),
            Fact(label="Newest report", value=max(r.day for r in found)),
        ],
        tables=[_table(found)],
        charts=_charts(found[0]) if given.market else [],
        notes=[
            "Place: 0 is the lowest and 100 the highest net position of the time compared. From "
            f"{given.high:g} up all speculators who wanted to buy have probably bought.",
            *([LAG] if world else []), ALONE,
            *(["For the Nifty the group is foreign investors (FII) in all index futures together, "
               "in percent that is long. The exchange does not split it by index."]
              if len(world) < len(found) else []),
            *(n for r in found if r.market == "nifty50"
              for n in held(len(r.history), given.sessions)),
            *missing,
        ],
        data={
            "crowded": [{"market": r.market, "side": r.side, "index": round(r.index, 1)}
                        for r in full],
            "chosen": chosen, "index": {r.market: round(r.index, 1) for r in found},
        },
        status="partial" if missing else "ok", reason_code="markets_missing" if missing else "",
        as_of=min(r.day for r in found), market="IN" if not world else "GLOBAL",
    )  # fmt: skip


def _headline(full: list[Reading], count: int) -> str:
    if not full:
        return "This market is not crowded." if count == 1 else (
            f"None of {count} markets is crowded.")  # fmt: skip
    named = "; ".join(f"{r.title} is crowded {r.side} (place {show(round(r.index, 1))} of 100)"
                      for r in full[:4])  # fmt: skip
    return f"{named}{f'; and {len(full) - 4} more' if len(full) > 4 else ''}."


def _table(found: list[Reading]) -> Table:
    return Table(
        title="Markets, the most one-sided first",
        columns=["Market", "Day of the positions", "Place", "Place in the last 26",
                 "Net contracts", "Change since the one before", "Net of all open, or long part",
                 "Crowd"],
        units=["", "", "of 100", "of 100", "", "", "%", ""],
        rows=[[r.title, r.day, round(r.index, 1), None if r.short is None else round(r.short, 1),
               round(r.net), None if r.change is None else round(r.change),
               None if r.share is None else round(r.share, 1), r.side or "no"] for r in found],
    )  # fmt: skip


def _charts(r: Reading) -> list[Chart]:
    india = r.market == "nifty50"
    return [Chart(
        title="Part of index futures that is long" if india else "Net position of speculators",
        x=[f"{d:%Y-%m-%d}" for d, _ in r.history],
        series={r.title: [round(v, 2) for _, v in r.history]}, unit="%" if india else "contracts",
    )]  # fmt: skip
