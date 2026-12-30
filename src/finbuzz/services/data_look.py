"""Looking things up: prices, names and economic series. Dated rules: data_rule.py."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

from pydantic import Field

from finbuzz.data import reading, rulebook, titles
from finbuzz.data.contracts import Bars, DataGap, Figure, Instrument, Market
from finbuzz.data.order import series, settled
from finbuzz.data.price_book import OLD_AFTER
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability
from finbuzz.services.words import show

SERVICE = "Data & Rulebook"
MOST_DAYS = 2600
"""Rows in a table: ten years of trading days."""
MOST_POINTS = 1500
MOST_FOUND = 20
ISIN_LANDS, ISIN_DIGITS = ("IN", "US"), 5
"""What looks like an ISIN with a slip: from one of our markets, with so many digits at least."""


def day(d: date) -> str:
    return f"{d:%d %b %Y}"


def is_old(bars: Bars, end: date | None, known_on: date | None = None) -> bool:
    """Prices that end long before the wanted day, although the market was open since."""
    until = min(d for d in (end, known_on, date.today()) if d)
    wanted, _ = settled(bars.market, until, datetime.now(UTC))
    return bars.last.day < wanted - OLD_AFTER


class PricesInput(Given):
    symbol: str = Field(max_length=40, description="The share's exchange symbol, such as INFY or "
                        "M&M, an index such as NIFTY50, or BTC-USD")  # fmt: skip
    market: Market = Field("IN", description="IN: India. US, CRYPTO, FX, GLOBAL: the others")
    start: date | None = Field(None, description="First day. Empty: one year ago")
    end: date | None = Field(None, description="Last day. Empty: today")
    corrected: bool = Field(True, description="Correct old prices for splits and bonuses")
    known_on: date | None = Field(
        None, description="Show only what was known on this day. Empty: everything known today"
    )


@capability(
    id="data.prices", service=SERVICE, title="Price history",
    does="Daily prices of a share, index, fund on an exchange, currency or coin, with a chart and "
    "the source that answered", example={"symbol": "INFY"},
)  # fmt: skip
def prices(ctx: Context, given: PricesInput) -> Answer:
    end = given.end or date.today()
    start = given.start or min(end, given.known_on or end) - timedelta(365)
    if start > end:
        raise CannotDo("The first day is after the last day")
    try:
        bars = ctx.data.bars(given.symbol, start, end, market=given.market,
                             adjusted=given.corrected, known_on=given.known_on)  # fmt: skip
    except DataGap as gap:
        why = f"{gap.reason}. {_perhaps(ctx, given)}"
        raise DataGap(gap.reason_code, why, gap.status) from None
    rows, last, money = bars.rows, bars.last, bars.currency
    first = rows[0]
    # Over prices that are not corrected, a split would look like a fall.
    change = (last.close / first.close - 1) * 100 if bars.adjusted else None
    high, low = max(rows, key=lambda r: r.high), min(rows, key=lambda r: r.low)
    step = -(-len(rows) // MOST_POINTS)
    drawn = [*rows[:-1][::step], last]
    old = is_old(bars, given.end, given.known_on) and not bars.ended
    return Answer(
        headline=f"{bars.symbol} closed at {show(last.close, money)} on {day(last.day)}"
        + (". " if change is None else f", {change:+.2f}% since {day(first.day)}. ")
        + f"Source: {bars.source.provider}.",
        facts=[
            Fact(label="Last closing price", value=last.close, unit=money),
            *([] if change is None else [
                Fact(label="Change over the period", value=round(change, 4), unit="%",
                     how="last closing price / first closing price - 1, without dividends")]),
            Fact(label="Highest price", value=high.high, unit=money),
            Fact(label="Lowest price", value=low.low, unit=money),
            Fact(label="Days with a price", value=len(rows), unit="days"),
        ],
        charts=[Chart(title="Closing price", kind="line", x=[r.day for r in drawn],
                      series={"Close": [r.close for r in drawn]}, unit=money)],
        tables=[
            Table(
                title="Every day, newest first", units=["", money, money, money, money, "shares"],
                columns=["Day", "Open", "High", "Low", "Close", "Volume"],
                rows=[[r.day, r.open, r.high, r.low, r.close, r.volume]
                      for r in reversed(rows[-MOST_DAYS:])],
            )
        ],
        notes=[*bars.notes, "Corrected for splits and bonuses, not for dividends."
               if bars.adjusted else "Prices as they were traded, not corrected for splits, so the "
               "change over the period is not shown.",
               *([] if given.known_on or bars.ended else _days_without(ctx, bars, end)),
               *([f"The table has the newest {MOST_DAYS} days. Choose an earlier last day for the "
                  "others."] if len(rows) > MOST_DAYS else [])],
        data={"symbol": bars.symbol, "source": bars.source.provider, "adjusted": bars.adjusted,
              "rows": [[r.day.isoformat(), r.open, r.high, r.low, r.close, r.volume]
                       for r in rows]},
        status="stale" if old else "ok", reason_code="old_prices" if old else "",
        output_class="data", as_of=last.day, market=given.market,
    )  # fmt: skip


def _perhaps(ctx: Context, given: PricesInput) -> str:
    """People type a name where a symbol belongs."""
    try:
        found = [i for i in ctx.data.find(given.symbol, given.market) if i.symbol != given.symbol]
    except DataGap:
        found = []
    if found:
        return "Perhaps you mean " + " or ".join(f"{i.symbol} ({i.name})" for i in found[:3])
    return "Look up its symbol under Find an instrument"


def _days_without(ctx: Context, bars: Bars, end: date) -> list[str]:
    """Why the newest day that was asked for is not there."""
    now = datetime.now(UTC)
    wanted, _ = settled(bars.market, min(end, date.today()), now)
    said = []
    if bars.last.day < wanted:
        first = bars.last.day + timedelta(1)
        try:
            missing = list(ctx.data.trading_days(first, wanted, market=bars.market))
        except DataGap:
            missing = [wanted]
        if missing:
            until = f" to {day(missing[-1])}" if len(missing) > 1 else ""
            said.append(f"There is no price yet for {day(missing[0])}{until}: the source has not "
                        "given one.")  # fmt: skip
        else:
            said.append(f"The market was closed after {day(bars.last.day)}.")
    if end >= date.today() > wanted and bars.last.day < date.today():
        said.append("The price of a day is shown after the market has closed.")
    return said


class FindInput(Given):
    text: str = Field(min_length=2, max_length=100, description="A name, part of it, a symbol or "
                      "an ISIN, such as Infosys, HDFC flexi cap or INE009A01021")  # fmt: skip
    market: Market | None = Field(None, description="Look only in this market. Empty: everywhere")


@capability(
    id="data.find", service=SERVICE, title="Find an instrument",
    does="Finds shares, funds, indices and coins by name, symbol or ISIN",
    example={"text": "Infosys"},
)  # fmt: skip
def find(ctx: Context, given: FindInput) -> Answer:
    isin = _isin(given.text)
    stored = _with_isin(ctx, isin, given.market) if isin else []
    found = stored or ctx.data.find(isin or given.text, given.market)
    first = found[0]
    return Answer(
        headline=f"{len(found)} found. The best match is {first.name} ({first.symbol}, "
        f"{first.market}).",
        tables=[
            Table(
                title="What fits", columns=["Symbol", "Market", "Kind", "Name", "ISIN", "Industry",
                                            "Left the exchange", "Source"],
                rows=[[i.symbol, i.market, i.kind, i.name, i.isin, i.industry or i.sector,
                       i.delisted_on, i.source.provider] for i in found],
            )
        ],
        notes=[f"{isin} is not stored with any share here, so nothing proves that it belongs to "
               "the ones shown. The exchange's list of listed shares, which Finbuzz fetches "
               "once a week, names the ISIN of each."] if isin and not stored else [],
        data={"found": [i.model_dump(mode="json", exclude={"source"}) for i in found]},
        output_class="data", as_of=min(i.source.retrieved_at for i in found),
    )  # fmt: skip


def _isin(text: str) -> str:
    """The ISIN that was typed, or nothing when it is a name. Its last digit checks the others."""
    typed = "".join(text.split()).upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", typed):
        return ""
    digits = "".join(str(int(c, 36)) for c in typed)
    doubled = (int(d) * (1 + n % 2) for n, d in enumerate(reversed(digits)))
    if sum(d // 10 + d % 10 for d in doubled) % 10:
        if typed[:2] not in ISIN_LANDS or sum(c.isdigit() for c in typed) < ISIN_DIGITS:
            return ""  # A name, such as Nifty Alpha 50.
        raise CannotDo(f"{typed} is no ISIN: its last digit does not fit the others. Compare it "
                       "with your source", "isin_slip")  # fmt: skip
    return typed


def _with_isin(ctx: Context, isin: str, market: Market | None) -> list[Instrument]:
    """From what is stored. Nobody outside is asked."""
    with ctx.db.shared() as conn:
        keys = reading.look_up(conn, isin, market, MOST_FOUND)
    found = [ctx.data.instrument(symbol, market=where) for where, symbol in keys]
    return [i for i in found if i.isin == isin]


class SeriesInput(Given):
    name: str = Field(
        "", max_length=80, description="Such as in.cpi_yoy, in.repo_rate, us.10y, fx.usdinr or "
        "cot.gold. Empty: show the names of all series",
    )  # fmt: skip
    years: int = Field(5, ge=1, le=40, description="How many years to show")
    known_on: date | None = Field(
        None, description="Show only what was published by this day. Empty: today"
    )


@capability(
    id="data.series", service=SERVICE, title="Economic series",
    does="Inflation, output, policy rate, bond yields, exchange rates and futures positions, each "
    "with the day it became public", example={"name": "in.cpi_yoy"},
)  # fmt: skip
def economic(ctx: Context, given: SeriesInput) -> Answer:
    fitting = _series_called(given.name)
    if len(fitting) != 1:
        return _series_list(ctx, fitting, given.name)
    name = fitting[0]
    held = ctx.data.series(name, known_on=given.known_on)
    first = date((given.known_on or date.today()).year - given.years, 1, 1)
    points: list[Figure] = [p for p in held if p.period_end >= first] or held[-1:]
    last, unit = points[-1], points[-1].unit
    before = points[-2] if len(points) > 1 else None
    facts = [
        Fact(label="Newest value", value=last.value, unit=unit),
        Fact(label="Period it is for", value=last.period_end),
        Fact(label="Public since", value=last.known_on,
             how="a late guess" if last.known_on_guessed else "as the source says"),
    ]  # fmt: skip
    if before:
        facts.append(Fact(label="Value before", value=before.value, unit=unit))
    notes = list(getattr(held, "notes", ()))
    if any(p.known_on_guessed for p in points):
        notes.append(
            "Your file has no column known_on, so its values count as known only from the day the "
            "file was saved." if last.source.provider == "you" else
            "The source does not say when it published. We take a safe late day, so a "
            "look at the past never sees a figure too early."
        )  # fmt: skip
    step = -(-len(points) // MOST_POINTS)
    drawn = [*points[:-1][::step], last]
    return Answer(
        headline=f"{titles.of_series(name)}: {show(last.value, unit)} for the period that ended on "
        f"{day(last.period_end)}. Source: {last.source.provider}.",
        facts=facts, notes=notes,
        charts=[Chart(title=titles.of_series(name), x=[p.period_end for p in drawn],
                      series={"Value": [p.value for p in drawn]}, unit=unit)],
        tables=[Table(title="Every value, newest first", units=["", unit, ""],
                      columns=["Period ends", "Value", "Public since"],
                      rows=[[p.period_end, p.value, p.known_on]
                            for p in reversed(points[-MOST_DAYS:])])],
        data={"name": name, "unit": unit,
              "points": [[p.period_end.isoformat(), p.value, p.known_on.isoformat()]
                         for p in points]},
        output_class="data", as_of=last.known_on, market="US" if name[:3] in ("us.", "cot")
        else "IN",
    )  # fmt: skip


def _series_called(asked: str) -> list[str]:
    """The series with this name, or all whose plain name holds every word."""
    names = [*series(), "in.repo_rate"]
    asked = asked.strip().lower()
    if not asked:
        return sorted(names)
    if asked in names or re.fullmatch(r"[a-z0-9_]+(\.[a-z0-9_]+)+", asked):
        return [asked]  # It may also be a list that the user saved.
    words = [w for w in re.findall(r"[a-z0-9]+", asked) if w not in ("of", "in", "the", "rate")]
    return sorted(
        n for n in names if words and all(
            w in f"{titles.of_series(n)} {n} {n.replace('.', '')}".lower() for w in words
        )
    )  # fmt: skip


def _series_list(ctx: Context, names: list[str], asked: str) -> Answer:
    if not names:
        raise CannotDo(
            f"no series is called or described as “{asked}”. Leave the box empty to see them all",
            "unknown_series", "missing",
        )  # fmt: skip
    ctx.source(rulebook.ours("list of series"))
    held = series()
    said = f"{len(names)} series fit “{asked}”. Type the name of one." if asked.strip() else (
        f"{len(names)} series can be asked for by name.")  # fmt: skip
    return Answer(
        headline=said,
        tables=[Table(title="Series", columns=["Name", "What it is", "Source"],
                      rows=[[n, titles.of_series(n), held[n].source if n in held else "rulebook"]
                            for n in names])],
        notes=["A list of your own can be saved as var/import/series/<name>.csv with the columns "
               "date and value, and known_on for the day each value was published. Without "
               "known_on, a value counts as known only from the day the file was saved."],
        output_class="data",
    )  # fmt: skip
