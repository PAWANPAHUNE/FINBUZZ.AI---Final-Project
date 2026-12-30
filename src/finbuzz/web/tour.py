"""What the guide of the app reads: the figures of the relief, and the texts of the features.

The relief shows no figure of its own kind. Its newest week is the column "Ahead of the Nifty 50
over 3 months" of a saved answer of `sectors.rotation`; the weeks before are the same sum over the
closing prices that this answer was made from. When the two do not agree there is no relief.
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

import psycopg
import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from finbuzz.data import reading
from finbuzz.data.contracts import Bar
from finbuzz.data.order import settled
from finbuzz.data.price_book import OLD_AFTER
from finbuzz.data.registry import sources
from finbuzz.finance.sectors import SPANS
from finbuzz.harness import runs
from finbuzz.services import registry
from finbuzz.services.market.common import INDICES
from finbuzz.services.sectors.rotation import MAIN, SECTORS
from finbuzz.web import after
from finbuzz.web.session import ApiUser, Db

router = APIRouter(prefix="/api/tour")
ROTATION = "sectors.rotation"
WEEKS = 26
FEWEST_WEEKS = 8
"""Fewer give no picture of a course. Our own choice."""
STEP, SPAN = SPANS["week"], SPANS["quarter"]
APART = timedelta(7)
"""How far the first day of a sector may be from that of the Nifty 50. More is a hole."""
SAME = 0.011
"""Both are rounded to two places."""
YEARS_READ = timedelta(400)
PRICES = "prices:"

NOT_YET = "The sectors have not been worked out yet"
NOT_KEPT = (
    "The closing prices behind the last answer are not kept here, so its weeks cannot be drawn"
)
CHANGED = "The source changed its prices since the last answer, so the two do not agree"
TOO_SHORT = "There are not enough weeks of prices before that day"


TEXTS = Path(__file__).parents[3] / "docs/handover/jobs/core-features.yaml"
"""The one source for the guide and for the video."""


class BuiltWith(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    why: str
    where: list[str]
    """`path:word`, the file under src/finbuzz and a word in it that shows the use. For the test."""


class Feature(BaseModel):
    key: str
    title: str
    promise: str
    services: list[str]
    example: str
    example_note: str = ""
    first: str = ""
    """What makes the record that the example reads."""
    try_with: dict = {}
    """Values of the example that differ from those of its service (web/trying.py)."""
    try_file: str = ""
    """The made-up document that the example reads, in web/examples."""
    give: list[str]
    get: list[str]
    how: list[str]
    also: list[str]
    agent_task: after.AgentTask
    next: tuple[after.Next, ...]
    built_with: list[BuiltWith]
    limits: list[str]


NOT_SHOWN = {"services", "built_with", "first", "agent_task", "next", "try_with", "try_file"}
"""Shown in a form of their own, or needed here only."""


@cache
def features() -> list[Feature]:
    return [Feature(**one) for one in yaml.safe_load(TEXTS.read_text(encoding="utf-8"))]


@router.get("")
def guide(user: ApiUser) -> dict:
    """Every feature with its texts, and which of its services are in this build."""
    try:
        found = features()
    except OSError:
        raise HTTPException(503, "the texts of the guide are missing on this computer") from None
    titles = {f.key: f.title for f in found}
    return {"features": [
        {**f.model_dump(exclude=NOT_SHOWN),
         "agent_task": after.task_shown(f.agent_task), "next": after.next_shown(f.next, titles),
         "first": _service(f.first) if f.first else None,
         "services": [_service(s) for s in f.services],
         "built_with": [b.model_dump(exclude={"where"}) for b in f.built_with]}
        for f in found
    ]}  # fmt: skip


@router.get("/{key}/after")
def follow(key: str, run: UUID, user: ApiUser, db: Db) -> dict:
    """The task and the next features, with the values that you typed for this answer."""
    found = {f.key: f for f in features()}
    feature, held = found.get(key), runs.read(db, user, run)
    if feature is None or held is None or not _belongs(feature, held):
        raise HTTPException(404, "no such answer of this feature")
    titles = {f.key: f.title for f in found.values()}
    if held["title"].startswith(runs.EXAMPLE):
        return {"agent_task": None, "why_not": after.AN_EXAMPLE,
                "next": after.next_of(feature.next, titles)}  # fmt: skip
    task, why_not = after.task_of(feature.agent_task, held)
    return {"agent_task": task, "why_not": why_not,
            "next": after.next_of(feature.next, titles, held)}  # fmt: skip


def _belongs(feature: Feature, run: dict) -> bool:
    """A step of a workflow holds values that another step filled in, so only what a person
    started counts."""
    if feature.example == after.GYM and run["kind"] == "gym":
        return True
    return run["kind"] == "service" and run["ref"] in (*feature.services, feature.first)


def _service(name: str) -> dict:
    held = registry.get(name)
    if held is None:
        return {"id": name, "there": False, "title": "", "does": "", "slow": False,
                "writes": False}  # fmt: skip
    return {"id": name, "there": True, "title": held.title, "does": held.does, "slow": held.slow,
            "writes": held.writes}  # fmt: skip


class Closes(NamedTuple):
    days: list[date]
    values: list[float]


@router.get("/relief")
def relief(user: ApiUser, db: Db) -> dict:
    with db.space(user.tenant_id) as conn:
        run = conn.execute(
            "SELECT id, result FROM runs WHERE ref = %s AND kind = 'service' AND status = 'done' "
            "AND jsonb_typeof(result -> 'payload') = 'object' "
            "ORDER BY result -> 'payload' -> 'data' ->> 'day' DESC, created_at DESC LIMIT 1",
            (ROTATION,),
        ).fetchone()
    if run is None:
        return _none(NOT_YET)
    result, saved = run["result"], run["result"]["payload"]["data"]
    day, order = date.fromisoformat(saved["day"]), saved["order"]
    came = {s["dataset"].removeprefix(PRICES): s for s in result["sources"]
            if s["dataset"].startswith(PRICES)}  # fmt: skip
    with db.shared() as conn:
        held = _closes(conn, [MAIN, *order], came, day)
    main = held.get(MAIN)
    if main is None or main.days[-1] != day or not all(n in held for n in order):
        return _none(NOT_KEPT)
    ends = _ends(len(main.days))
    if len(ends) < FEWEST_WEEKS:
        return _none(TOO_SHORT)
    ahead = {n: [_ahead(held[n], main, at) for at in ends] for n in order}
    if any(_differ(ahead[n][-1], saved["ahead"][n]) for n in order):
        return _none(CHANGED)
    wanted, _ = settled("IN", date.today(), datetime.now(UTC))
    used = [came[n] for n in (MAIN, *order)]
    return {
        "status": "stale" if day < wanted - OLD_AFTER else "ok", "reason": "",
        "run": run["id"], "day": day, "weeks": [main.days[at] for at in ends],
        "sectors": [{"symbol": n, "name": INDICES[n], "ahead": ahead[n]} for n in order],
        "left_out": [INDICES[n] for n in SECTORS if n not in order],
        "sources": sorted({sources()[s["provider"]].title for s in used}),
        "retrieved_at": max(s["retrieved_at"] for s in used),
        "made_up": result["provenance_kind"] in ("synthetic", "fixture"),
    }  # fmt: skip


def _none(reason: str) -> dict:
    return {"status": "none", "reason": reason, "run": None, "day": None, "weeks": [],
            "sectors": [], "left_out": [], "sources": [], "retrieved_at": None,
            "made_up": False}  # fmt: skip


def _closes(
    conn: psycopg.Connection, names: list[str], came: dict[str, dict], day: date
) -> dict[str, Closes]:
    """What is stored, from the source the answer names. Nobody outside is asked. An index has no
    splits, so its prices need no correction."""
    by_source: dict[str, list[str]] = {}
    for name in names:
        if name in came:
            by_source.setdefault(came[name]["provider"], []).append(name)
    found: dict[str, list[Bar]] = {}
    for source, held in by_source.items():
        found |= reading.prices(conn, source, "IN", held, day - YEARS_READ, day, day)
    return {n: Closes([b.day for b in rows], [b.close for b in rows]) for n, rows in found.items()}


def _ends(count: int) -> list[int]:
    """Where each week ends, counted back from the newest day in steps of five trading days."""
    most = (count - 1 - SPAN) // STEP + 1
    return [count - 1 - STEP * k for k in reversed(range(max(0, min(WEEKS, most))))]


def _ahead(one: Closes, main: Closes, at: int) -> float | None:
    """The change over 63 trading days less that of the Nifty 50, as `sectors.rotation` has it."""
    end, start = main.days[at], main.days[at - SPAN]
    last = bisect_right(one.days, end) - 1
    if last < SPAN or one.days[last] != end or abs(one.days[last - SPAN] - start) > APART:
        return None
    return round(_change(one, last) - _change(main, at), 2)


def _change(one: Closes, at: int) -> float:
    return (one.values[at] / one.values[at - SPAN] - 1) * 100


def _differ(ours: float | None, saved: float | None) -> bool:
    return ours is not None and saved is not None and abs(ours - saved) > SAME
