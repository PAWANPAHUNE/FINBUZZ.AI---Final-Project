"""How sure the whole picture of the market is, after Druckenmiller, by the original's script.

It puts together five readings of the market that other services make, and refuses when one of them
is missing or old: the original does the same. What it says about borrowing money and about putting
a quarter of the account into one share is left out.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import NamedTuple

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.screens import original, vcp
from finbuzz.services.screens.common import SERVICE, ListInput, load
from finbuzz.services.theses.store import Symbol

SKILL, SCRIPT = "stanley-druckenmiller-investment", "strategy_synthesizer.py"
REGIMES = {
    "broadening": "broadening", "concentration": "concentration", "in between": "transitional",
    "inflation": "inflationary", "contraction": "contraction",
}  # fmt: skip
SURE = {"high": "high", "moderate": "medium", "low": "low"}
"""The original's own regime script says moderate, a word its synthesizer does not know."""
FOLLOW = {
    "follow-through": "FTD_CONFIRMED", "uptrend resumed": "UPTREND_RESUMED",
    "window open": "FTD_WINDOW", "rally attempt": "RALLY_ATTEMPT", "no signal": "NO_SIGNAL",
    "correction": "CORRECTION", "follow-through failed": "FTD_INVALIDATED",
    "rally failed": "RALLY_FAILED",
}  # fmt: skip
STATUS = {
    "confirmed uptrend": "confirmed_uptrend", "uptrend under pressure": "uptrend_under_pressure",
    "correction": "correction", "": None,
}  # fmt: skip


class NotUsable(Exception):
    """A reading came, but holds nothing this can use."""


def _breadth(d: dict) -> dict:
    return {"composite": {"composite_score": d["score"], "zone": d["zone"]}}


def _regime(d: dict) -> dict:
    if d["sureness"] not in SURE:
        raise NotUsable("too few signs agree on the kind of market" + (
            f" ({d['without']})" if d.get("without") else ""))  # fmt: skip
    return {
        "composite": {"composite_score": d["change"]},
        "regime": {"current_regime": REGIMES[d["regime"]], "confidence": SURE[d["sureness"]]},
    }


def _follow(d: dict) -> dict:
    return {
        "market_state": {"combined_state": FOLLOW[d["state"]], "dual_confirmation": d["dual"],
                         "market_status": STATUS[d["status"] or ""]},
        "quality_score": {"total_score": d["quality"] or 0},
        "ftd_invalidation": {"days_since_ftd": d["days_since"]},
    }  # fmt: skip


def _themes(d: dict) -> dict:
    held = [{"heat": t["heat"], "stage": t["stage"].lower(),
             "direction": "bullish" if t["move"] > 0 else "bearish"}
            for t in d["themes"].values()]  # fmt: skip
    return {
        "themes": {"all": held},
        "summary": {"bullish_count": sum(t["direction"] == "bullish" for t in held)},
    }


class Reading(NamedTuple):
    name: str
    capability: str
    file: str
    """How the original's report of it is called."""
    shape: Callable[[dict], dict]
    says: Callable[[dict], object]
    takes_index: bool = False


NEEDED = (
    Reading("Breadth", "market.breadth", "market_breadth_", _breadth,
            lambda d: f"{d['score']:g} of 100", True),
    Reading("Shares in an uptrend", "market.uptrends", "uptrend_analysis_", _breadth,
            lambda d: f"{d['score']:g} of 100", True),
    Reading("Risk of a top", "market.top_risk", "market_top_", _breadth,
            lambda d: f"{d['score']:g} of 100, a high one is bad", True),
    Reading("Kind of market", "macro.regime", "macro_regime_", _regime,
            lambda d: f"{d['regime']}, sureness {d['sureness']}"),
    Reading("Follow-through day", "market.follow_through", "ftd_detector_", _follow,
            lambda d: d["state"]),
)  # fmt: skip
THEMES = Reading("Themes", "sectors.themes", "theme_detector_", _themes,
                 lambda d: f"{len(d['themes'])} themes read")  # fmt: skip
PARTS = {
    "market_structure": "Breadth and uptrends", "distribution_risk": "Safety from a top",
    "bottom_confirmation": "A confirmed rally", "macro_alignment": "Kind of market",
    "theme_quality": "Themes", "setup_availability": "Good setups in shares",
    "signal_convergence": "How far the readings agree",
}  # fmt: skip
ZONES = {
    "Maximum Conviction": "very sure", "High Conviction": "sure",
    "Moderate Conviction": "half sure", "Low Conviction": "hardly sure",
    "Capital Preservation": "not sure at all: protect what you have",
}  # fmt: skip
PATTERNS = {
    "policy_pivot_anticipation": "the policy of the central banks may be turning",
    "unsustainable_distortion": "the rise stands on weak ground",
    "extreme_sentiment_contrarian": "a low after great fear is confirmed",
    "wait_and_observe": "wait and watch",
}  # fmt: skip
KINDS = {"equity": "Shares", "bonds": "Bonds", "alternatives": "Gold and goods", "cash": "Cash"}


class ConvictionInput(Given):
    index: Symbol = Field("NIFTY50", description="Index whose members show breadth and setups")
    on: date | None = Field(None, description="The day to look at. Empty: the last finished day")
    setups: bool = Field(
        True, description="Also look for good setups in the shares of the index. It takes longer"
    )


@capability(
    id="screens.conviction", service=SERVICE, title="How sure is the whole picture",
    does="Puts breadth, uptrends, top risk, the kind of market and the follow-through day into "
    "one score from 0 to 100, with the original Druckenmiller script", slow=True,
    items=("skill:stanley-druckenmiller-investment",), feature="rating_or_target",
    example={"index": "NIFTY50"},
)  # fmt: skip
def conviction(ctx: Context, given: ConvictionInput) -> Answer:
    files, read, lost, partly = {}, [], [], []
    days = set()
    for one in (*NEEDED, THEMES):
        ctx.progress(one.name)
        try:
            found = _read(ctx, one, given)
            made = one.shape(found.data)
        except (DataGap, CannotDo) as gap:
            lost.append((one, gap.reason))
            continue
        except NotUsable as why:
            lost.append((one, str(why)))
            continue
        except KeyError as word:
            lost.append((one, f"it uses a word nobody here knows: {word}"))
            continue
        if found.status == "partial":
            partly.append(one.name)
        if one is not THEMES:
            days.add(str(found.data["day"]))
        files[f"{one.file}2026-01-01_000000.json"] = made
        read.append([one.name, one.says(found.data)])
    if missing := [(o, why) for o, why in lost if o in NEEDED]:
        raise DataGap(
            "reading_missing",
            "the whole picture needs five readings of the market, and without one of them the "
            "original gives none. Missing: " + "; ".join(f"{o.name.lower()} ({why})"
                                                          for o, why in missing),
        )  # fmt: skip
    if len(days) > 1:
        raise DataGap("other_days", "the readings are of different days: "
                      + ", ".join(sorted(days)))  # fmt: skip
    day = date.fromisoformat(days.pop())
    left = [(o.name, why) for o, why in lost]
    if given.setups:
        try:
            files["vcp_screener_2026-01-01_000000.json"], says = _setups(ctx, given.index, day)
            read.append(["Good setups in shares", says])
        except DataGap as gap:
            left.append(("Good setups in shares", gap.reason))
    else:
        left.append(("Good setups in shares", "you did not ask for it"))
    ctx.progress("Putting it together")
    report = original.report(SKILL, SCRIPT, ["--reports-dir", original.FILES, "--max-age", "72"],
                             files, starts="druckenmiller_strategy")  # fmt: skip
    return _answer(given, day, report, read, left, partly)


def _read(ctx: Context, one: Reading, given: ConvictionInput) -> Answer:
    asked = {"on": given.on, **({"index": given.index} if one.takes_index else {})}
    try:
        found = ctx.call(one.capability, **asked)
    except KeyError:
        raise DataGap("not_built", "this copy of Finbuzz does not have that reading yet") from None
    if found.status == "stale":
        raise DataGap("old_reading", "its figures are old", "stale")
    return found


def _setups(ctx: Context, index: str, day: date) -> tuple[dict, str]:
    """The original's own report on contractions, whole, for its synthesizer."""
    world = load(
        ctx, ListInput(index=index, on=day), vcp.SESSIONS, least=vcp.LEAST, whole=vcp.WHOLE
    )
    report = vcp.judge(ctx, world)
    funnel = report["metadata"]["funnel"]
    return report, (f"{len(report['results'])} graded, {funnel['trend_template_passed']} of "
                    f"{funnel['universe']} shares in an uptrend by all averages")  # fmt: skip


def _answer(
    given: ConvictionInput, day: date, report: dict, read: list[list],
    left: list[tuple[str, str]], partly: list[str],
) -> Answer:  # fmt: skip
    whole, pattern = report["conviction"], report["pattern"]
    score, zone = whole["conviction_score"], ZONES[whole["zone"]]
    parts = [[PARTS[k], v["score"] if v["available"] else None,
              round(100 * v["effective_weight"], 1)]
             for k, v in whole["component_scores"].items()]  # fmt: skip
    counted = sum(v["available"] for v in whole["component_scores"].values())
    head = f"{score:g} of 100 on {day:%d %b %Y}: {zone}."
    if counted < len(PARTS):
        head += f" Only {counted} of {len(PARTS)} parts could be counted."
    if partly:
        head += f" From a part of their figures: {', '.join(p.lower() for p in partly)}."
    tables = [
        Table(title="The parts of the score", columns=["Part", "Points of 100", "Weight"],
              units=["", "", "%"], rows=parts),
        Table(title="What it was made from", columns=["Reading", "What it says"], rows=read),
        Table(title="How the original would spread the money", columns=["Kind", "Part"],
              units=["", "%"], rows=[[KINDS[k], v] for k, v in
                                     report["allocation"]["target"].items()]),
    ]  # fmt: skip
    if left:
        tables.append(Table(title="Not counted", columns=["Reading", "Why"],
                            rows=[list(x) for x in left]))  # fmt: skip
    return Answer(
        headline=head,
        facts=[Fact(label="Score", value=score, unit="of 100"), Fact(label="In words", value=zone),
               Fact(label="Kind of moment", value=PATTERNS[pattern["pattern"]],
                    how=f"fits by {pattern['match_strength']} of 100")],
        tables=tables,
        notes=[
            "The weights and limits are the original's and come from American markets. Nobody "
            "tested here whether a high score was followed by a rise in India.",
            "The original counts a strong sign that the kind of market is changing as good news, "
            "whichever way it changes. Read that part with care.",
            "How the money would be spread fits an American fund, not you: it does not know your "
            "debts, your needs or your other savings. Finbuzz's limit for new trades is in Risk.",
        ],
        output_class="security_opinion", as_of=day, market="IN",
        data={"day": day, "index": given.index, "score": score, "zone": zone,
              "pattern": pattern["pattern"], "spread": report["allocation"]["target"],
              "counted": counted, "not_counted": [n for n, _ in left]},
        **({"status": "partial", "reason_code": "part_missing"} if left or partly else {}),
    )  # fmt: skip
