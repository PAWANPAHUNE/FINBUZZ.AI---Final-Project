"""Warning flags for small companies, before anybody looks at how good they seem."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from finbuzz.data.contracts import Bars
from finbuzz.services.kit import Answer, Context, Fact, Table, capability
from finbuzz.services.screens.common import BANDS, SERVICE, ListInput, load
from finbuzz.services.screens.measures import MEASURES, Share, Unknown, measure
from finbuzz.services.theses.store import Symbol

DAYS = 120
LIMIT_DAYS = 5
"""So many closes at a daily limit in the last 120 sessions are a flag. Our choice."""


class SafetyInput(ListInput):
    least_turnover: Decimal = Field(
        Decimal(1), gt=0, le=10_000, description="Least money traded a day, in crore"
    )
    most_debt: Decimal = Field(
        Decimal(1), gt=0, le=100, description="Most debt for each rupee of equity"
    )
    under_watch: list[Symbol] = Field(
        [], max_length=3000,
        description="Symbols on the exchange's surveillance lists (ASM, GSM), copied by you from "
        "its website. Empty: not checked",
    )  # fmt: skip


@capability(
    id="screens.safety", service=SERVICE, title="Small company safety filter",
    does="Flags thin trading, days at the daily limit, high debt, losses and exchange "
    "surveillance, and says what could not be checked", items=("N-05",), slow=True,
    example={"symbols": ["INFY", "TCS"]},
)  # fmt: skip
def safety(ctx: Context, given: SafetyInput) -> Answer:
    world = load(ctx, given, DAYS + 1, least=21, whole=DAYS)
    days = ctx.data.trading_days(
        min(b.rows[0].day for b in world.bars.values()), world.day, market=given.market
    )
    rows, flagged, unknown = [], {}, {}
    for symbol, bars in world.bars.items():
        flags, lost = _flags(Share(symbol, given.market, bars, ctx), given, list(days))
        flagged[symbol], unknown[symbol] = flags, lost
        rows.append([symbol, len(flags), "; ".join(flags) or "no flag found", "; ".join(lost)])
    rows.sort(key=lambda r: (-r[1], r[0]))
    bad, open_ = sum(map(bool, flagged.values())), sum(map(bool, unknown.values()))
    notes = [
        "No flag is no proof of safety: it only means that these few checks found nothing.",
        f"A close exactly 5, 10 or 20% away from the day before, at the edge of the day, counts "
        f"as a day at the limit. {LIMIT_DAYS} such days or more are a flag. This and the other "
        "lines are our choice.", *world.notes,
    ]  # fmt: skip
    if not given.under_watch:
        notes.insert(0, "Exchange surveillance was not checked: you gave no list. NSE shows it "
                     "under Regulations, Surveillance.")  # fmt: skip
    unsure = f" For {open_} a check could not be done." if open_ else ""
    if not given.under_watch:
        unsure += " The surveillance lists of the exchange were not checked."
    part = world.limits or ({"status": "partial", "reason_code": "not_all_checked"} if open_ or
                            not given.under_watch else {})  # fmt: skip
    return Answer(
        headline=f"{bad} of {len(rows)} shares have at least one warning flag on "
        f"{world.day:%d %b %Y}.{unsure}{world.rest}",
        facts=[*world.facts(), Fact(label="With a flag", value=bad),
               Fact(label="With a check that could not be done", value=open_)],
        tables=[Table(title="Most flags first",
                      columns=["Share", "Flags", "Which", "Could not be checked"], rows=rows),
                *world.tables()],
        notes=notes, output_class="security_opinion", as_of=world.day, market=given.market,
        data={"day": world.day, "flags": flagged, "unknown": unknown, "left_out": world.left},
        **part,
    )  # fmt: skip


def _flags(share: Share, given: SafetyInput, days: list) -> tuple[list[str], list[str]]:
    flags, lost = [], []

    def check(name: str, bad, says: str) -> None:
        value, why = measure(share, name)
        if value is None:
            lost.append(f"{MEASURES[name].title.lower()}: {why}")
        elif bad(value):
            flags.append(says.format(value))

    check("turnover_crore", lambda v: v < given.least_turnover, "only {:.2f} crore traded a day")
    if (still := _still(share.bars, days)) >= 3:
        flags.append(f"no trade on {still} of the last {DAYS} days")
    if (at := limit_days(share.bars)) >= LIMIT_DAYS:
        flags.append(f"{at} closes at a daily limit")
    check("debt_to_equity", lambda v: v > given.most_debt, "debt is {:.2f} times the equity")
    try:
        if share.figure("net_profit") < 0:
            flags.append("a loss in the last year")
        if share.figure("operating_cash_flow") < 0:
            flags.append("the business used up cash in the last year")
    except Unknown as missing:
        lost.append(f"profit and cash: {missing}")
    if share.symbol in given.under_watch:
        flags.append("on the surveillance list you gave")
    return flags, lost


def limit_days(bars: Bars) -> int:
    rows, count = bars.rows[-DAYS - 1 :], 0
    for before, day in zip(rows, rows[1:], strict=False):
        move = 100 * (day.close / before.close - 1)
        edge = day.high if move > 0 else day.low
        near = any(abs(abs(move) - band) <= 0.15 for band in BANDS)
        count += near and day.close == edge
    return count


def _still(bars: Bars, days: list) -> int:
    traded = {r.day for r in bars.rows if r.volume > 0}
    first = bars.rows[0].day
    return sum(d not in traded for d in days[-DAYS:] if d >= first)
