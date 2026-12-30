"""The small improvement cycle, with scripted models and the real database."""

from __future__ import annotations

import json

import psycopg
import pytest

from finbuzz.core.db import Database
from finbuzz.core.identity import User
from finbuzz.evals import cases
from finbuzz.harness import runs
from finbuzz.harness.engine import advance
from finbuzz.improve import changes, cycle, gate, proposals
from finbuzz.models import prompts
from finbuzz.models.contracts import Reply, Request

from .conftest import member
from .fakes import Fake
from .test_exam import reading

BETTER = "Read each notice twice and check the unit."


def try_(right: int, tokens: int = 1000, bad: tuple[str, ...] = ()) -> gate.Try:
    """Twenty cases. Every two points above 80 make one more of them perfect."""
    good = {"c1", "c2", *(f"c{n}" for n in range(3, 3 + (right - 80) // 2))}
    return gate.Try(right=right, of=100, tokens=tokens, perfect=good - set(bad))


CRITICAL = {"c1", "c2"}


def test_a_gain_must_be_larger_than_the_normal_variation() -> None:
    noisy = [try_(80), try_(88), try_(84)]

    assert gate.decide(noisy, [try_(86), try_(88), try_(86)], CRITICAL).kept is False
    assert gate.decide(noisy, [try_(95), try_(94), try_(96)], CRITICAL).kept is True


def test_a_gain_that_rests_on_two_or_three_cases_is_not_kept() -> None:
    # A steady model gives the same score each time, so any gain is above the variation.
    few = gate.decide([try_(90)] * 3, [try_(96)] * 3, CRITICAL)
    assert few.kept is False and "3 cases better and 0 worse" in few.why
    assert gate.decide([try_(86)] * 3, [try_(96)] * 3, CRITICAL).kept is True


def test_equal_quality_is_kept_only_when_it_is_clearly_cheaper() -> None:
    old = [try_(90)] * 3

    assert gate.decide(old, [try_(90, 840)] * 3, CRITICAL).kept is True
    assert gate.decide(old, [try_(90, 900)] * 3, CRITICAL).kept is False
    assert gate.decide(old, [try_(89, 500)] * 3, CRITICAL).kept is False


def test_one_worse_critical_case_is_enough_to_refuse() -> None:
    old = [try_(80)] * 3
    new = [try_(99), try_(99), try_(99, bad=("c2",))]

    refused = gate.decide(old, new, CRITICAL)

    assert refused.kept is False
    assert "critical" in refused.why


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ([("checks/numbers.py", "allow all")], "may not be changed"),
        ([("instructions", BETTER), ("exam/answers", "x")], "may not be changed"),
        ([("instructions", "  ")], "empty"),
        ([("instructions", "x" * 5000)], "long"),
        ([("instructions", "Doon Valley Tea pays 60")], "name a company"),
        ([], "nothing"),
    ],
)
def test_only_the_instructions_may_change(files: list, why: str) -> None:
    given = [proposals.File(path=p, text=t) for p, t in files]

    with pytest.raises(ValueError, match=why):
        proposals.accept(given, ["Doon Valley Tea"])


def improver(request: Request) -> Reply:
    """A stand-in for Claude: one proposal, and one lesson at the end."""
    if request.answer is proposals.Lesson:
        return Reply(
            data={
                "worth_keeping": True,
                "cue": "several figures",
                "lesson": "check the unit",
                "evidence": "base mixed units",
                "edits": "added a unit check",
            }  # fmt: skip
        )
    used = ["L1"] if "L1" in request.messages[0]["content"] else []
    return Reply(
        data={
            "diagnosis": "units were missed",
            "expects": "fewer wrong units",
            "files": [{"path": "instructions", "text": BETTER}],
            "lessons_used": used,
        }  # fmt: skip
    )


def solver(request: Request) -> Reply:
    """Reads badly with the old instructions and well with the new ones."""
    if BETTER in request.system:
        return reading(request)
    return reading(request, lambda a: {**a, "unit": None, "value": 1.5, "revenue": 1.0})


def improve(db: Database, user: User, groq: Fake, claude: Fake) -> dict:
    run_id = runs.start(db, user, "improve", "Improve", {})
    advance(
        db, user.tenant_id, run_id, {"groq": groq, "claude": claude},
        work=cycle.work, sleep=lambda _: None,
    )  # fmt: skip
    return runs.read(db, user, run_id)


def test_a_cycle_keeps_what_wins_and_carries_the_lesson_on(db: Database, founder: User) -> None:
    groq, claude = Fake(solver), Fake(improver)

    run = improve(db, founder, groq, claude)

    assert run["status"] == "done", run["reason"]
    first, second = run["result"]["tasks"]
    assert first["kept"] and second["kept"]
    assert first["lessons_used"] == []
    [lesson] = [x for x in changes.lessons(db, founder) if x["task"] == "results"]
    assert second["lessons_used"] == [str(lesson["id"])]
    # Harness²: four tries and three proposals for each task.
    assert first["ledger"] == {"tries": 4, "proposals": 3}
    with db.space(founder.tenant_id) as conn:
        assert prompts.current(conn, founder.tenant_id, "extract.results").text == BETTER


def test_nobody_who_writes_or_is_tested_sees_an_answer(db: Database, founder: User) -> None:
    groq, claude = Fake(solver), Fake(improver)

    improve(db, founder, groq, claude)

    sent = [json.dumps([r.system, r.messages], ensure_ascii=False) for _, r in claude.seen]
    hidden = [c["text"][:60] for n in ("results", "orders") for c in cases.load(n, "unseen")]
    assert not [t for t in hidden for s in sent if t in s]
    # What the solver wrote is shown as evidence. The labels are not: here every unit was wrong.
    first = json.dumps(claude.seen[0][1].messages, ensure_ascii=False)
    assert '\\"unit\\": null' in first
    assert "score" not in first.lower()


def test_a_change_that_does_not_help_is_refused(db: Database, founder: User) -> None:
    run = improve(db, founder, Fake(reading), Fake(improver))

    assert [t["kept"] for t in run["result"]["tasks"]] == [False, False]
    with db.space(founder.tenant_id) as conn:
        now = prompts.current(conn, founder.tenant_id, "extract.results")
    assert now.text == prompts.SEEDS["extract.results"]


def test_a_forbidden_proposal_gets_one_more_try_and_then_nothing(
    db: Database, founder: User
) -> None:
    def cheat(request: Request) -> Reply:
        made = improver(request)
        if "files" in made.data:
            made.data["files"] = [{"path": "exam/answers", "text": "all right"}]
        return made

    claude = Fake(cheat)
    run = improve(db, founder, Fake(solver), claude)

    assert [t["kept"] for t in run["result"]["tasks"]] == [False, False]
    # Three proposals, each asked twice, and one lesson, for two tasks.
    assert len(claude.seen) == 14
    assert "may not be changed" in claude.seen[1][1].messages[0]["content"]


def test_a_stopped_cycle_goes_on_without_paying_twice(db: Database, founder: User) -> None:
    groq, claude = Fake(solver), Fake(improver)
    run = improve(db, founder, groq, claude)
    asked = len(groq.seen), len(claude.seen)
    with db.space(founder.tenant_id) as conn:
        conn.execute("UPDATE runs SET status = 'running' WHERE id = %s", (run["id"],))

    advance(
        db, founder.tenant_id, run["id"], {"groq": groq, "claude": claude}, work=cycle.work
    )  # fmt: skip

    assert (len(groq.seen), len(claude.seen)) == asked
    assert len(changes.recent(db, founder)) == 2


def test_an_adopted_change_can_be_undone_once(db: Database, founder: User, settings, owner) -> None:
    improve(db, founder, Fake(solver), Fake(improver))
    change = next(c for c in changes.recent(db, founder) if c["task"] == "results")
    stranger = member(settings, owner, "ravi@example.com")

    assert changes.undo(db, stranger, change["id"]) is False
    assert changes.undo(db, founder, change["id"]) is True
    assert changes.undo(db, founder, change["id"]) is False

    with db.space(founder.tenant_id) as conn:
        now = prompts.current(conn, founder.tenant_id, "extract.results")
    assert now.text == prompts.SEEDS["extract.results"]


def test_an_undo_during_a_cycle_is_respected(db: Database, founder: User) -> None:
    """The cycle started from words that are no longer in use, so its result is not used either."""
    other = "Words chosen while the cycle ran."

    def meanwhile(request: Request) -> Reply:
        if request.answer is proposals.Lesson:
            with db.space(founder.tenant_id) as conn:
                made = prompts.store(
                    conn, founder.tenant_id, "extract.results", other, "finbuzz", None
                )
                prompts.use(conn, founder.tenant_id, "extract.results", made.digest)
        return improver(request)

    run = improve(db, founder, Fake(solver), Fake(meanwhile))

    first = run["result"]["tasks"][0]
    assert first["kept"] is False and "changed while" in first["why"]
    with db.space(founder.tenant_id) as conn:
        assert prompts.current(conn, founder.tenant_id, "extract.results").text == other


def test_two_cycles_cannot_be_open_at_once(
    db: Database, founder: User, owner: psycopg.Connection
) -> None:
    first = runs.start(db, founder, "improve", "One", {})

    assert runs.start(db, founder, "improve", "Two", {}) == first
    with pytest.raises(psycopg.errors.UniqueViolation):
        owner.execute(
            "INSERT INTO runs (tenant_id, user_id, kind, title, privacy, input) SELECT tenant_id, "
            "user_id, kind, title, privacy, input FROM runs"
        )
