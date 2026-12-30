"""What is new on your shares since you looked last."""

from __future__ import annotations

import hashlib

from pydantic import Field

from finbuzz.data.contracts import DataGap, Event
from finbuzz.finance.stories import Story
from finbuzz.services.kit import Answer, Context, Fact, Table, capability
from finbuzz.services.market.common import local_day
from finbuzz.services.news.calendar import coming
from finbuzz.services.news.common import BY_RULE, HEADLINES, SERVICE, followed, known_on
from finbuzz.services.news.monitor import Followed, apart, collected, reports

ID = "news.new"
LISTS = "www.nseindia.com"
"""A notice of the exchange links to the page with the notices of all companies."""
KEPT = 5000
"""Marks of events remembered from the last look."""
AHEAD = 60


class NewInput(Followed):
    days: int = Field(7, ge=1, le=30, description="Days to look back")
    late: bool = Field(False, description="Set by a schedule that runs after its time")


def _mark(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16]


def _told(story: Story) -> set[str]:
    """One mark for each report, so that a later report of the same event is not new."""
    return {_mark(t.link) if t.link and LISTS not in t.link else _mark(t.title, t.at, t.text)
            for t in story.told}  # fmt: skip


def _dated(event: Event) -> str:
    return _mark(event.symbol, event.kind, event.day)


def _last(ctx: Context) -> dict | None:
    """What the last finished look saved."""
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT result FROM runs WHERE ref = %s AND status = 'done' AND id <> %s "
            "AND result->'payload'->'data' ? 'seen' ORDER BY finished_at DESC LIMIT 1",
            (ID, ctx.run.id),
        ).fetchone()
    if not row:
        return None
    ctx.take_over(row["result"]["sources"], [])
    return row["result"]["payload"]["data"]


@capability(
    id=ID, service=SERVICE, title="New on your shares since the last look",
    does="Shows only news, notices and event dates that were not there when you looked last",
    items=("N-31", "X-AT-040"), example={"symbols": ["INFY"]}, private=True, slow=True,
    explains=False,
)  # fmt: skip
def new(ctx: Context, given: NewInput) -> Answer:
    names, whose = followed(ctx, given.symbols)
    today = given.on or local_day("IN")
    before = _last(ctx)
    seen = set(before["seen"]) if before else set()
    found, others = collected(ctx, names, given.days, given.on)
    notes = [whose] if whose else []
    status = "ok"
    try:
        dates, said = coming(ctx, names, today, AHEAD, known_on(given.on))
        notes += said
    except DataGap as gap:
        dates, status = [], "partial"
        notes.append(f"Event dates are missing: {gap.reason}.")
    fresh = [s for s in found if not _told(s) & seen]
    unnamed = [s for s in others if not _told(s) & seen]
    later = [e for e in dates if _dated(e) not in seen]
    marks = [m for s in [*found, *others] for m in sorted(_told(s))] + [_dated(e) for e in dates]
    kept = list(dict.fromkeys([*marks, *(before["seen"] if before else [])]))[:KEPT]
    since = "since the last look" if before else "in this first look"
    return Answer(
        headline=f"{len(fresh)} new events and {len(later)} new dates {since}."
        if fresh or later else f"Nothing new {since}.",
        facts=[Fact(label="New events", value=len(fresh)),
               Fact(label="New dates", value=len(later))],
        tables=[
            reports([(s, None, None) for s in fresh], "New events"),
            Table(title="New dates", columns=["Day", "Share", "Kind", "Event"],
                  rows=[[e.day, e.symbol, e.kind.replace("_", " "), e.title] for e in later]),
            apart(unnamed, len(unnamed)),
        ],
        notes=[*notes, BY_RULE, HEADLINES,
               "Notices to the exchange come from its daily list and its feeds. The list names "
               "the day of a notice and no time.",
               *(["This ran after its time."] if given.late else [])],
        status=status, reason_code="source_missing" if status == "partial" else "",
        as_of=today,
        data={"seen": kept, "new": len(fresh), "new_dates": len(later)},
    )  # fmt: skip
