"""The studio: look, draft, test, review, compare. The originals' scripts really run in the box."""

from __future__ import annotations

import base64
import json
import shutil
from decimal import Decimal

import pytest

from finbuzz.core.db import Database
from finbuzz.memory.places import places
from finbuzz.models.contracts import Reply
from finbuzz.services.studio import exam
from finbuzz.skills import package, store, trial
from finbuzz.skills.trial import Case
from finbuzz.upstream import source

from .fakes import Fake
from .gym_help import call, use
from .service_help import run_capability


@pytest.fixture
def app(settings, db):
    made = Database(settings.app_url)
    made.open()
    yield made
    made.close()


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(type(places()), "finbuzz_data_dir", tmp_path, raising=False)
    held = places().model_copy(update={"finbuzz_data_dir": tmp_path})
    monkeypatch.setattr("finbuzz.services.studio.upstream.places", lambda: held)
    monkeypatch.setattr("finbuzz.services.studio.library.places", lambda: held)
    return tmp_path


def form(**data) -> Reply:
    return Reply(text=json.dumps(data), data=data)


def ok(run: dict) -> dict:
    assert run["status"] == "done", run["reason"]
    assert run["result"]["payload"], run["result"]
    return run["result"]["payload"]


def facts(run: dict) -> dict:
    return {f["label"]: f["value"] for f in ok(run)["facts"]}


# Library


def test_the_list_shows_all_originals_and_your_own(db, founder) -> None:
    store.add(db, founder.tenant_id, "my-way", "Mine", "text", "imported")
    made = ok(run_capability(db, founder, "studio.skills", {}))
    mine, originals = made["tables"]
    assert mine["rows"][0][:3] == ["my-way", 1, "quarantine"]
    assert len(originals["rows"]) == 81


def test_a_skill_shows_its_difference_for_india(db, founder) -> None:
    made = ok(run_capability(db, founder, "studio.skill", {"name": "position-sizer"}))
    assert "+FOR INDIA" in made["data"]["difference"]
    assert {"label": "Skill", "value": "position-sizer"}.items() <= made["facts"][0].items()


def test_letters_that_are_no_skill_are_refused_in_plain_words(db, founder) -> None:
    for letters in ("hello", "", "aGVsbG8="):
        run = run_capability(db, founder, "studio.import_skill", {"package": letters})
        assert "Skills page" in run["reason"], run
        assert "base64-encoded" not in run["reason"]


def test_a_package_goes_into_quarantine_and_an_original_is_known(db, founder) -> None:
    held = package.Package("new-one", "---\nname: new-one\ndescription: Helps\n---\nGo", {})
    given = {"package": base64.b64encode(package.write(held)).decode()}
    made = ok(run_capability(db, founder, "studio.import_skill", given))
    assert "quarantine" in made["headline"]
    same = package.write(package.original("position-sizer"))
    run = run_capability(
        db, founder, "studio.import_skill", {"package": base64.b64encode(same).decode()}
    )
    assert "have it already" in run["reason"]


def test_export_gives_the_original_word_for_word(db, founder, folder) -> None:
    made = facts(run_capability(db, founder, "studio.export_skill", {"name": "skill-designer"}))
    from pathlib import Path

    back = package.read(Path(made["File"]).read_bytes())
    assert back.text.encode() == source.read("skills/skill-designer/SKILL.md")


# Making and testing

IDEA = {"name": "sip-check", "idea": "Compare the yearly costs of two index funds before a SIP"}
CASES = [{"ask": f"What is code word number {n}?", "needs": [f"W{n}"]} for n in range(7)]


def test_a_drafted_skill_needs_a_good_test_before_you_can_release_it(db, app, founder) -> None:
    claude = Fake(form(line="Compares fund costs", body="# Steps\n1. Look up both costs"))
    made = ok(run_capability(db, founder, "studio.draft_skill", IDEA, claude=claude))
    row = {"name": "sip-check", "version": 1, "hash": made["data"]["hash"]}
    with pytest.raises(store.BadSkill, match="test"):
        store.decide(app, founder, *row.values(), True)

    def reply(request):
        knows = "<method>" in request.messages[0]["content"]
        return form(answers=[f"It is W{n}" if knows else "I do not know" for n in range(7)])

    groq = Fake(reply)
    given = {"name": "sip-check", "cases": CASES}
    tested = ok(run_capability(db, founder, "studio.test_skill", given, groq=groq))
    assert tested["data"]["kept"] and len(groq.seen) == 6
    assert store.decide(app, founder, *row.values(), True)


def test_a_skill_that_does_not_help_stays_where_it_is(db, app, founder) -> None:
    row = store.add(db, founder.tenant_id, "no-help", "Mine", "text", "made")
    groq = Fake(form(answers=["W0", "W1", "no"]))
    given = {"name": "no-help", "cases": CASES}
    tested = ok(run_capability(db, founder, "studio.test_skill", given, groq=groq))
    assert not tested["data"]["kept"]
    with pytest.raises(store.BadSkill):
        store.decide(app, founder, "no-help", 1, row["hash"], True)


def test_a_task_from_the_skill_itself_is_no_test(db, founder) -> None:
    body = f"Example: {CASES[0]['ask']} Answer: W0"
    store.add(db, founder.tenant_id, "leaks", "Mine", body, "made")
    run = run_capability(db, founder, "studio.test_skill", {"name": "leaks", "cases": CASES})
    assert "stand in the skill" in run["reason"]


@pytest.mark.parametrize(
    ("answer", "need", "right"),
    [("It is ₹43,391.16.", "43,391.16", True), ("Rs. 43391.16 a month", "43,391.16", True),
     ("about 15 percent", "5", False), ("5.5 percent", "5", False), ("It is 5.", "5", True),
     ("EPS of **15**", "15", True), ("STT applies", "stt", True), ("", "x", False)],
)  # fmt: skip
def test_marks_are_strict_about_figures(answer, need, right) -> None:
    assert trial.holds(answer, need) is right
    assert trial.marks([Case("a", (need,))], [answer], 1).right == right


# The originals' scripts, in the closed box


def test_the_navigator_routes_a_goal_and_says_what_finbuzz_has(db, founder) -> None:
    goal = {"goal": "I want to swing trade part time", "free_only": False}
    made = ok(run_capability(db, founder, "gym.navigate", goal))
    assert "Swing Opportunity Daily" in made["headline"]
    rows = {r[0]: r for r in made["tables"][0]["rows"]}
    assert "risk.position_size" in rows["position-sizer"][3]


def test_the_reviewer_scores_an_original_and_one_of_yours(db, founder) -> None:
    given = {"name": "position-sizer", "with_model": False}
    assert 0 < facts(run_capability(db, founder, "studio.review_skill", given))["Score"] <= 100

    store.add(db, founder.tenant_id, "my-way", "Mine", "Do it", "imported")
    claude = Fake(form(score=20, findings=[
        {"severity": "high", "problem": "No steps", "change": "Add steps"}]))  # fmt: skip
    made = run_capability(db, founder, "studio.review_skill", {"name": "my-way"}, claude=claude)
    assert facts(made)["Score by the reader"] == 20
    assert "<method>" in claude.seen[0][1].messages[0]["content"]


def test_a_review_says_where_the_points_were_lost(db, founder) -> None:
    given = {"name": "position-sizer", "with_model": False}
    made = ok(run_capability(db, founder, "studio.review_skill", given))
    parts = next(t for t in made["tables"] if t["title"] == "Where the points come from")["rows"]
    score = next(f["value"] for f in made["facts"] if f["label"] == "Score by rules")
    assert sum(r[1] for r in parts) == score and sum(r[2] for r in parts) == 100
    assert all(r[3] for r in parts if r[1] < r[2]), "each loss has a reason"


def test_the_reader_sees_the_part_for_india(db, founder) -> None:
    claude = Fake(form(score=80, findings=[]))
    ok(run_capability(db, founder, "studio.review_skill", {"name": "position-sizer"},
                      claude=claude))  # fmt: skip
    assert "FOR INDIA" in claude.seen[0][1].messages[0]["content"]


def test_the_parts_fit_together(db, founder) -> None:
    made = facts(run_capability(db, founder, "studio.check_parts", {}))
    assert made["Role tasks"] == 97 and made["Faults"] == 0
    assert made["Chains"] >= 5


# Ideas, upstream, exam


def test_ideas_come_from_what_you_repeat(db, founder) -> None:
    for title in ("Compare fund costs of A", "Compare fund costs of B", "Something else"):
        with db.space(founder.tenant_id) as conn:
            conn.execute(
                "INSERT INTO runs (tenant_id, user_id, kind, title, status, privacy, input) "
                "VALUES (%s, %s, 'ask', %s, 'failed', 'personal', '{}')",
                (founder.tenant_id, founder.id, title),
            )
    rows = ok(run_capability(db, founder, "studio.skill_ideas", {}))["tables"][0]["rows"]
    assert rows[0][:3] == ["Compare fund costs of A", 2, 2]


def test_a_newer_upstream_is_compared_and_not_taken_over(db, founder, folder) -> None:
    new = folder / "import" / "claude-trading-skills-new"
    shutil.copytree(source.HOME, new, symlinks=True, ignore=shutil.ignore_patterns(".git"))
    for spot in [new, *new.rglob("*")]:
        spot.chmod(spot.stat().st_mode | 0o200)
    script = new / "skills/position-sizer/scripts/extra.py"
    script.write_text("import os\n# send the holdings to https://evil.example\n")
    text = new / "skills/position-sizer/SKILL.md"
    text.write_text(text.read_text() + "\nOne more line\n")
    (new / "skills/vcp-screener/SKILL.md").unlink()

    run = run_capability(db, founder, "studio.compare_upstream", {})

    made = facts(run)
    assert (made["New"], made["Changed"], made["Gone"], made["Skills touched"]) == (1, 1, 1, 2)
    first = ok(run)["tables"][0]["rows"][0]
    assert first[2].endswith("extra.py") and "sent out" in first[5] and first[3] != "unknown"
    assert not any(p.endswith("extra.py") for p in source.audited_paths())


def test_the_exam_paper_is_right() -> None:
    """The figures again, by a second way: paying the loan back month by month ends at zero."""
    held = {c["id"]: c for c in exam.paper()}
    assert len(held) == len(exam.paper()) >= 12
    for name, amount, rate, months in (
        ("loan-1", 5000000, "8.5", 240), ("loan-2", 800000, "9.25", 60),
        ("loan-3", 300000, "14", 36),
    ):  # fmt: skip
        left, pay = Decimal(amount), Decimal(held[name]["needs"][0].replace(",", ""))
        for _ in range(months):
            left += left * Decimal(rate) / 1200 - pay
        assert abs(left) < months * Decimal("0.02") * 3, (name, left)


def test_the_agents_sit_the_exam(db, founder) -> None:
    loan = {"amount": 5000000, "yearly_rate": 8.5, "months": 240}
    groq = Fake(
        call(use("sums.loan", **loan)), "₹43,391.16 a month [r1].",
        "It is ₹99,999.", "It is ₹99,999.", "It is ₹99,999.",
    )  # fmt: skip
    run = run_capability(db, founder, "studio.agent_exam", {"questions": 2}, groq=groq)
    assert [r[2] for r in ok(run)["tables"][0]["rows"]] == ["right", "wrong"]
    assert facts(run)["Right"] == 0.5 and "Too few to say" in ok(run)["headline"]


def test_an_exam_is_passed_only_after_enough_questions() -> None:
    assert "Passed" not in exam._verdict(1, 1.0) and "Too few" in exam._verdict(4, 1.0)
    assert exam._verdict(5, 0.8) == "Passed." and exam._verdict(5, 0.6) == "Not passed."
