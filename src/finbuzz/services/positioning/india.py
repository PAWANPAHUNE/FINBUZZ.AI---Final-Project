"""Who holds Indian index futures: foreign investors, funds, brokers and everybody else."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Chart, Context, Fact, Table, capability
from finbuzz.services.market.saves import POSITIONS
from finbuzz.services.positioning.crowded import (
    ALONE,
    FEWEST,
    SESSIONS,
    Edges,
    Reading,
    held,
    read_india,
)
from finbuzz.services.positioning.markets import SERVICE
from finbuzz.services.saving import local_day
from finbuzz.services.words import show

Group = Literal["fii", "client", "pro", "dii"]
GROUPS: dict[Group, str] = {
    "fii": "Foreign investors (FII)", "client": "Clients of brokers (mostly private people)",
    "pro": "Brokers for themselves", "dii": "Indian funds and insurers (DII)",
}  # fmt: skip


class IndiaInput(Edges):
    group: Group = Field("fii", description="The group whose crowding counts: fii, client (mostly "
                         "private people), pro (brokers) or dii (Indian funds)")  # fmt: skip
    sessions: int = Field(
        SESSIONS, ge=FEWEST, le=1500, description="Compare with this many saved days; 250 are "
        "about a year"
    )  # fmt: skip
    on: date | None = Field(
        None, description="Look back: only files up to this day count. Empty: today"
    )


@capability(
    id="positioning.india", service=SERVICE, title="Who holds index futures in India",
    does="How long or short foreign investors, funds, brokers and private people are in Indian "
    "index futures, and whether a group is crowded, from NSE's daily files",
    items=("X-AT-011",), example={"group": "fii", "sessions": 120},
)  # fmt: skip
def india(ctx: Context, given: IndiaInput) -> Answer:
    if given.on and given.on > local_day("IN"):
        raise CannotDo("the day to look back to is still ahead")
    found: dict[str, Reading] = {}
    missing = []
    for group, title in GROUPS.items():
        try:
            found[group] = read_india(ctx, group, given.on, given, given.sessions)
        except DataGap as gap:
            if group == given.group:
                raise DataGap(gap.reason_code, f"{gap.reason}. {POSITIONS}") from gap
            missing.append(f"{title}: {gap.reason}.")
    mine, title = found[given.group], GROUPS[given.group]
    where = f"place {show(round(mine.index, 1))} of 100 among the last {len(mine.history)} days"
    said = f"crowded {mine.side}" if mine.side else "not crowded"
    part = show(round(mine.share, 1))
    return Answer(
        headline=f"{title}: {part}% of their index futures are long, {where}: {said}.",
        facts=[
            Fact(label="Part that is long", value=round(mine.share, 1), unit="%",
                 how="long / (long + short) contracts of all index futures"),
            Fact(label="Place", value=round(mine.index, 1), unit="of 100"),
            Fact(label="Net contracts", value=round(mine.net), how="long - short"),
            Fact(label="Day of the file", value=mine.day),
        ],
        tables=[Table(
            title="The four groups", units=["", "%", "of 100", "", "", ""],
            columns=["Group", "Part that is long", "Place", "Net contracts",
                     "Change since the file before", "Crowd"],
            rows=[[GROUPS[g], round(r.share, 1), round(r.index, 1), round(r.net),
                   None if r.change is None else round(r.change), r.side or "no"]
                  for g, r in found.items()],
        )],
        charts=[Chart(
            title="Part of index futures that is long", unit="%",
            x=[f"{d:%Y-%m-%d}" for d, _ in mine.history],
            series={title: [round(v, 2) for _, v in mine.history]},
        )],
        notes=[
            "The exchange gives one sum for all index futures, not one for each index. For every "
            "buyer there is a seller, so the four groups together are always even.",
            "A percentage is compared and not the number of contracts, because the lot size has "
            "changed several times.", ALONE, *held(len(mine.history), given.sessions), *missing,
        ],
        data={"side": mine.side, "index": round(mine.index, 1), "long_part": round(mine.share, 2),
              "net": mine.net, "group": given.group},
        status="partial" if missing else "ok", reason_code="groups_missing" if missing else "",
        as_of=mine.day, market="IN",
    )  # fmt: skip
