"""Is the data right? Checks of prices, of index lists, of two sources and of a written report."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

from pydantic import Field, StringConstraints

from finbuzz.data import archive, panel, quality, reading, rulebook, text_checks
from finbuzz.data.contracts import BY_UNIT, Bars, DataGap, Market
from finbuzz.data.registry import ref, sources
from finbuzz.data.renames import Renames
from finbuzz.data.symbols import INDICES, clean
from finbuzz.services.data_look import SERVICE, day, is_old
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Given, Table, capability

Symbol = Annotated[str, StringConstraints(min_length=1, max_length=40)]
VERDICTS = {"good": "good", "look": "usable, look at the hints", "do not use": "do not use"}
MOST_FAULTS = 200
SAVED_BY_YOU = "nse_files"
SECOND_SOURCE = (
    "The second source is NSE's own daily prices, which Finbuzz fetches by itself each evening. "
    "Even one day is compared. FYERS and Angel One count too once they have a key in .env."
)


class HealthInput(Given):
    symbols: list[Symbol] = Field(min_length=1, max_length=50, description="Shares or indices, one "
                                  "on each line, such as INFY")  # fmt: skip
    market: Market = Field("IN", description="IN: India. US, CRYPTO, FX, GLOBAL: the others")
    years: int = Field(3, ge=1, le=20, description="How many years to look back")


@capability(
    id="data.health", service=SERVICE, title="Price data health",
    does="Looks for missing days, impossible prices, splits that nobody corrected, repeated rows, "
    "very large moves and prices that are too old", items=("X-AT-062",),
    example={"symbols": ["INFY", "TCS"], "years": 3},
)  # fmt: skip
def health(ctx: Context, given: HealthInput) -> Answer:
    start = date.today() - timedelta(365 * given.years)
    symbols = list(dict.fromkeys(given.symbols))
    found, gaps = ctx.data.many_bars(symbols, start, market=given.market)
    if not found:
        raise next(iter(gaps.values()))
    notes: list[str] = []
    days = _open_days(ctx, start, given.market, notes)
    found = {s: _without_closed_days(bars, days, notes) for s, bars in found.items()}
    judged = {s: _judge(ctx, s, bars, days, start) for s, bars in found.items()}
    count = {v: sum(j.verdict == v for j in judged.values()) for v in VERDICTS}
    faults = [[s, f.day, f.kind, f.how_bad, f.text] for s, j in judged.items() for f in j.faults]
    faults += [[s, d, "gap", "look", "no price although the market was open"]
               for s, j in judged.items() for d in j.missing[:20]]  # fmt: skip
    notes += [f"{s}: {gap.reason}" for s, gap in gaps.items()]
    notes += [n for bars in found.values() for n in bars.notes]
    whole = not gaps and days is not None
    return Answer(
        headline=f"{count['good']} of {len(symbols)} are good, {count['look']} need a look, "
        f"{count['do not use']} should not be used"
        + (f" and {len(gaps)} have no prices." if gaps else "."),
        facts=[
            Fact(label="Checked", value=len(found)), Fact(label="Good", value=count["good"]),
            Fact(label="To look at", value=count["look"]),
            Fact(label="Not to be used", value=count["do not use"]),
            Fact(label="Without prices", value=len(gaps)),
        ],
        tables=[
            Table(title="Each one", units=["", "", "", "", "%", "", ""],
                  columns=["Symbol", "Verdict", "First day", "Last day", "Days with a price",
                           "Missing days", "Source"],
                  rows=[[s, VERDICTS[j.verdict], found[s].rows[0].day, found[s].last.day,
                         round(j.coverage * 100, 2) if days is not None else None,
                         len(j.missing) if days is not None else None, found[s].source.provider]
                        for s, j in judged.items()]),
            Table(title="What was seen", columns=["Symbol", "Day", "Kind", "How bad", "What"],
                  rows=faults[:MOST_FAULTS]),
        ],
        notes=[*notes, "A large move can be real. Compare its day with the news."],
        data={"verdicts": {s: j.verdict for s, j in judged.items()},
              "missing": sorted(gaps)},
        status="ok" if whole else "partial", reason_code="" if whole else "not_all_checked",
        as_of=min(b.last.day for b in found.values()), market=given.market,
    )  # fmt: skip


def _without_closed_days(bars: Bars, days: list[date] | None, notes: list[str]) -> Bars:
    """Some sources write the last price down again on a holiday. Nobody could trade then."""
    known = set(days or [])
    extra = [r.day for r in bars.rows if r.volume == 0 and known
             and min(known) <= r.day <= max(known) and r.day not in known]  # fmt: skip
    if not extra or len(extra) == len(bars.rows):
        return bars
    listed = ", ".join(map(day, extra[:5])) + (" and others" if len(extra) > 5 else "")
    notes.append(f"{bars.symbol}: the source also has a row without a trade for {listed}, when the "
                 "exchange was closed. It was not counted.")  # fmt: skip
    rows = tuple(r for r in bars.rows if r.day not in extra)
    return bars.model_copy(update={"rows": rows})


def _open_days(ctx: Context, start: date, market: Market, notes: list[str]) -> list[date] | None:
    try:
        days = ctx.data.trading_days(start, date.today() - timedelta(1), market=market)
    except DataGap as gap:
        notes.append(f"Missing days were not looked for: {gap.reason}.")
        return None
    notes += getattr(days, "notes", ())
    return days


def _judge(
    ctx: Context, symbol: str, bars: Bars, days: list[date] | None, start: date
) -> quality.Judged:
    market = bars.market
    try:
        acts = ctx.data.actions(symbol, market=market)
    except DataGap:
        acts = []
    known = [a.ex_day for a in acts if a.kind in ("split", "bonus")]
    try:
        about = ctx.data.instrument(symbol, market=market)
        listed, traded = about.listed_on, about.kind in BY_UNIT
    except DataGap:
        listed, traded = None, market in ("IN", "US") and bars.symbol not in INDICES
    # A share that is not traded any more lacks no day after its last one.
    asked = [d for d in days or [] if bars.ended is None or d <= bars.ended]
    judged = quality.judge(bars.rows, asked, known, max(start, listed or start), traded)
    if days is None:
        unsure = quality.Fault("gap", quality.LOOK, None, "nobody could look for missing days")
        judged = judged._replace(faults=[*judged.faults, unsure])
    if not bars.adjusted:
        text = "a split or bonus in this time may be missing, so old prices may not fit"
        unsure = quality.Fault("split", quality.LOOK, None, text)
        judged = judged._replace(faults=[*judged.faults, unsure])
    if bars.ended:
        gone = quality.Fault("ended", quality.LOOK, bars.ended, "its last day on the exchange")
        judged = judged._replace(faults=[*judged.faults, gone])
    elif is_old(bars, None):
        late = quality.Fault("old", quality.SERIOUS, bars.last.day, "no price since this day")
        judged = judged._replace(faults=[*judged.faults, late])
    return judged


class CompareInput(Given):
    symbol: Symbol = Field(description="One share, such as INFY")
    market: Market = Field("IN", description="IN: India. US, CRYPTO, FX, GLOBAL: the others")
    days: int = Field(365, ge=5, le=3650, description="How many days to look back")
    limit: float = Field(0.5, gt=0, le=50, description="Name days on which two sources differ by "
                         "more than this, in percent")  # fmt: skip


@capability(
    id="data.compare_sources", service=SERVICE, title="Compare the sources",
    does="Closing prices of one share from every source that is set up, and the days on which they "
    "disagree", example={"symbol": "INFY"},
)  # fmt: skip
def compare(ctx: Context, given: CompareInput) -> Answer:
    start = date.today() - timedelta(given.days)
    found, gaps = ctx.data.by_source(given.symbol, start, market=given.market)
    if SAVED_BY_YOU in gaps and (few := _saved_days(ctx, given, start)):
        found = {**found, SAVED_BY_YOU: few}
    silent = [[_named(s), gap.reason] for s, gap in gaps.items() if s not in found]
    if not found:
        raise DataGap("no_prices", "; ".join(f"{s}: {why}" for s, why in silent), "provider_error")
    first, *others = found
    rows, summary, shared = [], [[_named(first), found[first].rows[0].day, found[first].last.day,
                                  len(found[first].rows), None, None]], set()  # fmt: skip
    for name in others:
        one, other = found[first].rows, found[name].rows
        apart = quality.differences(one, other, given.limit / 100)
        both = {r.day for r in one} & {r.day for r in other}
        shared |= both
        summary.append([_named(name), other[0].day, other[-1].day, len(other), len(both),
                        len(apart) if both else None])  # fmt: skip
        rows += [[d.day, _named(first), d.one, _named(name), d.other, round(d.percent, 3)]
                 for d in apart]  # fmt: skip
    days_apart = len({r[0] for r in rows})
    why = "" if shared else "no_common_day" if others else "one_source"
    said = {
        "one_source": f"One source only: {_named(first)}. There is nothing to compare it with.",
        "no_common_day": f"{len(found)} sources answered, but not for the same days, so nothing "
        "was compared.",
    }.get(why) or (
        f"{len(found)} sources answered. They disagree on {days_apart} of {len(shared)} days that "
        f"they have in common, by more than {given.limit:g}%."
    )
    return Answer(
        headline=said,
        facts=[Fact(label="Sources that answered", value=len(found)),
               Fact(label="Days on which they disagree", value=None if why else days_apart)],
        tables=[
            Table(title="Sources", columns=["Source", "First day", "Last day", "Days",
                                            "Days in common", "Days apart"], rows=summary),
            Table(title="Disagreements", rows=rows[:MOST_FAULTS],
                  columns=["Day", "Source", "Close", "Other source", "Close there", "Apart"],
                  units=["", "", found[first].currency, "", found[first].currency, "%"]),
            Table(title="Sources without an answer", columns=["Source", "Why"], rows=silent),
        ],
        notes=["Prices as they were traded, before any correction for splits.",
               *([SECOND_SOURCE] if why and given.market == "IN" else []),
               *dict.fromkeys(n for b in found.values() for n in b.notes)],
        data={"answered": list(found), "apart": len(rows), "compared_days": len(shared)},
        status="partial" if why else "ok", reason_code=why,
        as_of=min(b.last.day for b in found.values()), market=given.market,
    )  # fmt: skip


def _named(source: str) -> str:
    return sources()[source].title if source in sources() else source


def _saved_days(ctx: Context, given: CompareInput, start: date) -> Bars | None:
    """A few files are no archive that a test could use, but each day in them can be compared."""
    if given.market != "IN":
        return None
    asked = clean(given.symbol)
    with ctx.db.shared() as conn:
        symbol, _ = Renames(conn, [asked]).today(asked, date.today())
        spans = Renames(conn, [symbol]).spans(symbol)
        held = reading.prices(conn, SAVED_BY_YOU, "IN", [n.name for n in spans], start,
                              date.today(), None)  # fmt: skip
        came = [at for _, at in reading.last_days(conn, SAVED_BY_YOU, "IN", list(held)).values()]
        days = archive.days(conn)
        old = archive.prices(conn, archive.lines(conn, [symbol], days), start, date.today())
        if old:
            came.append(archive.newest(conn))
    by_day = {b.day: b for b in old.get(symbol, [])}
    by_day |= {b.day: b for n in spans for b in held.get(n.name, []) if n.holds(b.day)}
    rows = [by_day[d] for d in sorted(by_day)]
    if not rows:
        return None
    at = max(came)
    return Bars(symbol=symbol, market="IN", currency="INR", adjusted=False, rows=tuple(rows),
                source=ctx.source(ref(SAVED_BY_YOU, f"prices:{symbol}", at)),
                notes=(f"{_named(SAVED_BY_YOU)}: only the {len(rows)} days that are here.",),
                )  # fmt: skip


class PanelInput(Given):
    index: str = Field("NIFTY50", max_length=30, description="Index whose members a test will use")
    start: date = Field(description="First day of the test")
    end: date | None = Field(None, description="Last day. Empty: the last trading day")


@capability(
    id="data.panel_check", service=SERVICE, title="Fit for a backtest?",
    does="Compares the members an index had on each day with the prices that are there, so that "
    "today's list, a vanished company or a missed split cannot flatter a test",
    items=("skill:data-quality-checker",), slow=True,
    example={"index": "NIFTY50", "start": "2025-01-01", "end": "2025-06-30"},
)  # fmt: skip
def panel_check(ctx: Context, given: PanelInput) -> Answer:
    end = min(given.end or date.today(), date.today() - timedelta(1))
    days = ctx.data.trading_days(given.start, end)
    if not days:
        raise CannotDo("There is no trading day in that time")
    # The list is looked up on the first trading day of each month.
    firsts = [d for n, d in enumerate(days) if n == 0 or d.month != days[n - 1].month]
    ctx.progress("Reading the members of each month")
    roster = {d: frozenset(i.symbol for i in ctx.data.members(given.index, d)) for d in firsts}
    everyone = sorted(frozenset().union(*roster.values()))
    ctx.progress("Reading the prices")
    found, gaps = ctx.data.many_bars(everyone, given.start, end)
    result = panel.check(days, roster, {s: b.rows for s, b in found.items()},
                         [s for s, b in found.items() if not b.adjusted])  # fmt: skip
    blocked = result.status == "INSUFFICIENT_DATA"
    # Two things can never be checked here, so the best answer is a warning and not a pass.
    status = result.status if blocked else "WARN"
    says = (
        "Do not test on this data. A result would say nothing."
        if blocked else "The prices and member lists fit together. Nobody checked when each change "
        "of the index was announced, nor what holders of a vanished company got back."
    )  # fmt: skip
    seen = sum(n for _, _, n in result.coverage)
    wanted = sum(n for _, n, _ in result.coverage)
    return Answer(
        headline=f"{status}: {says}",
        facts=[
            Fact(label="Prices that are there", value=round(100 * seen / wanted, 3), unit="%",
                 how="members with a price on their days / all members on their days"),
            Fact(label="Trading days", value=len(days), unit="days"),
            Fact(label="Members at any time", value=len(everyone)),
            Fact(label="Members without any price", value=len(gaps)),
        ],
        tables=[Table(title="Findings", columns=["Finding", "Stops a test", "What", "Examples"],
                      rows=[[f.code, f.blocks, f.text, "; ".join(f.examples)]
                            for f in result.findings])],
        charts=[Chart(title="Members with a price", unit="%", x=[d for d, _, _ in result.coverage],
                      series={"Part": [100 * n / m if m else None
                                       for _, m, n in result.coverage]})],
        notes=[
            *getattr(days, "notes", ()),
            "Not checked: the day on which each change of the index was announced, and what the "
            "holders of a vanished company got back. The source of the list does not say it.",
            "The limits are upstream's, made for US shares: 98% of the members each day, 95% of "
            "the days of each member, 1% of the members leaving each year.",
        ],
        data={"status": status, "findings": [f.code for f in result.findings],
              "gate_flags": ["announcement_unchecked", "last_value_unchecked"],
              "missing": sorted(gaps)},
        as_of=days[-1],
    )  # fmt: skip


class TextInput(Given):
    text: str = Field(min_length=1, max_length=200_000, description="The report, as text or "
                      "Markdown")  # fmt: skip
    written_on: date | None = Field(None, description="The day it was written, for dates without a "
                                    "year")  # fmt: skip


@capability(
    id="data.text_check", service=SERVICE, title="Check a written report",
    does="Hints at a price of the wrong instrument, a weekday that does not fit its date, weights "
    "that do not add up to 100% and figures without a unit",
    items=("skill:data-quality-checker",),
    example={"text": "Results on Friday, 24 December 2026. NIFTY50 closed at 2,510.40.",
             "written_on": "2026-12-20"},
)  # fmt: skip
def text_check(ctx: Context, given: TextInput) -> Answer:
    ctx.own("your text")
    ctx.source(rulebook.ours("text checks"))
    slips = text_checks.check(given.text, given.written_on)
    count = {level: sum(s.level == level for s in slips) for level in ("ERROR", "WARNING", "INFO")}
    return Answer(
        headline=f"{len(slips)} hints: {count['ERROR']} errors, {count['WARNING']} warnings, "
        f"{count['INFO']} remarks." if slips else "Nothing was noticed.",
        facts=[Fact(label="Errors", value=count["ERROR"]),
               Fact(label="Warnings", value=count["WARNING"]),
               Fact(label="Remarks", value=count["INFO"])],
        tables=[Table(title="Hints", columns=["Line", "How sure", "Kind", "What"],
                      rows=[[s.line, s.level, s.kind, s.text] for s in slips[:MOST_FAULTS]])],
        notes=["Only these usual slips are looked for. No price or fact is compared with the "
               f"market. As of {day(date.today())}, texts in English only."],
        data={"hints": [s._asdict() for s in slips[:MOST_FAULTS]]},
    )  # fmt: skip
