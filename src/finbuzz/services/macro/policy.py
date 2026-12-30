"""A budget or a decision of RBI, compared with the last one, from the text the user pastes in."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from pydantic import Field

from finbuzz.data.contracts import DataGap
from finbuzz.finance.policy import RATES, STEP, compare, dated, figures, sentences, touched
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.macro.common import SERVICE
from finbuzz.services.market.common import say_day
from finbuzz.services.saving import local_day

ID = "macro.policy_day"
NAMES = {"rbi": "The decision of RBI", "budget": "The budget"}
LONGEST_TEXT = 200_000
SHOWN = 25
"""Sentences in one table."""
LONGEST = 320


class PolicyInput(Given):
    kind: Literal["rbi", "budget"] = Field(
        description="rbi for a decision on rates, budget for the budget of the Union"
    )
    text: str = Field(
        min_length=40, max_length=LONGEST_TEXT,
        description="The announcement, pasted from the official page",
    )  # fmt: skip
    before: str = Field(
        "", max_length=LONGEST_TEXT,
        description="The announcement before it. Left out, it is the last one you gave here",
    )  # fmt: skip
    day: date | None = Field(
        None, description="Day of the announcement. Left out, it is read from the text"
    )


@capability(
    id=ID, service=SERVICE, title="Budget and RBI policy day brief",
    does="Compares an announcement with the last one and lists the sectors it names",
    items=("N-14",), private=True,
    example={"kind": "rbi", "day": "2025-06-06",
             "text": "The Committee decided to reduce the policy repo rate by 50 basis points to "
                     "5.50 per cent with immediate effect."},
)  # fmt: skip
def policy_day(ctx: Context, given: PolicyInput) -> Answer:
    day, about_day = _day_of(given)
    now = figures(given.text, given.kind)
    sectors = touched(given.text)
    if not now and not sectors:
        raise CannotDo("this text holds no rate, no budget figure and no sector that Finbuzz "
                       "knows. Paste the announcement itself", "no_announcement")  # fmt: skip
    ctx.own("the announcement you pasted in")
    before, then = _before(ctx, given, day)
    old = figures(before, given.kind) if before else {}
    found = compare(before, given.text) if before else None
    notes, change = [], None
    if given.kind == "rbi":
        change, notes = _against_the_rule_book(ctx, now, given.text, day)
    earlier = touched(before) if before else {}
    rows = [
        [
            RATES[given.kind][k][0],
            old.get(k),
            now.get(k),
            _moved(old.get(k), now.get(k)),
            RATES[given.kind][k][1],
        ]
        for k in RATES[given.kind]
        if k in now or k in old
    ]
    unread = [name for k, (name, _, _) in RATES[given.kind].items() if k not in now]
    return Answer(
        headline=_headline(given.kind, day, change, found, sectors),
        facts=[
            *([Fact(label="Change of the repo rate", value=change, unit="hundredths of a point",
                    how="against the rate of the day before in the rule book")]
              if change is not None else []),
            *([Fact(label="New sentences", value=len(found.new)),
               Fact(label="Changed sentences", value=len(found.changed)),
               Fact(label="Sentences that are gone", value=len(found.gone))] if found else []),
            Fact(label="Sectors named", value=len(sectors)),
        ],
        tables=[
            Table(title="Figures", columns=["Figure", "Last time", "Now", "Change", "Unit"],
                  rows=rows),
            Table(title="Sectors named",
                  columns=["Sector", "Sentences", "Last time", "The first of them"],
                  rows=[[n, len(s), len(earlier.get(n, [])) if before else None, _cut(s[0])]
                        for n, s in sectors.items()]),
            *([Table(title="Changed", columns=["Last time", "Now"],
                     rows=[[_cut(a), _cut(b)] for a, b in found.changed[:SHOWN]]),
               Table(title="New", columns=["Sentence"],
                     rows=[[_cut(s)] for s in found.new[:SHOWN]]),
               Table(title="Gone", columns=["Sentence"],
                     rows=[[_cut(s)] for s in found.gone[:SHOWN]])] if found else []),
        ],
        notes=[
            *about_day,
            *notes,
            *([f"Not read, or stated with more than one value: {', '.join(unread)}."]
              if unread else []),
            *([] if before else ["There is no earlier announcement to compare with. Paste it in, "
                                 "or run this once for the last one."]),
            "A sector is listed because a sentence names it. That says nothing about whether the "
            "news is good or bad for it.",
            "Fixed rules read the text, not a model. Check a figure in the announcement before "
            "you rely on it.",
        ],
        as_of=day, status="ok" if found and not unread else "partial",
        reason_code="" if found and not unread else "part_missing",
        data={"day": day, "kind": given.kind, "figures": now, "before": old,
              "before_day": then, "repo_change_bp": change, "sectors": list(sectors),
              "counts": {"new": len(found.new), "gone": len(found.gone),
                         "changed": len(found.changed)} if found else {}},
    )  # fmt: skip


def _day_of(given: PolicyInput) -> tuple[date, list[str]]:
    """The day of the announcement, and where it was taken from if it was not given."""
    today = local_day("IN")
    if given.day:
        if given.day > today:
            raise CannotDo(f"{say_day(given.day)} has not come yet", "future_day")
        return given.day, []
    if found := dated(given.text, today):
        return found, [f"No day was given. {say_day(found)} is read from the text: if the "
                       "announcement is of another day, give it."]  # fmt: skip
    return today, ["No day was given and the text holds none, so it is dated today. Give the day "
                   "of an older announcement."]  # fmt: skip


def _before(ctx: Context, given: PolicyInput, day: date) -> tuple[str, date | None]:
    """The text given, or else the one of the newest earlier announcement of the same kind."""
    if given.before.strip():
        return given.before, None
    with ctx.space() as conn:
        row = conn.execute(
            "SELECT result->'sources' AS sources, input->'given'->>'text' AS text, "
            "result->'payload'->'data'->>'day' AS day "
            "FROM runs WHERE ref = %s AND status = 'done' AND id <> %s "
            "AND result->'payload'->'data'->>'kind' = %s "
            "AND result->'payload'->'data'->>'day' < %s "
            "ORDER BY result->'payload'->'data'->>'day' DESC, finished_at DESC LIMIT 1",
            (ID, ctx.run.id, given.kind, str(day)),
        ).fetchone()
    if not row:
        return "", None
    # The text may have come from a file that no model may see.
    ctx.take_over(row["sources"] or [], [])
    return row["text"], date.fromisoformat(row["day"])


def _against_the_rule_book(
    ctx: Context, now: dict, text: str, day: date
) -> tuple[int | None, list[str]]:
    """The change in hundredths of a point, and what does not fit together."""
    if "repo" not in now:
        return None, []
    try:
        rule = ctx.data.rule("rates.repo", day - timedelta(1))
    except DataGap as gap:
        return None, [f"The rate of the day before is not known: {gap.reason}."]
    change = round((now["repo"] - float(rule.value)) * 100)
    steps = {int(m.group(1)) for s in sentences(text) if (m := STEP.search(s))}
    if len(steps) == 1 and (step := steps.pop()) != abs(change):
        return change, [f"The text speaks of a step of {step} hundredths of a point. That does "
                        f"not fit the rate before it, {float(rule.value):g}%."]  # fmt: skip
    return change, []


def _headline(kind: str, day: date, change: int | None, found, sectors: dict) -> str:
    said = [f"{NAMES[kind]} of {say_day(day)}"]
    if change is not None:
        said.append(f"the repo rate is {'lower' if change < 0 else 'higher'} by {abs(change)} "
                    "hundredths of a point" if change else "the repo rate stays")  # fmt: skip
    if found:
        said.append(f"{len(found.new)} new and {len(found.changed)} changed sentences")
    return f"{said[0]}: {', '.join([*said[1:], f'{len(sectors)} sectors are named'])}."


def _moved(before: float | str | None, now: float | str | None) -> float | str | None:
    if before is None or now is None:
        return None
    if isinstance(now, str) or isinstance(before, str):
        return "the same" if before == now else "changed"
    return round(now - before, 2)


def _cut(text: str) -> str:
    return text if len(text) <= LONGEST else text[: LONGEST - 1] + "…"
