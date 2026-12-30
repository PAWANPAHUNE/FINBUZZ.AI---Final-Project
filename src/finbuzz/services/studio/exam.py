"""An exam paper for the agents: questions about Indian money matters with known answers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import Field

import finbuzz.gym
from finbuzz.agents.profiles import GENERAL
from finbuzz.services.kit import Answer, CannotDo, Context, Fact, Given, Table, capability
from finbuzz.services.studio.common import SERVICE
from finbuzz.skills.trial import holds

PAPER = Path(finbuzz.gym.__file__).parent / "cases" / "exam.json"
PASS = 0.8
ENOUGH = 5
"""With fewer questions a pass would be luck."""


def paper() -> list[dict]:
    """The answers were worked out apart from Finbuzz's services: tests/app/test_studio.py."""
    return json.loads(PAPER.read_text(encoding="utf-8"))


class ExamInput(Given):
    questions: int = Field(6, ge=1, le=30, description="How many. Each needs two to five calls")
    engine: Literal["groq", "claude"] = Field("groq", description="Which engine sits the exam")
    start: int = Field(0, ge=0, description="Skip this many, to go on with the paper another day")


@capability(
    id="studio.agent_exam", service=SERVICE, title="Exam for the agents",
    does="Lets the agent answer questions with known answers, and code gives the marks",
    items=("N-57",), private=True, slow=True,
)  # fmt: skip
def agent_exam(ctx: Context, given: ExamInput) -> Answer:
    from finbuzz.gym import work

    ctx.own("the exam paper")
    asked = [*paper(), *_your_marks(ctx)][given.start : given.start + given.questions]
    rows, right, invented, calls = [], 0, 0, 0
    for n, case in enumerate(asked, 1):
        ctx.progress(f"Question {n} of {len(asked)}")
        order = work.Order(case["ask"], GENERAL, "normal", given.engine)
        done = work.carry(ctx.run, ctx.data._data, order, f"{ctx.prefix}exam:{case['id']}:")
        try:
            found = work.answer(done)
        except CannotDo:  # A question without an answer is a wrong one.
            said = {"text": "No answer", "removed": 0}
        else:
            said = found.data
            for one in found.sources:
                ctx.source(one)
        ok = all(holds(said["text"], need) for need in case["needs"])
        right, invented = right + ok, invented + said["removed"]
        calls += done.desk.meter.calls
        used = ", ".join(sorted({k["uses"] for k in done.desk.results.values()}))
        rows.append([case["ask"], ", ".join(case["needs"]), "right" if ok else "wrong", used,
                     said["text"][:300]])  # fmt: skip
    share = right / len(asked) if asked else 0
    return Answer(
        headline=f"{right} of {len(asked)} right. {_verdict(len(asked), share)}",
        facts=[Fact(label="Right", value=share, unit="share", how=f"{PASS:.0%} is needed"),
               Fact(label="Figures without proof", value=invented, how="All were taken out"),
               Fact(label="Model calls", value=calls)],
        tables=[Table(title="Questions", columns=["Question", "Needed", "Mark", "Used", "Answer"],
                      rows=rows)],
        notes=["Code gives the marks. Run it again after each change of a role, a model or a "
               "service."],
    )  # fmt: skip


def _verdict(asked: int, share: float) -> str:
    if asked < ENOUGH:
        return f"Too few to say if it passed: that needs {ENOUGH} questions."
    return "Passed." if share >= PASS else "Not passed."


def _your_marks(ctx: Context) -> list[dict]:
    """Answers that you marked wrong, with the right one that you gave."""
    with ctx.space() as conn:
        rows = conn.execute(
            "SELECT m.run_id, r.title, m.right_answer FROM answer_marks m "
            "JOIN runs r ON (r.tenant_id, r.id) = (m.tenant_id, m.run_id) "
            "WHERE NOT m.good AND length(m.right_answer) BETWEEN 1 AND 60 ORDER BY m.at"
        ).fetchall()
    return [
        {"id": str(r["run_id"])[:8], "ask": r["title"], "needs": [r["right_answer"]]} for r in rows
    ]
