"""The results of several screens side by side: which share was found by which."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens.common import SERVICE, Market
from finbuzz.services.theses.store import Symbol

MOST = 60
SAME_PRICES = (
    "Found by several screens is no stronger proof: most of them look at the same prices of the "
    "same days. It only tells where to look first."
)


class Found(Given):
    by: str = Field(min_length=1, max_length=60, description="Name of the screen")
    symbols: Annotated[list[Symbol], Field(max_length=1000)] | None = Field(
        None, description="Shares it found. Leave it out if the screen did not run"
    )


class ShortlistInput(Given):
    found: list[Found] = Field(
        min_length=1, max_length=12, description="Each screen with the shares it found"
    )
    chosen: Symbol | None = Field(
        None, description="A share you have in mind: the first line says which screens found it"
    )
    market: Market = Field("IN", description="IN for India, US for the United States")


@capability(
    id="screens.shortlist", service=SERVICE, title="Shortlist of several screens",
    does="Puts the results of several screens side by side: which share was found by which screen, "
    "and which screens did not run", items=("X-WF-05",),
    example={"found": [{"by": "Contraction", "symbols": ["INFY", "TCS"]},
                       {"by": "Strength", "symbols": ["INFY"]}]},
)  # fmt: skip
def shortlist(ctx: Context, given: ShortlistInput) -> Answer:
    names = [f.by for f in given.found]
    if len(set(names)) < len(names):
        raise CannotDo("two screens have the same name", "found")
    ran = {f.by: set(f.symbols) for f in given.found if f.symbols is not None}
    lost = [f.by for f in given.found if f.symbols is None]
    if not ran:
        raise CannotDo(f"none of these screens gave a result: {', '.join(lost)}", "no_screen")
    ctx.own("the lists you gave" if not ctx.sources else "the choice of screens")
    by = {s: [n for n, held in ran.items() if s in held] for s in set().union(*ran.values())}
    order = sorted(by, key=lambda s: (-len(by[s]), s))
    tables = [Table(
        title="Shares, those found most often first",
        columns=["Share", "Found by", *ran],
        rows=[[s, len(by[s]), *("yes" if n in by[s] else "" for n in ran)] for s in order[:MOST]],
    )] if order else []  # fmt: skip
    notes = [SAME_PRICES] if len(ran) > 1 and order else []
    if len(order) > MOST:
        notes.append(f"{len(order) - MOST} more shares are not shown.")
    return Answer(
        headline=_first(given.chosen, by, ran, order)
        + (f" Not looked at: {', '.join(lost)} gave no result." if lost else ""),
        facts=[Fact(label="Screens that gave a result", value=len(ran)),
               Fact(label="Shares found", value=len(order)),
               *(Fact(label=f"Found by {n}", value=len(held)) for n, held in ran.items())],
        tables=tables, notes=notes, output_class="security_opinion", market=given.market,
        data={"fits": order, "found_by": {s: by[s] for s in order}, "not_run": lost,
              "chosen": given.chosen, "chosen_by": by.get(given.chosen, [])},
        status="partial" if lost else "ok", reason_code="screens_left_out" if lost else "",
    )  # fmt: skip


def _first(chosen: str | None, by: dict, ran: dict, order: list[str]) -> str:
    count = f"{len(ran)} screen{'s' if len(ran) > 1 else ''}"
    if chosen:
        found = by.get(chosen, [])
        return f"{chosen} was found by {len(found)} of {count}" + (
            f": {', '.join(found)}." if found else "."
        )
    if not order:
        return f"No share was found by any of {count}."
    several = sum(len(v) > 1 for v in by.values())
    more = f", {several} of them by more than one" if len(ran) > 1 else ""
    return f"{len(order)} shares were found by {count}{more}."
