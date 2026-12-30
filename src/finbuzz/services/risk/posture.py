"""How much to have in shares at most, from the market scores of other services.

Method and thresholds of the original exposure-coach, chosen on US data. One thing is different:
without the three main scores the original still allows 50%. Here no score means no answer.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.risk.common import MARKET, SERVICE, Market

WEIGHTS = {"regime": 0.25, "top_risk": 0.20, "breadth": 0.15, "uptrend": 0.15,
           "institutional": 0.10, "sector": 0.05, "theme": 0.05, "ftd": 0.05}  # fmt: skip
NAMES = {
    "regime": "Kind of market", "top_risk": "Safety from a top", "breadth": "Breadth",
    "uptrend": "Shares in an uptrend", "institutional": "Buying by institutions",
    "sector": "Health of the sectors", "theme": "Strength of themes", "ftd": "Follow-through day",
}  # fmt: skip
CRITICAL = ("regime", "top_risk", "breadth")
PENALTY = 10
# From this score up: the ceiling there, and how much it grows with each point.
STEPS = ((80, 90, 1.0), (65, 70, 1.3), (50, 50, 1.3), (35, 30, 1.3), (20, 10, 1.3))
AGE_CAPS = ((5, 40), (15, 60))
OLD_CAP, UNKNOWN_CAP, CORRECTION_CAP, PRESSURE = 80, 60, 20, 20
RESUMED_CAP = 80
"""A new high without a follow-through day, as in the original."""
Score = Annotated[Decimal | None, Field(ge=0, le=100)]


def composite(scores: dict[str, float]) -> float:
    """The weighted average of what is known, less 10 points for each main score that is not."""
    weight = sum(WEIGHTS[n] for n in scores)
    average = sum(v * WEIGHTS[n] for n, v in scores.items()) / weight
    return max(0.0, average - PENALTY * sum(n not in scores for n in CRITICAL))


def ceiling(score: float) -> int:
    for start, base, slope in STEPS:
        if score >= start:
            return min(100, int(base + (score - start) * slope))
    return int(score / 2)


def recommendation(score: float, top_risk: float | None, missing: int) -> str:
    if score < 30 or (top_risk is not None and top_risk < 25):
        return "CASH_PRIORITY"
    if score < 50 or (top_risk is not None and top_risk < 40) or missing >= 2:
        return "REDUCE_ONLY"
    return "NEW_ENTRY_ALLOWED"


def status_cap(status: str, age: int | None, resumed: bool = False) -> int:
    """`resumed`: the index closed above the high it fell from, without a follow-through day. The
    age of such a day then means nothing."""
    if status == "correction":
        return CORRECTION_CAP
    cap = UNKNOWN_CAP if age is None else next((c for n, c in AGE_CAPS if age < n), OLD_CAP)
    cap = RESUMED_CAP if resumed else cap
    return max(CORRECTION_CAP, cap - PRESSURE) if status == "under pressure" else cap


class PostureInput(Given):
    regime: Score = Field(None, description="Economic regime, 0 bad to 100 good")
    top_risk: Score = Field(None, description="Safety from a market top, 0 danger to 100 safe")
    breadth: Score = Field(None, description="How many shares take part, 0 few to 100 many")
    uptrend: Score = Field(None, description="Shares in an uptrend, 0 to 100")
    institutional: Score = Field(None, description="Buying by institutions, 0 selling to 100")
    sector: Score = Field(
        None,
        description="Health of the sectors: how many shares of each are in an uptrend, 0 to 100",
    )
    theme: Score = Field(None, description="Strength of the market themes, 0 to 100")
    ftd: Score = Field(None, description="Quality of a follow-through day, 0 to 100")
    status: Literal["confirmed uptrend", "under pressure", "correction"] | None = Field(
        None, description="Status of the market, if another check gave one"
    )
    days_since_ftd: int | None = Field(
        None, ge=0, le=5000, description="Trading days since the follow-through day"
    )
    resumed: bool = Field(
        False,
        description="Tick if the uptrend resumed on a new high without a follow-through day",
    )  # fmt: skip
    market: Market = MARKET


def _from(count: int) -> str:
    """A limit worked out from a part of the scores says so where it is read first."""
    return f", from {count} of {len(WEIGHTS)} scores" if count < len(WEIGHTS) else ""


@capability(
    id="risk.posture", service=SERVICE, title="Market posture",
    does="The most to have in shares now, worked out from market scores you give",
    feature="rating_or_target",
    example={"regime": 80, "top_risk": 65, "breadth": 70, "uptrend": 60, "institutional": 50},
)  # fmt: skip
def posture(ctx: Context, given: PostureInput) -> Answer:
    values = given.model_dump()
    scores = {n: float(values[n]) for n in WEIGHTS if values[n] is not None}
    missing = [n for n in WEIGHTS if n not in scores]
    main = [n for n in CRITICAL if n in missing]
    if len(main) == len(CRITICAL):
        raise CannotDo(
            "enter at least one of regime, top risk and breadth: without them there is no ceiling",
            "no_scores",
        )
    score, top = composite(scores), scores.get("top_risk")
    most, said = ceiling(score), recommendation(score, top, len(main))
    cap = (status_cap(given.status, given.days_since_ftd, given.resumed)
           if given.status else None)  # fmt: skip
    if cap is not None:
        most = min(most, cap)
    if given.status == "correction" and said == "NEW_ENTRY_ALLOWED":
        said = "REDUCE_ONLY"
    words = {"NEW_ENTRY_ALLOWED": "new positions are allowed",
             "REDUCE_ONLY": "only make positions smaller",
             "CASH_PRIORITY": "keep cash first"}  # fmt: skip
    return Answer(
        headline=f"At most {most}% in shares{_from(len(scores))}; {words[said]}.",
        facts=[f for f in [
            Fact(label="Most in shares", value=most, unit="%"),
            Fact(label="Posture", value=words[said]),
            Fact(label="Total score", value=round(score, 1),
                 how="weighted average, less 10 for each main score that is missing"),
            Fact(label="Limit from the market status", value=cap, unit="%"),
        ] if f.value is not None],
        tables=[Table(title="Scores", columns=["Score", "Value", "Weight"], units=["", "", "%"],
                      rows=[[NAMES[n], scores.get(n), round(100 * w)]
                            for n, w in WEIGHTS.items()])],
        notes=["The weights and limits are the original author's choice for the US market. They "
               "are not tested for India.",
               *([f"Not given: {', '.join(NAMES[n] for n in missing)}."] if missing else [])],
        output_class="security_opinion", market=given.market,
        status="partial" if main else "ok", reason_code="main_score_missing" if main else "",
        data={"ceiling": most, "posture": said, "score": score, "missing": missing},
    )  # fmt: skip
