"""Signs that a move of weeks is ending, found by the original script on Finbuzz's prices."""

from __future__ import annotations

from finbuzz.data.contracts import DataGap
from finbuzz.services.charts.common import SERVICE, OneShare, candles, prices
from finbuzz.services.kit import Answer, Context, Table, capability
from finbuzz.services.screens import original
from finbuzz.services.screens.common import US_TUNED

SESSIONS, LEAST = 420, 150
SIDES = {"CROWDED_LONG": "rise", "CROWDED_SHORT": "fall"}
CHECKS = {
    "weekly_key_reversal": "A new extreme in a week that closed the other way",
    "failed_extreme": "An old extreme was passed but the week closed back inside",
    "failed_breakout": "A close beyond the old extreme was taken back within three weeks",
}
WHY = {
    "continuation_intact": "the move made a new closing extreme since",
    "no_reversal_evidence": "no sign in the last weeks",
}


@capability(
    id="charts.weekly_turn", service=SERVICE, title="Is a move of weeks turning?",
    does="Looks for three signs in finished weeks that a rise or a fall is ending, with the "
    "original script", items=("skill:technical-analyst",), slow=True, example={"symbol": "INFY"},
)  # fmt: skip
def weekly_turn(ctx: Context, given: OneShare) -> Answer:
    held = prices(ctx, given, SESSIONS, LEAST)
    found = {side: _run(held.bars, side) for side in SIDES}
    for report in found.values():
        if report["verdict"] == "INSUFFICIENT_DATA":
            raise DataGap("not_enough_weeks", "the original found too few finished weeks: "
                          f"{_plain(report['verdict_reason'])}")  # fmt: skip
    turning = [SIDES[s] for s, r in found.items() if r["verdict"] == "CONFIRMED"]
    rows = [[SIDES[side], text, bool(r["checks"][check]["triggered"]),
             r["checks"][check].get("week_of") or ""]
            for side, r in found.items() for check, text in CHECKS.items()]  # fmt: skip
    verdicts = [[SIDES[s], "yes" if r["verdict"] == "CONFIRMED" else "no",
                 _plain(r["confidence"] or ""), _plain(r["verdict_reason"]),
                 (r["swing_levels"] or {}).get("stop_reference")]
                for s, r in found.items()]  # fmt: skip
    said = f"Signs that the {' and the '.join(turning)} may be ending" if turning else (
        "No sign that a rise or a fall is ending")  # fmt: skip
    first = next(iter(found.values()))
    return Answer(
        headline=f"{said} in {held.symbol}, judged on weeks finished by {held.day:%d %b %Y}.",
        charts=[candles("The last half year", held.frame.iloc[-130:], held.currency)],
        tables=[Table(title="Result for each direction", rows=verdicts,
                      columns=["Move", "Turning", "Confidence", "Why", "Turn is wrong beyond"],
                      units=["", "", "", "", held.currency]),
                Table(title="The three signs", rows=rows,
                      columns=["Move", "Sign", "Found", "Week from"])],
        notes=["The week that is still running is not used. Last week used: "
               f"{first['last_completed_week']}.",
               "The original uses this as the last step after finding a crowded trade. Alone it is "
               "weak: a turn is common and often fails.", US_TUNED, *held.notes],
        output_class="security_opinion", as_of=held.day, market=held.market,
        data={"symbol": held.symbol, "day": held.day, "turning": turning,
              "verdicts": {SIDES[s]: r["verdict"] for s, r in found.items()}},
    )  # fmt: skip


def _run(bars, side: str) -> dict:
    replies = original.replies({"SHARE": bars})
    return original.report(
        "technical-analyst", "check_weekly_price_action.py",
        ["--symbol", "SHARE", "--direction", side, "--as-of", bars.last.day.isoformat(),
         "--format", "json", "--sleep-seconds", "0"],
        {}, replies=replies, starts="ta_confirmation",
    )  # fmt: skip


def _plain(text: str) -> str:
    return WHY.get(text, text.replace("_", " ").lower())
