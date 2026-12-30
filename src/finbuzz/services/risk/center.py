"""One page with the state of all your risk: what stops you, what you hold, what comes up."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, MONEY, SERVICE, Market
from finbuzz.services.risk.exposure import count_passed, passed_tables
from finbuzz.services.saving import local_day, readable
from finbuzz.services.theses import store
from finbuzz.services.words import many


class CenterInput(Given):
    portfolio: str = Field(
        "", max_length=60, json_schema_extra={"widget": "portfolio"},
        description="Saved portfolio whose exposure is shown. Left empty, the trades of your "
        "journal are",
    )  # fmt: skip
    cash: Decimal | None = Field(
        None, ge=0, description="Money not invested. Left empty, the money saved with the portfolio"
    )
    market: Market = MARKET


@capability(
    id="risk.center", service=SERVICE, title="Risk center",
    does="Shows on one page your stops, open risk, exposure, coming events and reviews due",
    items=("X-DIV-17",), private=True, example={"cash": 100000},
)  # fmt: skip
def center(ctx: Context, given: CenterInput) -> Answer:
    with ctx.space() as conn:
        rows = [readable(r) for r in store.listing(conn, statuses=store.OPEN, market=given.market)]
        due = [r["symbol"] for r in store.due(conn, local_day(given.market))
               if r["market"] == given.market]  # fmt: skip
    ctx.own("your trade journal")
    gaps: dict[str, str] = {}
    unproven: list[str] = []

    def part(name: str, do: Callable[[], Answer]) -> dict | None:
        """One missing part must not hide the others, but it must be named."""
        try:
            made = do()
        except (DataGap, CannotDo) as gap:
            gaps[name] = gap.reason
            return None
        if made.status != "ok":
            unproven.extend(f"{name}: {note}" for note in made.notes)
        return made.data

    switch = part("Stop switch", lambda: ctx.call("risk.switch"))
    stop = part("Loss stop", lambda: ctx.call("risk.loss_stop", market=given.market))
    long = [r for r in rows if not r["short"] and r["point_value"] == 1]
    symbols = sorted({r["symbol"] for r in rows})
    shown = exposed = events = None
    if given.portfolio:
        exposed = part("Exposure", lambda: _of_portfolio(ctx, given))
        symbols = sorted({*symbols, *(exposed["symbols"] if exposed else [])})
    elif long:
        shown = [{"symbol": r["symbol"], "quantity": r["quantity"],
                  "average_cost": r["average_entry"], "sector": r["about"].get("sector", "")}
                 for r in long]  # fmt: skip
        exposed = part("Exposure", lambda: ctx.call(
            "risk.exposure", holdings=shown, cash=given.cash, market=given.market))  # fmt: skip
    if symbols:
        events = part("Events", lambda: ctx.call(
            "risk.events", symbols=symbols, market=given.market))  # fmt: skip
    risks, bare = open_risk(rows)
    money = MONEY[given.market]
    state = stop["decision"] if stop else "not known"
    passed = exposed["passed"] if exposed else []
    mine, usual = count_passed(passed)
    facts = [
        Fact(label="Loss stop", value=state),
        Fact(label="Orders by programs stopped", value=not (switch and switch["allowed"])),
        Fact(label="Open trades", value=len(rows)),
        _at_the_stops(risks, bare, money),
        Fact(label="Open trades without a stop", value=len(bare)),
        Fact(label="Limits broken", value=mine if exposed else None, how="your own limits"),
        Fact(label="Usual marks exceeded", value=usual if exposed else None,
             how="common habits, for what you have set no limit for"),
        Fact(label="Shares with an event soon",
             value=len(events["with_event"]) if events else None),
        Fact(label="Reviews due", value=len(due)),
    ]  # fmt: skip
    outside = len(rows) - len(long)
    return Answer(
        headline=f"{many(len(rows), 'open trade')}. Loss stop: {state.replace('_', ' ').lower()}.",
        facts=facts,
        tables=[
            *([Table(title="Why the loss stop says so", columns=["Reason"],
                     rows=[[r] for r in stop["reasons"]])] if stop and stop["reasons"] else []),
            Table(title="Open trades", units=["", "", money, money, money],
                  columns=["Symbol", "Held", "Entry", "Stop", "Loss at the stop"],
                  rows=[[r["symbol"], r["quantity"], r["average_entry"], r["stop"] or "none",
                         risks.get(r["id"])] for r in rows]),
            *[t for t in passed_tables(passed) if t.rows],
        ],
        notes=[*(f"{name} is missing: {why}." for name, why in gaps.items()), *unproven,
               *([f"No stop: {', '.join(bare)}."] if bare else []),
               *([f"{outside} short or futures trades are not in the exposure."]
                 if outside and not given.portfolio else []),
               "The open trades are those of your journal, and the exposure is that of the saved "
               "portfolio." if given.portfolio else "Only trades in your journal are here."],
        status="partial" if gaps or unproven else "ok",
        reason_code="part_missing" if gaps else "not_verified" if unproven else "",
        as_of=local_day(given.market), market=given.market,
        data={"switch": switch, "loss_stop": stop, "exposure": exposed, "events": events,
              "open_risk": risks, "without_stop": bare, "reviews_due": due, "gaps": gaps},
    )  # fmt: skip


def _of_portfolio(ctx: Context, given: CenterInput) -> Answer:
    """This page has one market. Shares of another one are not in its calendar or its money."""
    made = ctx.call("risk.exposure", portfolio=given.portfolio, cash=given.cash)
    if made.data["market"] != given.market:
        raise CannotDo(f"{given.portfolio} has holdings of another market than this page. Choose "
                       "the same market for both", "other_market")  # fmt: skip
    return made


def _at_the_stops(risks: dict[str, float], bare: list[str], money: str) -> Fact:
    """A trade without a stop can lose more than any other, so it must not read as no loss."""
    how = "(entry - stop) x shares; a stop above the entry counts as zero"
    label, value = "Loss if every stop is hit", round(sum(risks.values()), 2)
    if bare and not risks:
        return Fact(label=label, value="not known", how="No open trade has a stop")
    if bare:
        label = f"Loss at the stops of {len(risks)} of {len(risks) + len(bare)} trades"
        how += ". The others have no stop, so their loss is not in it"
    return Fact(label=label, value=value, unit=money, how=how)


def open_risk(rows: list[dict]) -> tuple[dict[str, float], list[str]]:
    """Money lost by each open trade at its stop, and the trades that have none."""
    risks, bare = {}, []
    for r in rows:
        if r["stop"] is None:
            bare.append(r["symbol"])
            continue
        gap = (r["average_entry"] - r["stop"]) * (-1 if r["short"] else 1)
        risks[r["id"]] = round(max(gap, 0) * r["quantity"] * r["point_value"], 2)
    return risks, bare
