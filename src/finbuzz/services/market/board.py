"""Before the bell: what happened in the world since the Indian market closed."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.data.order import over, settled
from finbuzz.data.symbols import WORLD_INDICES
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.macro.common import points
from finbuzz.services.market.common import SERVICE, OnDay, local_day
from finbuzz.services.market.looks import Missing, gaps

SERIES = "SERIES"


class Line(NamedTuple):
    key: str
    market: str
    name: str
    takes_risk: int = 0
    """1: it rises when investors take risk; -1: it rises when they are careful; 0: neither."""


LINES = (
    Line("NIFTY50", "IN", "Nifty 50"), Line("SENSEX", "IN", "BSE Sensex"),
    Line("NIFTYBANK", "IN", "Nifty Bank"), Line("INDIAVIX", "IN", "India VIX"),
    Line("SP500", "US", "S&P 500", 1), Line("NASDAQ100", "US", "Nasdaq 100"),
    Line("DOW30", "US", "Dow Jones"), Line("VIX", "US", "VIX", -1),
    Line("us.10y", SERIES, "US 10-year yield", 1), Line("BRENT", "GLOBAL", "Brent crude", 1),
    Line("GOLD", "GLOBAL", "Gold", -1), Line("COPPER", "GLOBAL", "Copper"),
    Line("DXY", "GLOBAL", "US dollar index"),
    Line("NIKKEI225", "GLOBAL", "Nikkei 225"), Line("HANGSENG", "GLOBAL", "Hang Seng"),
    Line("SHANGHAI", "GLOBAL", "Shanghai Composite"), Line("FTSE100", "GLOBAL", "FTSE 100"),
    Line("DAX", "GLOBAL", "DAX"),
    Line("fx.usdinr", SERIES, "Exchange rate", -1),
)  # fmt: skip
BY_KEY = {line.key: line for line in LINES}
CALM = ((40, "extreme"), (30, "high"), (20, "raised"), (12, "normal"), (0, "low"))
CLEAR = 3
"""Signs one way must be this many more than the other way."""
FEWEST_SIGNS = 4


class BoardInput(OnDay):
    gift_nifty: float | None = Field(
        None, gt=0, description="Last price of GIFT Nifty, if you see it at your broker"
    )
    nikkei: float | None = Field(
        None, ge=-30, le=30, description="Move of Japan's Nikkei this morning, in %"
    )
    hang_seng: float | None = Field(
        None, ge=-30, le=30, description="Move of Hong Kong's Hang Seng this morning, in %"
    )


class Seen(NamedTuple):
    value: float
    change: float | None
    """Percent since the value before; for a yield the difference in percentage points."""
    day: date
    source: str
    is_old: bool


def band(vix: float) -> str:
    return next(name for limit, name in CALM if vix >= limit)


def morning_of(on: date | None) -> date:
    """The last calendar day that may be used on the morning of `on`."""
    if on and on > local_day("IN"):
        raise CannotDo(f"{on:%d %b %Y} has not come yet", "future_day")
    return on - timedelta(1) if on else over("IN", datetime.now(UTC))


def read(ctx: Context, line: Line, until: date) -> Seen:
    """Raises DataGap when there is nothing."""
    if line.market == SERIES:
        found = points(ctx, line.key, until)
        if len(found) < 2:
            raise DataGap("no_series", f"the series {line.key} has no values")
        last, before = found[-1], found[-2]
        change = last.value - before.value if last.unit in ("%", "percent") else (
            100 * (last.value / before.value - 1))  # fmt: skip
        old = (until - last.period_end).days > 5
        return Seen(last.value, change, last.period_end, last.source.provider, old)
    end = min(until, over(line.market, datetime.now(UTC)))
    bars = ctx.data.bars(line.key, end - timedelta(20), end, market=line.market, known_on=end)
    if not bars.rows:
        raise DataGap("no_prices", f"there are no prices of {line.name}")
    last = bars.rows[-1]
    before = bars.rows[-2].close if len(bars.rows) > 1 else None
    change = 100 * (last.close / before - 1) if before else None
    # Each exchange abroad has holidays that no calendar here knows: only a long gap is old.
    expected = (end - timedelta(4) if line.key in WORLD_INDICES
                else _expected(ctx, line.market, end))  # fmt: skip
    return Seen(last.close, change, last.day, bars.source.provider, last.day < expected)


def _expected(ctx: Context, market: str, end: date) -> date:
    """The last trading day whose price should be there."""
    day, _ = settled(market, end, datetime.now(UTC))
    try:
        days = list(ctx.data.trading_days(day - timedelta(12), day, market=market))
    except DataGap:
        # Holidays are not known: only a gap of several days is surely old.
        return day - timedelta(4)
    return days[-1] if days else day


def mood(seen: dict[str, Seen]) -> tuple[str, int, int]:
    """Signs of taking risk and of care, and what they say together."""
    signs = [BY_KEY[k].takes_risk * (1 if s.change > 0 else -1) for k, s in seen.items()
             if k in BY_KEY and BY_KEY[k].takes_risk and s.change and not s.is_old]  # fmt: skip
    bold, careful = signs.count(1), signs.count(-1)
    if len(signs) < FEWEST_SIGNS:
        return "not known", bold, careful
    if abs(bold - careful) < CLEAR:
        return "mixed", bold, careful
    return ("taking risk" if bold > careful else "careful"), bold, careful


@capability(
    id="market.board", service=SERVICE, title="Before-the-bell board",
    does="Shows how India, the US, Asia, Europe, crude, gold, the dollar and the rupee ended, "
         "and whether investors took risk",
    items=("skill:market-environment-analysis", "N-08", "X-DIV-01"), example={},
)  # fmt: skip
def board(ctx: Context, given: BoardInput) -> Answer:
    until = morning_of(given.on)
    seen, missing = {}, []
    for line in LINES:
        ctx.progress(f"Reading {line.name}")
        try:
            seen[line.key] = read(ctx, line, until)
        except DataGap as gap:
            missing.append(Missing.of(line.name, gap))
    if not seen:
        raise CannotDo(f"no market could be read. {missing[0].why}", "no_prices", "missing")
    old = [Missing(BY_KEY[k].name, f"{s.source} has nothing newer", s.day)
           for k, s in seen.items() if s.is_old]  # fmt: skip
    how, bold, careful = mood(seen)
    fear = seen.get("INDIAVIX")
    calm = band(fear.value) if fear and not fear.is_old else None
    typed, opening = _typed(ctx, given, seen.get("NIFTY50"))
    signs = [line.key for line in LINES if line.takes_risk]
    read_signs = sum(k in seen and not seen[k].is_old for k in signs)
    short = f" From {read_signs} of {len(signs)} signs." if read_signs < len(signs) else ""
    return Answer(
        headline={
            "taking risk": "Overnight, investors took risk.",
            "careful": "Overnight, investors were careful.",
            "mixed": "Overnight, the signs were mixed.",
        }.get(how, "Too few markets could be read to say how the night was.") + short,
        facts=[f for f in [
            Fact(label="Signs of taking risk", value=bold),
            Fact(label="Signs of care", value=careful),
            Fact(label="Expected fear in India", value=calm,
                 how="India VIX: low under 12, normal to 20, raised to 30, high to 40"),
            Fact(label="GIFT Nifty against the last close", value=opening, unit="%"),
        ] if f.value is not None],
        tables=[_table(seen), *([typed] if typed else []), gaps([*missing, *old])],
        notes=["The signs are S&P 500, VIX, the US ten-year yield, Brent, gold and the rupee. The "
               "steps for the VIX were made for the US and are not calibrated for India. The "
               "exchange rate is rupees for one US dollar.",
               "No free source here has GIFT Nifty. Japan, Hong Kong and Shanghai show their "
               "last full day; you can type in how they move this morning.",
               "This says what happened, not how the Indian market will open."],
        status="partial" if missing or old else "ok",
        reason_code="part_missing" if missing or old else "", as_of=until, market="NONE",
        data={"day": given.on or local_day("IN"), "until": until, "mood": how, "calm": calm,
              "opening": opening,
              "rows": {k: {"name": BY_KEY[k].name, **s._asdict()} for k, s in seen.items()},
              "missing": [m._asdict() for m in (*missing, *old)]},
    )  # fmt: skip


def _table(seen: dict[str, Seen]) -> Table:
    return Table(
        title="How the markets ended", columns=["Market", "Value", "Move", "In", "Day", "Source"],
        rows=[[BY_KEY[k].name, round(s.value, 2), None if s.change is None else round(s.change, 2),
               "points" if k == "us.10y" else "%", s.day, s.source] for k, s in seen.items()],
    )  # fmt: skip


def _typed(
    ctx: Context, given: BoardInput, nifty: Seen | None
) -> tuple[Table | None, float | None]:
    held = [["GIFT Nifty", given.gift_nifty, ""], ["Nikkei", given.nikkei, "%"],
            ["Hang Seng", given.hang_seng, "%"]]  # fmt: skip
    rows = [r for r in held if r[1] is not None]
    if not rows:
        return None, None
    ctx.own("prices you typed in")
    ahead = 100 * (given.gift_nifty / nifty.value - 1) if given.gift_nifty and nifty else None
    return Table(title="What you typed in", columns=["Market", "Value or move", "In"],
                 rows=rows), None if ahead is None else round(ahead, 2)  # fmt: skip
