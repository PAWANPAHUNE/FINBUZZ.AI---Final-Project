"""The state of the market on one day, from all measures together, and what changed.

Upstream's workflow market-regime-daily and its exposure-coach. The last step, how much to have in
shares at most, is `risk.posture`.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance import regimes
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Table, capability
from finbuzz.services.market.common import (
    SERVICE,
    OnDay,
    behind,
    index_rows,
    no_price,
    reading_day,
    say_day,
    title,
)
from finbuzz.services.market.looks import Missing, changed, gaps, last_look
from finbuzz.services.risk import posture
from finbuzz.services.theses.store import Symbol

ID = "market.regime_daily"
STATUSES = {
    "confirmed uptrend": "confirmed uptrend", "uptrend under pressure": "under pressure",
    "correction": "correction",
}  # fmt: skip
"""What the follow-through rule says, in the words of `risk.posture`."""
POSTURES = {
    "NEW_ENTRY_ALLOWED": "new positions are allowed", "REDUCE_ONLY": "only make positions smaller",
    "CASH_PRIORITY": "keep cash first",
}  # fmt: skip


class Daily(OnDay):
    late: bool = Field(False, description="Set by a schedule that runs after its time")


class RegimeInput(Daily):
    index: Symbol = Field(
        "NIFTY50",
        description="Index whose members show the breadth. NIFTY500 is better and asks for ten "
        "times as many prices",
    )
    history_days: int = Field(
        250, ge=60, le=1500, description="Trading days of breadth that the scores look back over"
    )


class Part(NamedTuple):
    key: str
    """Its name in `risk.posture`."""
    name: str
    capability: str
    of: Callable[[dict], float | None]
    takes: tuple[str, ...] = ()
    """What it is told beside the day."""


PARTS = (
    Part(
        "regime",
        "Kind of market",
        "macro.regime",
        lambda d: None if d["sureness"] == regimes.UNSURE else d["score"],
    ),
    Part("top_risk", "Safety from a top", "market.top_risk", lambda d: d["safety"], ("index",)),
    Part("breadth", "Breadth", "market.breadth", lambda d: d["score"], ("index", "history_days")),
    Part(
        "uptrend",
        "Shares in an uptrend",
        "market.uptrends",
        lambda d: d["score"],
        ("index", "history_days"),
    ),
    Part("institutional", "Buying by institutions", "sectors.flows", lambda d: d["score"]),
    Part("sector", "Health of the sectors", "sectors.rotation", lambda d: d["health"], ("index",)),
    Part("theme", "Strength of themes", "sectors.themes", lambda d: d["score"]),
    Part("ftd", "Follow-through day", "market.follow_through", lambda d: d["quality"]),
)
STATES = {
    "regime": "Kind of market", "status": "Market status", "selling": "Distribution days",
    "zone": "Zone of the top risk", "posture": "Posture", "ceiling": "Most in shares, in %",
}  # fmt: skip


@capability(
    id=ID, service=SERVICE, title="Daily market regime",
    does="Reads breadth, trend, top risk, sectors, themes and flows of one day together, and says "
         "how much to have in shares at most and what changed",
    items=("workflow:market-regime-daily", "skillset:market-regime", "skill:exposure-coach",
           "X-AT-030", "X-DIV-01"),
    example={"index": "NIFTY50"}, slow=True, feature="rating_or_target",
)  # fmt: skip
def regime_daily(ctx: Context, given: RegimeInput) -> Answer:
    day = reading_day(ctx, given.on)
    found, missing, partly = {}, [], []
    for part in PARTS:
        ctx.progress(part.name)
        asked = {"on": day, **{n: getattr(given, n) for n in part.takes}}
        held = _ask(ctx, part.name, part.capability, asked, missing)
        if held is not None:
            found[part.key] = held.data
            if held.status == "partial":
                partly.append(part.key)
    missing += [
        Missing(p.name, held.get("without") or "its answer has no score for that day")
        for p in PARTS if (held := found.get(p.key)) and p.of(held) is None and p.key != "ftd"
    ]  # fmt: skip
    scores = {p.key: v for p in PARTS if p.key in found
              if (v := p.of(found[p.key])) is not None}  # fmt: skip
    # Without a follow-through day there is no score. That is a state, not a missing source.
    follow = found.get("ftd", {})
    status = STATUSES.get(follow.get("status", ""))
    distribution = _ask(ctx, "Distribution days", "market.distribution_days", {"on": day}, missing)
    selling = distribution and distribution.data
    if not set(posture.CRITICAL) & set(scores):
        raise _no_limit(ctx, day, missing)
    most = ctx.call("risk.posture", **scores, status=status,
                    days_since_ftd=follow.get("days_since") if status else None,
                    resumed=follow.get("state") == "uptrend resumed")  # fmt: skip
    state = {
        "regime": found.get("regime", {}).get("regime"), "status": status,
        "selling": (selling or {}).get("level"), "zone": found.get("top_risk", {}).get("zone"),
        "posture": POSTURES[most.data["posture"]], "ceiling": most.data["ceiling"],
    }  # fmt: skip
    before = last_look(ctx, ID, day)
    before = before if before and before.get("index") == given.index else None
    moved = changed(STATES, state, before["state"] if before else None)
    return Answer(
        headline=f"{say_day(day)}: {most.headline} " + _gaps(scores, partly, missing) + (
            "This is the first reading." if before is None
            else f"{len(moved)} states changed since {say_day(date.fromisoformat(before['day']))}."
            if moved else f"No state changed since {say_day(date.fromisoformat(before['day']))}."),
        facts=[*(f for f in most.facts if f.label != "Posture"),
               *(Fact(label=STATES[k], value=v) for k, v in state.items()
                 if v is not None and k != "ceiling")],
        tables=[
            Table(title="What changed", columns=["State", "Before", "Now"], rows=moved),
            Table(title="Scores, 0 bad to 100 good", columns=["Measure", "Before", "Now"],
                  rows=[[p.name, (before or {}).get("scores", {}).get(p.key), scores.get(p.key)]
                        for p in PARTS]),
            gaps(missing),
        ],
        notes=[*behind(ctx, given.on, day),
               *(n for n in most.notes if not n.startswith("Not given")),
               f"Breadth is read from the members of {title(given.index)}.",
               "Every measure has its own page with the reasons. Weights are not added for what "
               "is missing: the others count for more, and a missing main score costs 10 points.",
               *(["This ran after its time."] if given.late else [])],
        status="partial" if missing else "ok", reason_code="part_missing" if missing else "",
        as_of=day, output_class="security_opinion",
        data={"day": day, "index": given.index, "state": state, "scores": scores,
              "missing": [m._asdict() for m in missing]},
    )  # fmt: skip


def _no_limit(ctx: Context, day: date, missing: list[Missing]) -> CannotDo:
    """Without any of the three main scores there is no limit. Most often the day's prices are
    simply not there, and that is then the reason to give."""
    try:
        newest = index_rows(ctx, "NIFTY50", day, 30).index[-1].date()
    except (DataGap, IndexError):
        newest = None
    if newest != day:
        return no_price(ctx, "NIFTY50", day, 30)
    main = {p.name for p in PARTS if p.key in posture.CRITICAL}
    why = "; ".join(f"{m.what}: {m.why}" for m in missing if m.what in main)
    return CannotDo(
        f"none of the three main scores could be worked out for {say_day(day)}. {why}",
        "no_scores", "missing",
    )  # fmt: skip


def _ask(ctx: Context, name: str, which: str, given: dict, missing: list[Missing]) -> Answer | None:
    """What another service found, or None and a line about why not.

    As the original's coach does with an input that it cannot use, a part that its own service
    calls old is left out, as if it were not there."""
    try:
        found = ctx.call(which, **given)
    except (DataGap, CannotDo) as gap:
        missing.append(Missing.of(name, gap))
        return None
    if found.status == "stale":
        ctx.set_aside()
        ends = found.as_of and date.fromisoformat(str(found.as_of)[:10])
        why = "its figures are old" + (f": they end on {say_day(ends)}" if ends else "")
        missing.append(Missing(name, why, ends))
        return None
    return found


def _gaps(scores: dict, partly: list[str], missing: list[Missing]) -> str:
    """What the first line says about the parts of the limit that are not whole. A follow-through
    day without a score is a state; a market status that could not be read takes the cap away."""
    said = []
    if "Follow-through day" in {m.what for m in missing}:
        said.append(
            "The market status could not be read, so no cap for a correction or a young rally is "
            f"applied; a correction would hold the limit to {posture.CORRECTION_CAP}%. "
        )
    ends = {m.what: m.last_day for m in missing}
    out = [
        p.name.lower() + (f" (its figures end {say_day(ends[p.name])})" if ends.get(p.name) else "")
        for p in PARTS if p.key != "ftd" and p.key not in scores
    ]  # fmt: skip
    if out:
        said.append(f"Left out: {', '.join(out)}. ")
    part = [p.name.lower() for p in PARTS if p.key in scores and p.key in partly]
    if part:
        said.append(f"From a part of their figures: {', '.join(part)}. ")
    return "".join(said)
