"""What a run writes down about itself since the page shows the harness at work."""

from __future__ import annotations

from finbuzz.models.contracts import Reply

from .fakes import Fake
from .gym_help import LOAN, LOAN_TASK, call, move, play, use
from .service_help import run_capability

GOOD = "The payment is ₹43,391.16 a month [r1]."


def steps(run: dict, kind: str, name: str | None = None) -> list[dict]:
    return [s for s in run["steps"] if s["kind"] == kind and name in (None, s["name"])]


def test_every_model_call_says_how_much_it_was_allowed(db, founder):
    groq = Fake(call(use("sums.loan", **LOAN)), Reply(text=GOOD))
    short = play(db, founder, LOAN_TASK, groq)
    claude = Fake(move(use("sums.loan", **LOAN)), move(answer=GOOD))
    long = play(db, founder, LOAN_TASK, claude=claude, engine="claude")
    assert [s["request"]["window"] for s in steps(short, "model")] == [5800, 5800]
    assert [s["request"]["window"] for s in steps(long, "model")] == [24_000, 24_000]


def test_a_call_of_a_service_is_allowed_what_the_model_takes(db, founder):
    said = Fake(Reply(text="You pay ₹43,391.16 each month."))
    run = run_capability(db, founder, "sums.loan", LOAN, groq=said, explain=True)
    assert [s["request"]["window"] for s in steps(run, "model")] == [6000]


def test_the_gym_writes_down_each_check_and_what_it_sent_back(db, founder):
    wrong = "The payment is ₹43,391.16 a month [r1]. You will pay ₹99,999 in fees."
    claude = Fake(move(use("sums.loan", **LOAN)), move(answer=wrong), move(answer=GOOD))
    run = play(db, founder, LOAN_TASK, claude=claude, engine="claude")
    checks = steps(run, "check", "numbers have proof")
    assert [s["key"] for s in checks] == ["check:2", "check:3"]
    assert [s["response"]["unproven"] for s in checks] == [["₹99,999"], []]


def test_a_quick_task_is_checked_too_although_nothing_is_sent_back(db, founder):
    wrong = "The payment is ₹43,391.16 a month [r1]. You will pay ₹99,999 in fees."
    groq = Fake(call(use("sums.loan", **LOAN)), Reply(text=wrong))
    run = play(db, founder, LOAN_TASK, groq, effort="quick")
    [check] = steps(run, "check", "numbers have proof")
    assert check["response"]["unproven"] == ["₹99,999"]
    assert run["result"]["payload"]["data"]["removed"] == 1


def test_the_finder_says_which_of_your_words_led_to_a_service(db, founder):
    groq = Fake(call(("find", {"words": "monthly payment of a loan"})),
                call(use("sums.loan", **LOAN)), Reply(text=GOOD))  # fmt: skip
    run = play(db, founder, LOAN_TASK, groq)
    [found] = steps(run, "tool", "find")
    assert "sums.loan" in [f["name"] for f in found["response"]["told"]["found"]]
    assert set(found["response"]["why"]["sums.loan"]["words"]) >= {"loan", "payment"}
    # The model is told what fits and nothing of how it was found: that would cost it room.
    assert "why" not in found["response"]["told"]
    [notes] = steps(run, "memory", "your notes")
    offered = [f["name"] for f in notes["response"]["fits"]]
    assert set(notes["response"]["fits_why"]) == set(offered)


def test_the_moment_the_work_began_is_kept_and_a_restart_does_not_move_it(db, founder):
    from finbuzz.harness.engine import advance

    from .service_help import service_run

    run_id = service_run.start(db, founder, "sums.loan", LOAN)
    with db.space(founder.tenant_id) as conn:
        assert _began(conn, run_id) is None
    advance(db, founder.tenant_id, run_id, {}, service_run.work, sleep=lambda _: None)
    with db.space(founder.tenant_id) as conn:
        first = _began(conn, run_id)
        assert first is not None
        conn.execute("UPDATE runs SET status = 'paused' WHERE id = %s", (run_id,))
    advance(db, founder.tenant_id, run_id, {}, service_run.work, sleep=lambda _: None)
    with db.space(founder.tenant_id) as conn:
        assert _began(conn, run_id) == first


def _began(conn, run_id):
    return conn.execute("SELECT started_at FROM runs WHERE id = %s", (run_id,)).fetchone()[
        "started_at"
    ]
