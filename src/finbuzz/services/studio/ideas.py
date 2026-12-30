"""Ideas for skills, found in what you asked Finbuzz: things you repeat, and things that failed.

The original reads the logs of Claude Code. Finbuzz does not open another program's logs; its own
record of runs says more about your work here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pydantic import Field

from finbuzz.agents.profiles import GENERAL, all_profiles
from finbuzz.gym.finder import Finder, stems
from finbuzz.services.kit import Answer, Context, Fact, Given, Table, capability
from finbuzz.services.studio.common import SERVICE, library

ALIKE = 0.5
"""Share of words in common. The same mark as in the original."""
MOST_RUNS = 500
WEIGHT = {"asked": 1.0, "went wrong": 2.0, "marked wrong": 3.0}


@dataclass
class _Group:
    title: str
    words: set[str]
    seen: dict[str, int] = field(default_factory=dict)

    @property
    def score(self) -> float:
        return sum(WEIGHT[k] * n for k, n in self.seen.items())


class IdeasInput(Given):
    days: int = Field(30, ge=1, le=365, description="How far back to look")


@capability(
    id="studio.skill_ideas", service=SERVICE, title="Ideas for skills",
    does="Finds tasks you repeat and answers that went wrong, as ideas for a new skill",
    items=("skill:skill-idea-miner",), private=True, example={"days": 30},
)  # fmt: skip
def skill_ideas(ctx: Context, given: IdeasInput) -> Answer:
    ctx.own("your runs in Finbuzz")
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT r.title, r.status, r.result->>'status' AS came_out, m.good FROM runs r "
            "LEFT JOIN answer_marks m ON (m.tenant_id, m.run_id) = (r.tenant_id, r.id) "
            "WHERE r.kind IN ('ask', 'gym') AND r.id <> %s "
            "AND r.created_at > now() - make_interval(days => %s) ORDER BY r.created_at LIMIT %s",
            (ctx.run.id, given.days, MOST_RUNS),
        ).fetchall()
    groups = _group(rows)
    held = Finder(library(ctx))
    best = sorted((g for g in groups if g.score >= 2), key=lambda g: (-g.score, g.title))[:20]
    return Answer(
        headline=f"{len(best)} ideas from {len(rows)} questions and tasks.",
        facts=[Fact(label="Looked at", value=len(rows))],
        tables=[Table(
            title="Ideas", columns=["Task", "Asked", "Went wrong", "Marked wrong", "Points",
                                    "Nearest skill"],
            rows=[[g.title, *(g.seen.get(k, 0) for k in WEIGHT), g.score, _nearest(g.title, held)]
                  for g in best],
        )] if best else [],
        notes=["Points: one for each time asked, two for each failure, three for each answer you "
               "marked wrong.", "Only the words of a task are compared. No model was asked."],
        output_class="data",
    )  # fmt: skip


def _group(rows: list[dict]) -> list[_Group]:
    groups: list[_Group] = []
    for row in rows:
        words = set(stems(row["title"]))
        near = max(groups, key=lambda g: _alike(g.words, words), default=None)
        if near is None or _alike(near.words, words) < ALIKE:
            near = _Group(row["title"], words)
            groups.append(near)
        wrong = row["status"] == "failed" or row["came_out"] not in (None, "ok")
        for kind, counts in (("asked", True), ("went wrong", wrong),
                             ("marked wrong", row["good"] is False)):  # fmt: skip
            near.seen[kind] = near.seen.get(kind, 0) + counts
    return groups


def _alike(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _nearest(task: str, held: Finder) -> str:
    """Perhaps no new skill is needed."""
    found = held.look(task, all_profiles()[GENERAL], "method")
    return found.rows[0]["name"] if found.near and found.rows else "none is close"
